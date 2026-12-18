"""故障现象反向链路追踪引擎（Fault-Symptom Reverse Chain Tracer）。

面向硬件回板首次上电调试与排障场景：
输入自然语言故障现象（如 "3V3 短路"、"3.3V 没电压"、"USB 无法识别"、"I2C 无响应"、"串口乱码/不启动"）
或直接输入网络名/器件位号（如 "+3V3"、"I2C1_SDA"、"U4"），
沿 .eprj3/.epro2 真实网表与电源树自动反推：
1. 关联目标网络与上游/下游供电链路；
2. 最佳万用表/示波器表笔探测焊盘与全局 mm 坐标；
3. 按维修经验与跨地风险排序的嫌疑器件列表（MLCC 电容 → 保护器件 → 电源芯片 → 接口 → IC）；
4. 关联的打样/上电前防呆体检告警；
5. 面向小白与硬件测试工程师都可直接照做的分步排障手册。
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from .circuit_audit import (
    discover_power_tree,
    infer_nominal_voltage,
    is_gnd_net,
    is_power_net,
    run_circuit_audit,
)
from .models import BoardProject, Component, Pad

# 故障模式识别规则（支持中英文常见硬件调试表述）
_SHORT_KW = ("短路", "short", "蜂鸣", "长鸣", "一直响", "对地", "0欧", "0ω", "发烫", "烫手", "过流", "冒烟", "拉死")
_MISSING_PWR_KW = ("没电", "没电压", "无电压", "无输出", "0v", "不上电", "不供电", "掉压", "压降", "欠压", "电源灯不亮", "灯不亮", "no power", "missing")
_USB_KW = ("usb", "type-c", "typec", "c口", "cc1", "cc2", "枚举", "无法识别", "识别不到", "插电脑", "dp", "dm")
_I2C_KW = ("i2c", "iic", "sda", "scl", "oled", "传感器", "无响应", "nack", "读不到")
_BOOT_UART_KW = ("uart", "usart", "串口", "乱码", "tx", "rx", "烧录", "下载", "启动", "不启动", "死机", "boot", "nrst", "reset", "复位", "晶振", "osc", "swd", "stlink")
_SPI_KW = ("spi", "qspi", "mosi", "miso", "sclk", "sck", "flash", "sd卡", "lcd")
_CAN_485_KW = ("can", "rs485", "485", "差分", "丢包", "总线")

_SHORT_PRIORITY = {
    "capacitor": (1, "MLCC 去耦电容（最易连锡、击穿或受热微裂短路）"),
    "protection": (2, "TVS / ESD / 保险丝保护器件（最易被静电或过压击穿）"),
    "regulator": (3, "LDO / DC-DC 稳压器（输入输出内部击穿或焊反）"),
    "connector": (4, "外部接口 / 排针（焊盘密集易连锡或插反）"),
    "ic": (5, "主控 / 外设 IC（引脚桥连或芯片损坏）"),
    "inductor": (6, "电源电感 / 磁珠"),
    "led": (7, "指示灯 / 二极管"),
    "resistor": (8, "外围偏置 / 限流电阻"),
    "testpoint": (9, "测试点焊盘"),
}

_MISSING_PWR_PRIORITY = {
    "protection": (1, "供电主干保险丝 / 保护器件（优先测两端是否导通或熔断）"),
    "regulator": (2, "LDO / DC-DC 稳压芯片（优先测输入 VIN、使能 EN 与输出 VOUT 电压）"),
    "connector": (3, "电源输入接口 / Type-C 座（核查输入 5V/VIN 是否真正进入板卡）"),
    "inductor": (4, "串联电感 / 磁珠（核查虚焊或开路）"),
    "resistor": (5, "供电配置电阻（如 Type-C CC 下拉 / 使能分压电阻）"),
    "capacitor": (6, "输入/输出储能滤波电容"),
    "led": (7, "电源指示灯"),
    "ic": (8, "下游负载芯片（检查是否过载拉垮电源）"),
    "testpoint": (9, "电源测试点"),
}

_SIGNAL_PRIORITY = {
    "resistor": (1, "上下拉 / 端接 / 限流电阻（核查阻值、虚焊与漏焊）"),
    "protection": (2, "ESD / TVS 保护管（击穿会将信号线拉死至低电平）"),
    "connector": (3, "对外接口 / 排针（核查线序交叉与焊盘连锡）"),
    "crystal": (4, "晶振与起振回路（核查负载电容与起振波形）"),
    "regulator": (5, "供电稳压器（确认外设供电轨电压稳定）"),
    "ic": (6, "主控 / 外设芯片（核查引脚虚焊、方向与供电）"),
    "capacitor": (7, "滤波 / 耦合电容"),
    "inductor": (8, "滤波磁珠 / 电感"),
    "led": (9, "状态指示灯"),
    "testpoint": (10, "测试点"),
}


def _extract_voltage_hints(query: str) -> List[float]:
    """从自然语言查询中提取电压数字线索（如 3V3 / 3.3V / 5V / VBUS / 12V / 1V8）。"""
    q = query.upper()
    hints: List[float] = []
    patterns = [
        (r"24\s*V", 24.0),
        (r"12\s*V", 12.0),
        (r"VBUS|5\s*V|5\.0\s*V|\bV5\b", 5.0),
        (r"VBAT|3\.7\s*V|4\.2\s*V|锂电|电池", 3.7),
        (r"3V3|3\.3\s*V|V3P3", 3.3),
        (r"2V8|2\.8\s*V", 2.8),
        (r"2V5|2\.5\s*V", 2.5),
        (r"1V8|1\.8\s*V", 1.8),
        (r"1V2|1\.2\s*V", 1.2),
    ]
    for pat, val in patterns:
        if re.search(pat, q) and val not in hints:
            hints.append(val)
    return hints


def _match_power_rails(query: str, power_rails: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """根据精确网名、子串或电压值线索匹配受影响的电源轨。"""
    q_up = query.upper().strip()
    exact: List[Dict[str, Any]] = []
    fuzzy: List[Dict[str, Any]] = []
    for rail in power_rails:
        rname = rail["net"].upper()
        r_clean = rname.lstrip("+")
        if rname == q_up or r_clean == q_up:
            exact.append(rail)
        elif (len(r_clean) >= 2 and r_clean in q_up) or (len(q_up) >= 2 and q_up in rname):
            fuzzy.append(rail)
    if exact:
        return exact
    if fuzzy:
        return fuzzy

    v_hints = _extract_voltage_hints(query)
    if v_hints:
        by_v = [r for r in power_rails if r.get("nominal_v") in v_hints]
        if by_v:
            return by_v
    return []


def _walk_upstream_power_chain(target_net: str, power_links: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """沿 power_links 从目标电源轨向上游回溯完整供电路径（按 上游输入 → 下游输出 顺序返回）。"""
    by_to: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for lk in power_links:
        by_to[lk["to_net"]].append(lk)

    chain: List[Dict[str, Any]] = []
    visited: Set[str] = {target_net}
    frontier = [target_net]
    while frontier:
        cur = frontier.pop(0)
        for lk in by_to.get(cur, []):
            chain.append(lk)
            src = lk["from_net"]
            if src not in visited:
                visited.add(src)
                frontier.append(src)
    # 反转为从最上游到目标轨的顺序
    chain.reverse()
    return chain


def _walk_downstream_power_chain(source_net: str, power_links: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """沿 power_links 从某电源轨向下游追踪受波及的次级电源轨。"""
    by_from: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for lk in power_links:
        by_from[lk["from_net"]].append(lk)

    chain: List[Dict[str, Any]] = []
    visited: Set[str] = {source_net}
    frontier = [source_net]
    while frontier:
        cur = frontier.pop(0)
        for lk in by_from.get(cur, []):
            chain.append(lk)
            dst = lk["to_net"]
            if dst not in visited:
                visited.add(dst)
                frontier.append(dst)
    return chain


def _format_probe(pad: Optional[Pad], net: str) -> Dict[str, Any]:
    if not pad:
        return {"net": net, "found": False, "label": "未找到可点测焊盘"}
    return {
        "net": net,
        "found": True,
        "designator": pad.designator,
        "pad_num": pad.pad_num,
        "layer_id": pad.layer_id,
        "x_mm": round(pad.x_mm, 3),
        "y_mm": round(pad.y_mm, 3),
        "label": f"{pad.designator}.{pad.pad_num} @ ({round(pad.x_mm, 2)}, {round(pad.y_mm, 2)}) mm",
    }


def _rank_suspects_for_nets(
    project: BoardProject,
    target_nets: List[str],
    mode: str,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    """对连接至 target_nets 的元器件按故障排查优先级排序，并附带具体探测引脚与原因。"""
    comp_map = project.component_by_designator()
    comp_nets = project.component_nets()
    pads_by_comp: Dict[str, List[Pad]] = defaultdict(list)
    for p in project.pads:
        if p.designator and p.designator != "BOARD":
            pads_by_comp[p.designator].append(p)

    target_set = set(target_nets)
    if mode == "power_short":
        prio_table = _SHORT_PRIORITY
    elif mode == "power_missing":
        prio_table = _MISSING_PWR_PRIORITY
    else:
        prio_table = _SIGNAL_PRIORITY
    suspects: List[Dict[str, Any]] = []

    for des, nets in comp_nets.items():
        hit_nets = sorted(nets & target_set)
        if not hit_nets:
            continue
        comp = comp_map.get(des)
        if not comp:
            continue

        base_prio, base_reason = prio_table.get(comp.role, (11, "关联器件"))
        bridges_gnd = any(is_gnd_net(n) for n in nets)
        bridges_pwr = any(is_power_net(n) for n in nets)

        score = float(base_prio)
        extra_notes: List[str] = []
        if mode == "power_short" and bridges_gnd:
            score -= 0.5
            extra_notes.append("直接跨接目标电源与 GND（最直接短路通道）")
        elif mode == "power_missing" and comp.role in ("protection", "regulator"):
            score = 0.5 if comp.role == "protection" else 1.0
            extra_notes.append("位于供电主干链路，优先核查输入/输出压差与虚焊")
        elif mode == "power_missing" and comp.role == "resistor" and any("CC" in n.upper() for n in hit_nets):
            score = 2.5
            ohm_txt = f"（解析阻值 {comp.ohm:.0f} Ω）" if comp.ohm is not None else ""
            extra_notes.append(f"Type-C CC 下拉电阻{ohm_txt}，双头 C 线供电时决定 VBUS 是否出 5 V")
        elif mode == "power_missing" and comp.role == "connector" and any(k in n.upper() for n in hit_nets for k in ("VBUS", "VIN", "DC", "BAT")):
            score = 2.6
            extra_notes.append("主电源输入接口（核查外部 5V/VIN 是否稳定进入板卡）")
        elif mode == "power_missing" and comp.role == "resistor":
            score = 7.5
            extra_notes.append("关联偏置/上拉电阻（非主干供电器件）")
        elif mode == "i2c_fault" and comp.role == "resistor" and bridges_pwr:
            score = 0.5
            ohm_txt = f"（解析阻值 {comp.ohm:.0f} Ω）" if comp.ohm is not None else ""
            extra_notes.append(f"I2C 上拉电阻{ohm_txt}，核查是否虚焊或阻值异常")
        elif mode == "usb_fault" and comp.role == "resistor" and bridges_gnd:
            score = 0.5
            ohm_txt = f"（解析阻值 {comp.ohm:.0f} Ω）" if comp.ohm is not None else ""
            extra_notes.append(f"Type-C CC 下拉电阻{ohm_txt}，应为独立 5.1 kΩ 到 GND")
        elif mode == "can_rs485_fault" and comp.role == "resistor":
            score = 0.5
            ohm_txt = f"（解析阻值 {comp.ohm:.0f} Ω）" if comp.ohm is not None else ""
            extra_notes.append(f"总线端接/偏置电阻{ohm_txt}，断电复核总线间阻值约 120 Ω")

        hit_pads = [
            {"pad_num": p.pad_num, "net": p.net, "x_mm": round(p.x_mm, 2), "y_mm": round(p.y_mm, 2)}
            for p in pads_by_comp.get(des, [])
            if p.net in target_set
        ]
        reason = "；".join(extra_notes) if extra_notes else base_reason
        suspects.append({
            "priority": round(score, 2),
            "designator": des,
            "label": comp.display_label(),
            "role": comp.role,
            "part_number": comp.part_number,
            "ohm": comp.ohm,
            "bridges_gnd": bridges_gnd,
            "matched_nets": hit_nets,
            "xy_mm": [round(comp.x_mm, 2), round(comp.y_mm, 2)],
            "probe_pins": hit_pads[:4],
            "reason": reason,
        })

    suspects.sort(key=lambda x: (x["priority"], x["designator"]))
    return suspects[:limit]


def classify_symptom(query: str, project: BoardProject) -> Dict[str, Any]:
    """解析用户故障描述，判定故障类型并定位精确命中的位号/网络。"""
    q = query.strip()
    q_low = q.lower()
    comp_map = project.component_by_designator()
    all_nets = project.all_nets()

    # 1. 精确位号匹配（如 "U4" / "C1" / "R12"）
    exact_comp: Optional[Component] = None
    for des, comp in comp_map.items():
        if des.upper() == q.upper():
            exact_comp = comp
            break

    # 2. 精确网络名匹配（如 "+3V3" / "I2C_SDA"）
    exact_nets = [n for n in sorted(all_nets) if n.upper() == q.upper()]

    modes: List[str] = []
    if any(k in q_low for k in _SHORT_KW):
        modes.append("power_short")
    if any(k in q_low for k in _MISSING_PWR_KW):
        modes.append("power_missing")
    if any(k in q_low for k in _USB_KW):
        modes.append("usb_fault")
    if any(k in q_low for k in _I2C_KW):
        modes.append("i2c_fault")
    if any(k in q_low for k in _BOOT_UART_KW):
        modes.append("uart_boot_fault")
    if any(k in q_low for k in _SPI_KW):
        modes.append("spi_fault")
    if any(k in q_low for k in _CAN_485_KW):
        modes.append("can_rs485_fault")

    if not modes:
        if exact_comp is not None:
            modes.append("component_lookup")
        elif exact_nets:
            modes.append("power_short" if is_power_net(exact_nets[0]) else "net_lookup")
        elif _extract_voltage_hints(q):
            modes.append("power_short")
        else:
            modes.append("fuzzy_lookup")

    return {
        "modes": modes,
        "exact_component": exact_comp.designator if exact_comp else None,
        "exact_nets": exact_nets,
        "voltage_hints": _extract_voltage_hints(q),
    }


def trace_fault(project: BoardProject, query: str, limit: int = 12) -> Dict[str, Any]:
    """核心故障反查入口：给定板卡工程与故障现象，输出结构化溯源链路与排障步骤。"""
    q = query.strip()
    if not q:
        raise ValueError("故障查询内容不能为空，请输入如 '3V3 短路'、'I2C 无响应' 或网络/位号名称")

    audit = run_circuit_audit(project)
    power_tree = audit["power_tree"]
    power_rails = power_tree["power_rails"]
    power_links = power_tree["power_links"]
    ifaces = audit["interfaces_detected"]
    all_nets = project.all_nets()
    comp_map = project.component_by_designator()
    comp_nets = project.component_nets()
    gnd_probe = project.best_probe_pad(power_tree["gnd_nets"][0]) if power_tree["gnd_nets"] else None

    cls = classify_symptom(q, project)
    modes = cls["modes"]
    primary_mode = modes[0]

    target_nets: List[str] = []
    power_chain: List[Dict[str, Any]] = []
    steps: List[str] = []
    extra_highlight_comps: Set[str] = set()

    # 分模式收敛目标网络、上下游供电链与排障动作
    if primary_mode == "component_lookup" and cls["exact_component"]:
        des = cls["exact_component"]
        comp = comp_map[des]
        extra_highlight_comps.add(des)
        c_nets = sorted(comp_nets.get(des, set()))
        non_gnd = [n for n in c_nets if not is_gnd_net(n)]
        target_nets.extend(non_gnd or c_nets)
        steps.append(f"定位器件 {comp.display_label()} @ ({round(comp.x_mm, 2)}, {round(comp.y_mm, 2)}) mm，先目检方向标记（1脚圆点/丝印极性）与引脚连锡。")
        if comp.ohm is not None:
            steps.append(f"断电用万用表电阻档复核 {des} 实测阻值（设计值约 {comp.ohm:.0f} Ω；在板测量受并联支路影响可能略低）。")
        for pnet in [n for n in c_nets if is_power_net(n)]:
            nom = infer_nominal_voltage(pnet)
            v_str = f"约 {nom:.2f} V" if nom else "设计标称值"
            steps.append(f"核查供电脚网络 {pnet}：断电确认不与 GND 短路，上电测电压应为 {v_str}。")

    elif primary_mode == "power_short":
        matched_rails = _match_power_rails(q, power_rails)
        if not matched_rails:
            matched_rails = power_rails
        for r in matched_rails:
            target_nets.append(r["net"])
            power_chain.extend(_walk_upstream_power_chain(r["net"], power_links))
            power_chain.extend(_walk_downstream_power_chain(r["net"], power_links))
        rail_names = ", ".join(target_nets) if target_nets else "未检测到电源轨"
        steps.append(f"【严禁直接大电流上电】万用表调至蜂鸣档/200Ω档，红黑表笔分别点 {rail_names} 推荐焊盘与 GND，确认对地阻值是否持续 < 50 Ω。")
        steps.append("优先目检并逐个排查排在前列的跨地 MLCC 去耦电容与 TVS 保护管（最易焊锡桥连或受热裂纹击穿）。")
        if power_chain:
            isolators = ", ".join(dict.fromkeys(lk["designator"] for lk in power_chain))
            steps.append(f"若外观无异常，可使用“二分隔离法”：依次断开电源主干上的隔离/稳压器件（{isolators}）后复测两侧对地阻值，快速判断短路发生在前级还是后级负载。")
        steps.append("有可调限流电源时，可将电压限至 1.0 V、电流限至 0.3~0.5 A（烧机法），配合酒精挥发或热成像定位最先发烫器件。")

    elif primary_mode == "power_missing":
        matched_rails = _match_power_rails(q, power_rails)
        if not matched_rails:
            matched_rails = power_rails
        seen_nets: Set[str] = set()
        for r in matched_rails:
            up_links = _walk_upstream_power_chain(r["net"], power_links)
            power_chain.extend(up_links)
            for lk in up_links:
                for n in (lk["from_net"], lk["to_net"]):
                    if n not in seen_nets:
                        seen_nets.add(n)
                        target_nets.append(n)
                extra_highlight_comps.add(lk["designator"])
            if r["net"] not in seen_nets:
                seen_nets.add(r["net"])
                target_nets.append(r["net"])
        # 如果供电起点是 VBUS 且板上有 Type-C CC，也拉入排查
        if any("VBUS" in n.upper() for n in target_nets) and ifaces["usb_cc"]:
            for cc in ifaces["usb_cc"]:
                if cc not in target_nets:
                    target_nets.append(cc)
        steps.append("先断电用蜂鸣档确认目标电源轨没有对地短路（防止后端短路把 LDO/保险丝拉保护导致测出 0 V）。")
        if power_chain:
            chain_txt = " → ".join(
                f"{lk['from_net']} --[{lk['component']}]--> {lk['to_net']}"
                for lk in _dedup_links(power_chain)
            )
            steps.append(f"沿电源树从上游往下游逐级测电压：{chain_txt}。")
        else:
            steps.append(f"直流电压档黑表笔接 GND，依次点测目标电源轨（{', '.join(target_nets) or '电源输入'}）并对比标称电压 ±5%。")
        if ifaces["usb_cc"]:
            steps.append("若使用双头 Type-C 线供电且 VBUS 为 0 V，请重点核查 CC1/CC2 是否各自独立焊接 5.1 kΩ 下拉电阻到 GND。")

    elif primary_mode == "usb_fault":
        usb_diff = [p for p in ifaces["diff_pairs"] if p.startswith("USB:")]
        for item in usb_diff:
            pair_part = item.split(":", 1)[1]
            target_nets.extend(pair_part.split("/"))
        target_nets.extend(ifaces["usb_cc"])
        for r in power_rails:
            if "VBUS" in r["net"].upper() or "5V" in r["net"].upper():
                target_nets.append(r["net"])
        steps.append("第一步测供电：确认 VBUS 上电后稳定输出 5.0 V ± 5%；若双头 C-to-C 线输出 0 V，优先核查 CC1/CC2 各自独立 5.1 kΩ 下拉电阻。")
        steps.append("第二步查差分线：断电测 USB D+/D- 对地二极管压降应基本一致（约 0.4~0.7 V），排除 ESD 击穿或引脚连锡。")
        steps.append("第三步查主控与晶振：确认 MCU 3.3 V 供电正常且外部晶振起振（USB 枚举对时钟精度敏感），检查是否误把 D+/D- 反接。")

    elif primary_mode == "i2c_fault":
        target_nets.extend(ifaces["i2c"])
        steps.append("第一步测空闲静态电平：上电但未通信时，万用表测 SDA 与 SCL 对地电压应均接近上拉电源（如 3.3 V）；若某线长期为 0 V，说明存在对地短路、缺上拉或某从机芯片拉死总线。")
        steps.append("第二步核查上拉电阻：确认 SDA/SCL 均已接 2.2 kΩ ~ 10 kΩ（常用 4.7 kΩ）上拉电阻至正确电源轨，且未虚焊。")
        steps.append("第三步查地址与波形：示波器或逻辑分析仪抓起始信号（START）与 7-bit 设备地址（注意 7-bit/8-bit 左移写法差异），观察 ACK 位是否拉低。")

    elif primary_mode == "uart_boot_fault":
        target_nets.extend(ifaces["uart"])
        for n in sorted(all_nets):
            if re.search(r"(^|[_-])(BOOT\d*|NRST|RESET|SWDIO|SWCLK|SWD)\d*$", n, re.IGNORECASE):
                target_nets.append(n)
        for c in project.components:
            if c.role == "crystal":
                extra_highlight_comps.add(c.designator)
                for n in sorted(comp_nets.get(c.designator, set())):
                    if not is_gnd_net(n):
                        target_nets.append(n)
        steps.append("第一步核查供电与复位：先确认主控 VDD/3V3 稳定达标，再测 NRST/RESET 引脚电平应为高电平（正常运行时不可一直被拉低）。")
        steps.append("第二步核查启动脚与时钟：核对 BOOT0/Strapping 引脚上下拉配置是否符合正常启动/烧录模式，并用示波器 10x 探头确认晶振起振。")
        steps.append("第三步核查串口/下载线序：确认串口 TX↔RX 交叉连接、共地（GND 已接）且波特率一致；SWD 烧录失败时检查 SWDIO/SWCLK 是否有虚焊或复用冲突。")

    elif primary_mode == "spi_fault":
        target_nets.extend(ifaces["spi"])
        for n in sorted(all_nets):
            if re.search(r"(^|[_-])(SPI\d*[_-]?)?(CS|NSS|SS)\d*$", n, re.IGNORECASE):
                target_nets.append(n)
        steps.append("核查片选与线序：确认 MOSI→MOSI、MISO→MISO（SPI 不交叉），测片选 CS 在通信瞬间是否正常拉低。")
        steps.append("核查时钟与供电：示波器测 SCLK 是否有方波输出，确认 SPI 模式（CPOL/CPHA）及从机芯片供电正常。")

    elif primary_mode == "can_rs485_fault":
        for item in ifaces["diff_pairs"]:
            if item.startswith(("CAN:", "RS485:")):
                target_nets.extend(item.split(":", 1)[1].split("/"))
        for n in sorted(all_nets):
            if re.search(r"(^|[_-])(CAN|485|RS485)", n, re.IGNORECASE):
                target_nets.append(n)
        steps.append("第一步断电测终端电阻：万用表电阻档直测 CAN_H/CAN_L（或 485 A/B）两线间阻值，单节点应约 120 Ω，双端完整总线应约 60 Ω。")
        steps.append("第二步测显隐性电平与接反：上电空载测总线差分电压，确认 H/L 或 A/B 未反接，且收发器芯片供电与 TXD/RXD/DE 引脚正常。")

    elif primary_mode == "net_lookup" and cls["exact_nets"]:
        target_nets.extend(cls["exact_nets"])
        n = cls["exact_nets"][0]
        steps.append(f"网络 `{n}` 已定位：断电可按推荐焊盘测量通断及对地阻值，上电按原理图核对预期电平/波形。")

    else:
        # 模糊匹配网络名或器件型号/位号
        q_up = q.upper()
        matched_nets = [n for n in sorted(all_nets) if q_up in n.upper()]
        matched_comps = [
            c.designator for c in project.components
            if q_up in c.designator.upper() or q_up in c.part_number.upper() or q_up in c.value.upper()
        ]
        target_nets.extend(matched_nets[:8])
        for d in matched_comps[:6]:
            extra_highlight_comps.add(d)
            for n in sorted(comp_nets.get(d, set())):
                if not is_gnd_net(n):
                    target_nets.append(n)
        if target_nets or extra_highlight_comps:
            steps.append(f"已按关键词 `{q}` 在网表与器件清单中匹配到关联节点，请对照推荐焊盘与关联器件逐项点测。")
        else:
            steps.append(f"当前板卡中未直接匹配到与 `{q}` 对应的网络或器件；可尝试输入板卡已有电源轨（如 {', '.join(r['net'] for r in power_rails[:4]) or 'GND'}）或器件位号进行反查。")

    # 去重保序
    target_nets = list(dict.fromkeys(n for n in target_nets if n))
    dedup_chain = _dedup_links(power_chain)

    suspects = _rank_suspects_for_nets(project, target_nets, mode=primary_mode, limit=limit)
    # 若直接查位号或存在晶振等额外高亮器件，确保其进入高亮列表
    highlight_designators = list(
        dict.fromkeys(list(extra_highlight_comps) + [s["designator"] for s in suspects])
    )

    probe_pads = [_format_probe(project.best_probe_pad(n), n) for n in target_nets[:8]]
    target_net_set = set(target_nets)
    related_findings = [
        f for f in audit["findings"]
        if any(part in target_net_set for part in str(f.get("net", "")).split("/"))
        or (cls["exact_component"] and cls["exact_component"] in str(f.get("target", "")))
    ]

    net_len = project.net_trace_length_mm()
    net_vias = project.net_via_count()
    net_metrics = [
        {
            "net": n,
            "pad_count": len(project.pads_by_net().get(n, [])),
            "trace_length_mm": round(net_len.get(n, 0.0), 3),
            "via_count": net_vias.get(n, 0),
        }
        for n in target_nets[:10]
    ]

    return {
        "query": q,
        "matched_modes": modes,
        "primary_mode": primary_mode,
        "target_nets": target_nets,
        "net_metrics": net_metrics,
        "gnd_reference": _format_probe(gnd_probe, power_tree["gnd_nets"][0]) if power_tree["gnd_nets"] else None,
        "probe_pads": probe_pads,
        "power_chain": dedup_chain,
        "related_audit_findings": related_findings,
        "ranked_suspects": suspects,
        "troubleshooting_steps": steps,
        "highlight_nets": target_nets,
        "highlight_designators": highlight_designators,
    }


def _dedup_links(links: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: Set[Tuple[str, str, str]] = set()
    out: List[Dict[str, Any]] = []
    for lk in links:
        key = (lk["designator"], lk["from_net"], lk["to_net"])
        if key not in seen:
            seen.add(key)
            out.append(lk)
    return out


def render_trace_markdown(result: Dict[str, Any]) -> str:
    """将结构化故障溯源结果渲染为清晰易读的中文 Markdown 排障指南。"""
    lines: List[str] = [
        f"# 故障现象反向追踪报告：`{result['query']}`",
        "",
        f"- **识别故障类型**：`{', '.join(result['matched_modes'])}`",
        f"- **锁定关联网络**：{', '.join(f'`{n}`' for n in result['target_nets']) or '（无直接匹配网络）'}",
        "",
    ]

    if result["related_audit_findings"]:
        lines.append("## 命中打样/电路防呆告警（优先核查！）")
        for f in result["related_audit_findings"]:
            lines.append(f"- **[{f['severity']} / {f['rule_id']}]** `{f['net']}`：{f['message']}")
        lines.append("")

    if result["power_chain"]:
        lines.append("## 相关电源树链路")
        for lk in result["power_chain"]:
            lines.append(f"- `{lk['from_net']}` → **{lk['component']}** ({lk['role']}) → `{lk['to_net']}`")
        lines.append("")

    if result["probe_pads"]:
        lines.append("## 推荐万用表 / 示波器点测焊盘")
        if result.get("gnd_reference") and result["gnd_reference"].get("found"):
            lines.append(f"- **地笔参考（GND）**：`{result['gnd_reference']['label']}`")
        for p in result["probe_pads"]:
            lines.append(f"- **`{p['net']}`**：`{p['label']}`")
        lines.append("")

    if result["ranked_suspects"]:
        lines.append("## 按排查优先级排序的嫌疑器件")
        for idx, s in enumerate(result["ranked_suspects"], 1):
            pins = ", ".join(f"Pin {x['pad_num']}({x['net']})" for x in s["probe_pins"])
            lines.append(
                f"{idx}. **`{s['label']}`** [{s['role']}] @ `({s['xy_mm'][0]}, {s['xy_mm'][1]}) mm` — {s['reason']}"
                + (f"（关联脚：{pins}）" if pins else "")
            )
        lines.append("")

    lines.append("## 分步排障建议")
    for idx, step in enumerate(result["troubleshooting_steps"], 1):
        lines.append(f"{idx}. {step}")
    lines.append("")
    return "\n".join(lines)
