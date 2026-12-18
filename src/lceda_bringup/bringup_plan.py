"""分阶段上电防冒烟点测工单生成器（Bring-up Plan Generator）。

按专业硬件测试标准流程自动产出：
- Stage 0：断电外观复核 + 万用表蜂鸣档/电阻档测各电源轨对地短路（含推荐表笔焊盘坐标 + 若短路时的嫌疑器件排查顺序）
- Stage 1：限流上电逐级核对电源树电压（按上游输入 → 保险丝 → 稳压器输出排序）
- Stage 2：晶振、MCU 启动脚与 5 大通信接口静态/动态验证清单
"""

from __future__ import annotations

from typing import Any, Dict, List

from .circuit_audit import is_gnd_net, run_circuit_audit
from .models import BoardProject

# 短路排查优先级：贴片 MLCC 电容最易裂/虚焊连锡 → 保护管 → 稳压器 → 负载 IC → 其余
_SHORT_SUSPECT_PRIORITY = {
    "capacitor": (1, "MLCC 去耦电容（最易连锡或受热裂纹短路）"),
    "protection": (2, "TVS / 保护器件（最易被静电击穿短路）"),
    "regulator": (3, "稳压器 LDO / DC-DC（输入输出击穿或反焊）"),
    "connector": (4, "对外接口/排针（引脚连锡）"),
    "ic": (5, "主控 / 外设 IC（引脚连锡或芯片损坏）"),
    "led": (6, "指示灯/二极管"),
    "resistor": (7, "外围电阻"),
}


def _rank_short_suspects(project: BoardProject, rail_net: str, limit: int = 5) -> List[Dict[str, Any]]:
    """为某条电源轨按维修经验优先级列出对地短路前 N 个重点嫌疑器件。"""
    comp_map = project.component_by_designator()
    comp_nets = project.component_nets()
    suspects: List[Dict[str, Any]] = []
    for des, nets in comp_nets.items():
        if rail_net not in nets:
            continue
        comp = comp_map.get(des)
        if not comp:
            continue
        # 优先列出同时跨接 rail_net 和 GND 的器件（最直接的对地短路通道）
        bridges_gnd = any(is_gnd_net(x) for x in nets)
        prio, reason = _SHORT_SUSPECT_PRIORITY.get(comp.role, (8, "关联器件"))
        suspects.append({
            "priority": prio - (0.5 if bridges_gnd else 0.0),
            "designator": des,
            "label": comp.display_label(),
            "role": comp.role,
            "bridges_gnd": bridges_gnd,
            "xy_mm": [round(comp.x_mm, 2), round(comp.y_mm, 2)],
            "reason": reason,
        })
    suspects.sort(key=lambda x: (x["priority"], x["designator"]))
    return suspects[:limit]


def generate_bringup_plan(project: BoardProject) -> Dict[str, Any]:
    """基于 BoardProject 生成 3 阶段硬件上电点测工单（结构化字典）。"""
    audit = run_circuit_audit(project)
    power_tree = audit["power_tree"]
    rails = power_tree["power_rails"]
    gnd_probe = project.best_probe_pad(power_tree["gnd_nets"][0]) if power_tree["gnd_nets"] else None

    # Stage 0: 断电防冒烟短路检查
    stage0_steps: List[Dict[str, Any]] = []
    for idx, rail in enumerate(rails, 1):
        pnet = rail["net"]
        probe = rail["recommended_probe_pad"]
        stage0_steps.append({
            "step_id": f"S0-{idx}",
            "net": pnet,
            "action": f"【断电】万用表调至蜂鸣档/电阻档，红黑表笔分别点 {pnet} 与 GND",
            "probe_target": (
                f"{probe['designator']}.{probe['pad_num']} @ ({probe['x_mm']}, {probe['y_mm']}) mm"
                if probe else "未找到可点测焊盘"
            ),
            "gnd_reference": (
                f"{gnd_probe.designator}.{gnd_probe.pad_num} @ ({round(gnd_probe.x_mm, 2)}, {round(gnd_probe.y_mm, 2)}) mm"
                if gnd_probe else "任意大面积 GND 焊盘"
            ),
            "pass_criteria": "不长鸣（阻值应显著大于 50 Ω；允许电容充电瞬间短响后阻值快速上升）",
            "if_short_suspects": _rank_short_suspects(project, pnet, limit=5),
        })

    # Stage 1: 限流上电逐级测压（按标称电压从高到低排序）
    ordered_rails = sorted(
        rails,
        key=lambda r: (-(r["nominal_v"] or 0.0), 0 if "VBUS" in r["net"].upper() or "VIN" in r["net"].upper() else 1, r["net"]),
    )
    stage1_steps: List[Dict[str, Any]] = []
    for idx, rail in enumerate(ordered_rails, 1):
        pnet = rail["net"]
        nom = rail["nominal_v"]
        probe = rail["recommended_probe_pad"]
        expected = f"{nom:.2f} V ± 5% ({nom * 0.95:.2f} ~ {nom * 1.05:.2f} V)" if nom else "对照原理图确认设计电压"
        stage1_steps.append({
            "step_id": f"S1-{idx}",
            "net": pnet,
            "action": f"【限流上电】直流电压档黑表笔接 GND，红表笔点 {pnet}",
            "probe_target": (
                f"{probe['designator']}.{probe['pad_num']} @ ({probe['x_mm']}, {probe['y_mm']}) mm"
                if probe else "未找到可点测焊盘"
            ),
            "expected_voltage": expected,
            "power_links": [
                f"{lk['component']}: {lk['from_net']} → {lk['to_net']}"
                for lk in power_tree["power_links"]
                if lk["to_net"] == pnet or lk["from_net"] == pnet
            ],
        })

    # Stage 2: 时钟、接口与外设静态/动态核验
    stage2_steps: List[Dict[str, Any]] = []
    ifaces = audit["interfaces_detected"]
    step_no = 1
    if ifaces["crystals"]:
        stage2_steps.append({
            "step_id": f"S2-{step_no}",
            "topic": "晶振起振确认",
            "targets": ifaces["crystals"],
            "action": "示波器 10x 探头轻触晶振输出脚（OSC_OUT），确认正弦/方波起振频率与幅值正常",
        })
        step_no += 1
    if ifaces["i2c"]:
        stage2_steps.append({
            "step_id": f"S2-{step_no}",
            "topic": "I2C 总线空闲电平与通信",
            "targets": ifaces["i2c"],
            "action": "总线空闲时测 SDA/SCL 静态电压应接近上拉电源（如 3.3 V）；示波器抓波形确认上拉上升沿无明显圆弧拖尾",
        })
        step_no += 1
    if ifaces["usb_cc"]:
        stage2_steps.append({
            "step_id": f"S2-{step_no}",
            "topic": "USB Type-C CC 供电识别",
            "targets": ifaces["usb_cc"],
            "action": "使用双头 C-to-C 线接入 5 V 充电器/电脑，确认 VBUS 正常出 5 V 且正反插均可稳定供电",
        })
        step_no += 1
    if ifaces["uart"]:
        stage2_steps.append({
            "step_id": f"S2-{step_no}",
            "topic": "UART 串口防呆与收发",
            "targets": ifaces["uart"],
            "action": "核对与 USB-TTL / 外设模块 TX↔RX 交叉接法，统一波特率（如 115200）验证收发无乱码",
        })
        step_no += 1
    if ifaces["diff_pairs"]:
        stage2_steps.append({
            "step_id": f"S2-{step_no}",
            "topic": "差分总线验证",
            "targets": ifaces["diff_pairs"],
            "action": "USB 验证枚举识别稳定；CAN/RS485 断电测两线间终端阻值（单端 120 Ω / 双端并联约 60 Ω）",
        })

    return {
        "project": audit["project"],
        "pre_check_summary": audit["summary"],
        "blocking_findings": [f for f in audit["findings"] if f["severity"] == "P0"],
        "review_findings": [f for f in audit["findings"] if f["severity"] == "P1"],
        "power_links": power_tree["power_links"],
        "stages": {
            "stage0_power_off_short_check": stage0_steps,
            "stage1_power_on_voltage_check": stage1_steps,
            "stage2_clock_and_interface_check": stage2_steps,
        },
    }


def render_plan_markdown(plan: Dict[str, Any]) -> str:
    """将结构化 Bring-up 点测工单渲染为可直接打印/贴进测试记录的 Markdown 文档。"""
    p = plan["project"]
    lines: List[str] = [
        f"# 硬件上电调试点测工单（{p['pcb_name']}）",
        "",
        f"- **来源工程**：`{p['source_path']}`",
        f"- **板卡规模**：{p['component_count']} 器件 · {p['pad_count']} 焊盘 · {p['net_count']} 网络",
        f"- **打样/上电前体检**：P0 致命项 `{plan['pre_check_summary']['p0_blocking']}` 个 · P1 复核项 `{plan['pre_check_summary']['p1_review']}` 个",
        "",
    ]

    if plan["power_links"]:
        lines.append("## 电源树拓扑（自动识别）")
        for lk in plan["power_links"]:
            lines.append(f"- `{lk['from_net']}` → **{lk['component']}** ({lk['role']}) → `{lk['to_net']}`")
        lines.append("")

    if plan["blocking_findings"] or plan["review_findings"]:
        lines.append("## 上电前必看告警")
        for f in plan["blocking_findings"] + plan["review_findings"]:
            lines.append(f"- **[{f['severity']} / {f['rule_id']}]** `{f['net']}`：{f['message']}")
        lines.append("")

    lines.append("## Stage 0：断电防冒烟（万用表蜂鸣档测电源对地短路）")
    for s in plan["stages"]["stage0_power_off_short_check"]:
        lines.append(f"- [ ] **{s['step_id']} `{s['net']}`**：{s['action']}")
        lines.append(f"  - 推荐点测焊盘：`{s['probe_target']}`（地笔参考：`{s['gnd_reference']}`）")
        lines.append(f"  - 合格标准：{s['pass_criteria']}")
        if s["if_short_suspects"]:
            top3 = " → ".join(f"`{x['label']}`" for x in s["if_short_suspects"][:3])
            lines.append(f"  - 若短路优先排查：{top3}")
    lines.append("")

    lines.append("## Stage 1：限流上电逐级测电压")
    for s in plan["stages"]["stage1_power_on_voltage_check"]:
        lines.append(f"- [ ] **{s['step_id']} `{s['net']}`**：点测 `{s['probe_target']}` → 预期 **{s['expected_voltage']}**")
    lines.append("")

    lines.append("## Stage 2：时钟与通信接口核验")
    for s in plan["stages"]["stage2_clock_and_interface_check"]:
        targets = ", ".join(f"`{t}`" for t in s["targets"][:6])
        lines.append(f"- [ ] **{s['step_id']} {s['topic']}**（{targets}）：{s['action']}")
    lines.append("")
    return "\n".join(lines)
