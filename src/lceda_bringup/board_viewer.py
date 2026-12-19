"""零依赖交互式 2D PCB 上电点测与故障高亮网页看板生成器（Board Viewer）。

输出单个完全自包含（Zero-CDN、离线可用）的 HTML/SVG 工程工作台：
- 精准还原嘉立创 .eprj3 / .epro2 板框、顶/底层走线、过孔、焊盘（含旋转角与通孔）及位号丝印；
- 左侧集成三大交互面板：
  1. 「上电工单（Bring-up）」：点击 Stage 0/1/2 任意步骤，板图实时高亮对应网络，标注红黑表笔落点与短路嫌疑器件序号；
  2. 「故障反查（Fault Trace）」：输入自然语言现象（如 "3V3 短路"、"3V3 没电压"、"USB 无法识别"、"I2C 无响应"）或任意位号/网络名，离线实时反推排障链路并高亮板图；
  3. 「防呆体检（Audit）」：汇总 P0/P1 告警、接口清单与 DFT 测试点覆盖率，点击直达隐患点位。
- 画布支持滚轮缩放、拖拽平移、图层开关、焊盘/器件悬停坐标 HUD 及点击反查整条网络。
"""

from __future__ import annotations

import html
import json
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from .bringup_plan import generate_bringup_plan
from .circuit_audit import run_circuit_audit
from .fault_tracer import trace_fault
from .models import BoardProject, Pad


def _safe_json_for_script(obj: Any) -> str:
    """将对象序列化为可安全嵌入 <script> 标签的 JSON 字符串。"""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _compute_bounds(project: BoardProject) -> Tuple[float, float, float, float]:
    """计算板卡绘制边界（优先使用板框，缺失时自动依据焊盘/器件/走线外扩 4 mm）。"""
    if project.outline:
        o = project.outline
        if o.max_x_mm > o.min_x_mm and o.max_y_mm > o.min_y_mm:
            return (o.min_x_mm, o.min_y_mm, o.max_x_mm, o.max_y_mm)

    xs: List[float] = []
    ys: List[float] = []
    for p in project.pads:
        xs.append(p.x_mm)
        ys.append(p.y_mm)
    for c in project.components:
        xs.append(c.x_mm)
        ys.append(c.y_mm)
    for t in project.traces:
        xs.extend([t.start_mm[0], t.end_mm[0]])
        ys.extend([t.start_mm[1], t.end_mm[1]])
    if not xs:
        return (0.0, 0.0, 60.0, 40.0)
    margin = 4.0
    return (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)


def _build_quick_symptoms(audit: Dict[str, Any]) -> List[str]:
    """根据当前板卡实际识别到的电源轨与通信接口自动生成一键排障快捷标签。"""
    chips: List[str] = []
    rails = audit["power_tree"]["power_rails"]
    # 优先展示 3.3V / 5V / VBUS 等常见核心轨
    prioritized = sorted(
        rails,
        key=lambda r: (
            0 if r.get("nominal_v") == 3.3 else 1 if r.get("nominal_v") == 5.0 else 2,
            r["net"],
        ),
    )
    for r in prioritized[:2]:
        chips.append(f"{r['net']} 短路")
        chips.append(f"{r['net']} 没电压")

    ifaces = audit["interfaces_detected"]
    if ifaces["i2c"]:
        chips.append("I2C 无响应")
    if ifaces["usb_cc"] or any(p.startswith("USB:") for p in ifaces["diff_pairs"]):
        chips.append("USB 无法识别")
    if ifaces["uart"] or ifaces["crystals"]:
        chips.append("串口乱码 / 不启动")
    if any(p.startswith(("CAN:", "RS485:")) for p in ifaces["diff_pairs"]):
        chips.append("CAN/485 通信失败")
    if ifaces["spi"]:
        chips.append("SPI 读不到")
    return chips[:8]


def _serialize_board_payload(
    project: BoardProject,
    audit: Dict[str, Any],
    plan: Dict[str, Any],
    initial_symptom: Optional[str] = None,
) -> Dict[str, Any]:
    """组装供 2D 交互画布与前端离线故障引擎使用的紧凑数据包。"""
    min_x, min_y, max_x, max_y = _compute_bounds(project)
    y_flip_sum = min_y + max_y

    def fy(y: float) -> float:
        return round(y_flip_sum - y, 3)

    # 聚合每个器件的焊盘包围盒，用于绘制清晰的丝印封装轮廓框
    pads_by_comp: Dict[str, List[Pad]] = defaultdict(list)
    for p in project.pads:
        if p.designator and p.designator != "BOARD":
            pads_by_comp[p.designator].append(p)

    comp_nets = project.component_nets()
    comps_payload: List[Dict[str, Any]] = []
    for c in project.components:
        cpads = pads_by_comp.get(c.designator, [])
        if cpads:
            pad_xs = [p.x_mm for p in cpads]
            pad_ys = [p.y_mm for p in cpads]
            pad_half_x = max((max(p.width_mm, 0.6) / 2.0 for p in cpads), default=0.5)
            pad_half_y = max((max(p.height_mm, 0.6) / 2.0 for p in cpads), default=0.5)
            bx0 = min(pad_xs) - max(pad_half_x, 0.4) - 0.25
            bx1 = max(pad_xs) + max(pad_half_x, 0.4) + 0.25
            by0 = min(pad_ys) - max(pad_half_y, 0.4) - 0.25
            by1 = max(pad_ys) + max(pad_half_y, 0.4) + 0.25
        else:
            bx0, bx1 = c.x_mm - 1.2, c.x_mm + 1.2
            by0, by1 = c.y_mm - 0.8, c.y_mm + 0.8

        svg_top = fy(by1)
        svg_bot = fy(by0)
        comps_payload.append({
            "designator": c.designator,
            "label": c.display_label(),
            "part_number": c.part_number,
            "value": c.value,
            "footprint": c.footprint_name,
            "role": c.role,
            "layer_id": c.layer_id,
            "ohm": c.ohm,
            "x_mm": round(c.x_mm, 2),
            "y_mm": round(c.y_mm, 2),
            "sx": round((bx0 + bx1) / 2.0, 3),
            "sy": round((svg_top + svg_bot) / 2.0, 3),
            "box": [round(bx0, 3), round(svg_top, 3), round(max(bx1 - bx0, 1.0), 3), round(max(svg_bot - svg_top, 1.0), 3)],
            "nets": sorted(comp_nets.get(c.designator, set())),
        })

    pads_payload: List[Dict[str, Any]] = []
    for p in project.pads:
        pw = p.width_mm if p.width_mm > 0.05 else max(p.hole_mm * 1.4, 0.8)
        ph = p.height_mm if p.height_mm > 0.05 else max(p.hole_mm * 1.4, 0.8)
        pads_payload.append({
            "designator": p.designator,
            "pad_num": p.pad_num,
            "net": p.net,
            "layer_id": p.layer_id,
            "x_mm": round(p.x_mm, 2),
            "y_mm": round(p.y_mm, 2),
            "sx": round(p.x_mm, 3),
            "sy": fy(p.y_mm),
            "w": round(pw, 3),
            "h": round(ph, 3),
            "hole": round(p.hole_mm, 3),
            "plated": p.plated,
            "angle": round(-p.angle_deg, 1),
        })

    traces_payload: List[Dict[str, Any]] = []
    for t in project.traces:
        traces_payload.append({
            "net": t.net,
            "layer_id": t.layer_id,
            "x1": round(t.start_mm[0], 3),
            "y1": fy(t.start_mm[1]),
            "x2": round(t.end_mm[0], 3),
            "y2": fy(t.end_mm[1]),
            "w": round(max(t.width_mm, 0.12), 3),
        })

    vias_payload: List[Dict[str, Any]] = []
    for v in project.vias:
        vias_payload.append({
            "net": v.net,
            "sx": round(v.x_mm, 3),
            "sy": fy(v.y_mm),
            "d": round(max(v.diameter_mm, 0.4), 3),
            "hole": round(max(v.hole_mm, 0.2), 3),
        })

    # 预计算快捷故障症状结果（后端 Python 算法精确结果，零偏差）
    quick_symptoms = _build_quick_symptoms(audit)
    precomputed_traces: Dict[str, Any] = {}
    for sym in quick_symptoms:
        precomputed_traces[sym] = trace_fault(project, sym)

    initial_trace: Optional[Dict[str, Any]] = None
    if initial_symptom and initial_symptom.strip():
        initial_trace = trace_fault(project, initial_symptom.strip())
        precomputed_traces[initial_symptom.strip()] = initial_trace

    gnd_nets = audit["power_tree"]["gnd_nets"]
    gnd_pad = project.best_probe_pad(gnd_nets[0]) if gnd_nets else None

    return {
        "meta": {
            "pcb_name": project.pcb_name,
            "source_path": project.source_path,
            "min_x": round(min_x, 3),
            "min_y": round(min_y, 3),
            "max_x": round(max_x, 3),
            "max_y": round(max_y, 3),
            "width_mm": round(max_x - min_x, 2),
            "height_mm": round(max_y - min_y, 2),
            "y_flip_sum": round(y_flip_sum, 3),
            "component_count": len(project.components),
            "pad_count": len(project.pads),
            "trace_count": len(project.traces),
            "via_count": len(project.vias),
            "net_count": len(project.all_nets()),
        },
        "gnd_probe": {
            "designator": gnd_pad.designator,
            "pad_num": gnd_pad.pad_num,
            "net": gnd_pad.net,
            "x_mm": round(gnd_pad.x_mm, 2),
            "y_mm": round(gnd_pad.y_mm, 2),
            "sx": round(gnd_pad.x_mm, 3),
            "sy": fy(gnd_pad.y_mm),
        } if gnd_pad else None,
        "components": comps_payload,
        "pads": pads_payload,
        "traces": traces_payload,
        "vias": vias_payload,
        "audit": audit,
        "plan": plan,
        "quick_symptoms": quick_symptoms,
        "precomputed_traces": precomputed_traces,
        "initial_symptom": initial_symptom.strip() if initial_symptom else "",
    }


def render_board_viewer_html(
    project: BoardProject,
    initial_symptom: Optional[str] = None,
) -> str:
    """生成单文件零依赖交互式 2D PCB 上电调试与故障排错 HTML 看板。"""
    audit = run_circuit_audit(project)
    plan = generate_bringup_plan(project)
    payload = _serialize_board_payload(project, audit, plan, initial_symptom=initial_symptom)
    title_text = html.escape(f"LCEDA-Bringup 2D 调试看板 — {project.pcb_name}")
    data_json = _safe_json_for_script(payload)

    return _HTML_TEMPLATE.replace("__TITLE__", title_text).replace("__BOARD_DATA_JSON__", data_json)


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__</title>
<style>
  :root {
    /* 默认：嘉立创 EDA 专业版 V4 亮色工业界面 + 高对比经典 PCB 画布 */
    --bg: #f1f5f9;
    --panel: #ffffff;
    --panel-2: #f8fafc;
    --border: #dbe3ee;
    --border-strong: #cbd5e1;
    --text: #0f172a;
    --muted: #475569;
    --accent: #1677ff;
    --accent-soft: rgba(22, 119, 255, 0.10);
    --amber: #d97706;
    --green: #16a34a;
    --red: #dc2626;
    --blue-txt: #0284c7;
    --purple: #9333ea;
    --shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
  }
  body.dark {
    --bg: #0b1120;
    --panel: #111827;
    --panel-2: #1e293b;
    --border: #334155;
    --border-strong: #475569;
    --text: #e2e8f0;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --accent-soft: rgba(56, 189, 248, 0.14);
    --amber: #f59e0b;
    --green: #22c55e;
    --red: #f43f5e;
    --blue-txt: #7dd3fc;
    --purple: #a855f7;
    --shadow: 0 2px 6px rgba(0, 0, 0, 0.35);
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; height: 100%; width: 100%;
    background: var(--bg); color: var(--text);
    font-family: "Microsoft YaHei", "PingFang SC", "Segoe UI", system-ui, sans-serif;
    overflow: hidden;
  }
  .app { display: flex; flex-direction: column; height: 100vh; }

  /* 顶部工业软件工具栏 */
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 8px 16px; background: var(--panel); border-bottom: 1px solid var(--border);
    box-shadow: var(--shadow); flex-shrink: 0; flex-wrap: wrap; z-index: 10;
  }
  .brand { display: flex; align-items: center; gap: 11px; }
  .brand-logo {
    background: linear-gradient(135deg, #1677ff, #06b6d4); color: #ffffff;
    font-weight: 800; font-size: 12px; padding: 4px 10px; border-radius: 6px; letter-spacing: 0.4px;
    box-shadow: 0 2px 6px rgba(22, 119, 255, 0.28);
  }
  .brand-title { font-weight: 700; font-size: 14.5px; color: var(--text); }
  .brand-meta { font-size: 12px; color: var(--muted); }
  .badges { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .badge {
    font-size: 11.5px; padding: 2px 9px; border-radius: 999px; font-weight: 600;
    border: 1px solid var(--border); background: var(--panel-2); color: var(--muted);
  }
  .badge.ok { color: #15803d; border-color: #bbf7d0; background: #f0fdf4; }
  .badge.warn { color: #b45309; border-color: #fde68a; background: #fffbeb; }
  .badge.err { color: #dc2626; border-color: #fecaca; background: #fef2f2; }
  body.dark .badge.ok { color: #86efac; border-color: #166534; background: #052e16; }
  body.dark .badge.warn { color: #fde68a; border-color: #92400e; background: #451a03; }
  body.dark .badge.err { color: #fca5a5; border-color: #991b1b; background: #450a0a; }
  .toolbar-controls { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .btn {
    background: var(--panel); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 6px; padding: 5px 10px; font-size: 12px; font-weight: 500; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px;
    transition: background 0.12s, border-color 0.12s, color 0.12s;
  }
  .btn:hover { background: var(--panel-2); border-color: var(--accent); color: var(--accent); }
  .btn.active { background: #1677ff; border-color: #1677ff; color: #ffffff; }
  .btn.active:hover { background: #0958d9; color: #ffffff; }
  .btn.primary { background: #1677ff; border-color: #1677ff; color: #ffffff; font-weight: 600; }
  .btn.primary:hover { background: #0958d9; }
  .sw { display: inline-block; width: 8px; height: 8px; border-radius: 2px; flex-shrink: 0; }

  /* 主体双栏 */
  .main { display: flex; flex: 1; min-height: 0; }
  .sidebar {
    width: 392px; min-width: 320px; max-width: 44vw;
    background: var(--bg); border-right: 1px solid var(--border);
    display: flex; flex-direction: column; min-height: 0;
  }
  .tabs { display: flex; background: var(--panel); border-bottom: 1px solid var(--border); flex-shrink: 0; }
  .tab {
    flex: 1; padding: 11px 6px; text-align: center; font-size: 13px; font-weight: 600;
    color: var(--muted); cursor: pointer; border-bottom: 2px solid transparent;
    background: transparent; border-top: 0; border-left: 0; border-right: 0;
  }
  .tab:hover { color: var(--text); }
  .tab.active { color: var(--accent); border-bottom-color: var(--accent); background: var(--accent-soft); }
  .tab-pane { flex: 1; overflow-y: auto; padding: 12px; display: none; }
  .tab-pane.active { display: block; }

  /* 卡片与列表 */
  .section-title {
    font-size: 12px; font-weight: 700; color: var(--accent); text-transform: uppercase;
    letter-spacing: 0.4px; margin: 12px 0 7px; display: flex; align-items: center; justify-content: space-between;
  }
  .section-title:first-child { margin-top: 0; }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 8px;
    padding: 10px 11px; margin-bottom: 8px; cursor: pointer; box-shadow: var(--shadow);
    transition: border-color 0.12s, box-shadow 0.12s, background 0.12s;
  }
  .card:hover { border-color: var(--accent); box-shadow: 0 2px 8px rgba(22, 119, 255, 0.12); }
  .card.selected { border-color: var(--accent); background: var(--accent-soft); box-shadow: 0 0 0 1px var(--accent); }
  .card-head { display: flex; align-items: flex-start; gap: 7px; font-size: 13px; font-weight: 600; color: var(--text); }
  .card-sub { font-size: 11.5px; color: var(--muted); margin-top: 5px; line-height: 1.5; }
  .mono { font-family: "Cascadia Code", "Consolas", monospace; }
  .txt-red { color: var(--red); font-weight: 600; }
  .txt-blue { color: var(--blue-txt); font-weight: 600; }
  .txt-amber { color: var(--amber); font-weight: 600; }
  .txt-green { color: var(--green); font-weight: 600; }
  .pill {
    display: inline-block; padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 600;
    background: var(--panel-2); color: var(--muted); border: 1px solid var(--border); margin: 2px 4px 2px 0;
  }
  .pill.pwr { background: #fffbeb; color: #b45309; border-color: #fde68a; }
  .pill.p0 { background: #fef2f2; color: #dc2626; border-color: #fecaca; }
  .pill.p1 { background: #fffbeb; color: #d97706; border-color: #fde68a; }
  .pill.role { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
  body.dark .pill.pwr { background: rgba(245,158,11,0.18); color: #fcd34d; border-color: rgba(245,158,11,0.35); }
  body.dark .pill.p0 { background: rgba(239,68,68,0.22); color: #fca5a5; border-color: rgba(239,68,68,0.4); }
  body.dark .pill.p1 { background: rgba(245,158,11,0.22); color: #fde68a; border-color: rgba(245,158,11,0.4); }
  body.dark .pill.role { background: rgba(56,189,248,0.16); color: #7dd3fc; border-color: rgba(56,189,248,0.35); }

  .search-row { display: flex; gap: 6px; margin-bottom: 8px; }
  .search-input {
    flex: 1; background: var(--panel); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 6px; padding: 7px 10px; font-size: 13px; outline: none;
  }
  .search-input:focus { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
  .chip-wrap { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 10px; }
  .chip {
    font-size: 11.5px; padding: 3px 9px; border-radius: 999px; cursor: pointer;
    background: var(--panel); border: 1px solid var(--border-strong); color: var(--muted);
  }
  .chip:hover { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }

  .suspect-item {
    display: flex; gap: 8px; align-items: flex-start;
    padding: 8px 9px; border-radius: 7px; background: var(--panel); border: 1px solid var(--border);
    margin-bottom: 6px; cursor: pointer; box-shadow: var(--shadow);
  }
  .suspect-item:hover { border-color: var(--amber); }
  .rank-dot {
    width: 21px; height: 21px; border-radius: 50%; flex-shrink: 0;
    background: #f59e0b; color: #ffffff; font-weight: 800; font-size: 11px;
    display: flex; align-items: center; justify-content: center; margin-top: 1px;
  }
  .step-list { margin: 4px 0 0; padding-left: 18px; font-size: 12px; color: var(--text); line-height: 1.6; }
  .step-list li { margin-bottom: 4px; }

  /* 交互式实测录数与验收报告栏 */
  .log-summary {
    background: var(--panel); border: 1px solid var(--border); border-radius: 8px;
    padding: 9px 11px; margin-bottom: 10px; box-shadow: var(--shadow);
  }
  .log-summary-top { display: flex; justify-content: space-between; align-items: center; font-size: 12px; font-weight: 600; margin-bottom: 6px; }
  .log-bar { height: 6px; border-radius: 999px; background: var(--panel-2); overflow: hidden; border: 1px solid var(--border); margin-bottom: 8px; }
  .log-bar-fill { height: 100%; background: linear-gradient(90deg, #16a34a, #22c55e); transition: width 0.2s; }
  .log-actions { display: flex; gap: 6px; flex-wrap: wrap; }
  .log-actions .btn { padding: 4px 8px; font-size: 11.5px; }
  .meas-row {
    display: flex; align-items: center; gap: 5px; margin-top: 7px; padding-top: 6px;
    border-top: 1px dashed var(--border); flex-wrap: wrap;
  }
  .meas-input {
    flex: 1; min-width: 108px; background: var(--panel-2); color: var(--text);
    border: 1px solid var(--border-strong); border-radius: 5px; padding: 3px 7px; font-size: 11.5px;
    outline: none; font-family: "Cascadia Code", "Consolas", monospace;
  }
  .meas-input:focus { border-color: var(--accent); background: var(--panel); }
  .status-chip {
    font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 4px;
    border: 1px solid var(--border-strong); background: var(--panel-2); color: var(--muted); cursor: pointer;
  }
  .status-chip.pass { background: #dcfce7; color: #15803d; border-color: #86efac; }
  .status-chip.fail { background: #fee2e2; color: #dc2626; border-color: #fca5a5; }
  body.dark .status-chip.pass { background: #052e16; color: #86efac; border-color: #166534; }
  body.dark .status-chip.fail { background: #450a0a; color: #fca5a5; border-color: #991b1b; }
  .card.st-pass { border-left: 3px solid #16a34a; }
  .card.st-fail { border-left: 3px solid #dc2626; }
  .jump-trace {
    font-size: 11px; color: var(--red); font-weight: 600; cursor: pointer;
    text-decoration: underline; background: none; border: 0; padding: 0 2px;
  }

  /* 右侧嘉立创专业版经典纯黑高对比 PCB 画布 */
  .canvas-wrap {
    flex: 1; position: relative; overflow: hidden;
    background: #000000;
    user-select: none;
  }
  svg#pcb-svg { width: 100%; height: 100%; display: block; cursor: grab; }
  svg#pcb-svg.panning { cursor: grabbing; }

  /* 浮层 HUD 与嘉立创风格图层图例 */
  .hud-banner {
    position: absolute; top: 10px; left: 12px; right: 12px; pointer-events: none;
    display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
  }
  .active-banner {
    pointer-events: auto; background: rgba(15, 23, 42, 0.92); color: #f8fafc; border: 1px solid #00e5ff;
    border-radius: 8px; padding: 8px 12px; font-size: 12px; max-width: 560px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.5); backdrop-filter: blur(6px); display: none;
  }
  .active-banner.show { display: block; }
  .legend {
    pointer-events: auto; background: rgba(18, 22, 30, 0.90); border: 1px solid #334155;
    border-radius: 8px; padding: 6px 11px; font-size: 11.5px; color: #e2e8f0;
    display: flex; gap: 11px; flex-wrap: wrap; align-items: center;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.45);
  }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: middle; }
  .tooltip {
    position: absolute; pointer-events: none; z-index: 20;
    background: rgba(15, 23, 42, 0.96); border: 1px solid #38bdf8; color: #f8fafc;
    border-radius: 7px; padding: 7px 10px; font-size: 12px; line-height: 1.5;
    box-shadow: 0 8px 24px rgba(0,0,0,0.55); display: none; max-width: 290px;
  }
  .bottom-status {
    position: absolute; bottom: 10px; left: 12px; right: 12px; pointer-events: none;
    display: flex; justify-content: space-between; align-items: center; font-size: 11.5px; color: #cbd5e1;
  }
  .status-pill {
    pointer-events: auto; background: rgba(18, 22, 30, 0.90); border: 1px solid #334155;
    padding: 4px 10px; border-radius: 6px;
  }

  /* SVG 元素高亮态（嘉立创高对比选中发光） */
  .dimmed { opacity: 0.24 !important; }
  .hl-trace { stroke: #00f0ff !important; opacity: 1 !important; filter: drop-shadow(0 0 0.7px #00f0ff); }
  .hl-pad { stroke: #ffffff !important; stroke-width: 0.20 !important; fill: #00f0ff !important; opacity: 1 !important; }
  .hl-comp-box { stroke: #ffe600 !important; stroke-width: 0.30 !important; fill: rgba(255, 230, 0, 0.14) !important; opacity: 1 !important; }
  .hl-comp-text { fill: #fff59d !important; font-weight: 800 !important; opacity: 1 !important; }
  @keyframes pulseRing {
    0% { transform: scale(1); opacity: 0.98; }
    70% { transform: scale(1.65); opacity: 0.18; }
    100% { transform: scale(1); opacity: 0.98; }
  }
  .pulse { transform-box: fill-box; transform-origin: center; animation: pulseRing 1.5s infinite ease-in-out; }
</style>
</head>
<body>
<div class="app">
  <header class="topbar">
    <div class="brand">
      <span class="brand-logo">LCEDA-Bringup</span>
      <div>
        <div class="brand-title" id="pcb-title"></div>
        <div class="brand-meta" id="pcb-meta"></div>
      </div>
      <div class="badges" id="audit-badges"></div>
    </div>
    <div class="toolbar-controls">
      <button class="btn active" id="toggle-top" title="切换顶层走线"><i class="sw" style="background:#ff3b30"></i>顶层 Top</button>
      <button class="btn active" id="toggle-bot" title="切换底层走线"><i class="sw" style="background:#2979ff"></i>底层 Bot</button>
      <button class="btn active" id="toggle-silk" title="切换器件丝印位号"><i class="sw" style="background:#f8fafc;border:1px solid #94a3b8"></i>丝印 Silk</button>
      <button class="btn" id="btn-fit" title="快捷键 F">适配板框</button>
      <button class="btn" id="btn-clear" title="快捷键 Esc">清除高亮</button>
      <button class="btn" id="btn-theme" title="切换嘉立创亮色/深色主题">深色模式</button>
    </div>
  </header>

  <div class="main">
    <aside class="sidebar">
      <nav class="tabs">
        <button class="tab active" data-tab="plan">⚡ 上电工单</button>
        <button class="tab" data-tab="trace">🧭 故障反查</button>
        <button class="tab" data-tab="audit">🔍 防呆体检</button>
      </nav>
      <div class="tab-pane active" id="pane-plan"></div>
      <div class="tab-pane" id="pane-trace"></div>
      <div class="tab-pane" id="pane-audit"></div>
    </aside>

    <section class="canvas-wrap" id="canvas-wrap">
      <div class="hud-banner">
        <div class="active-banner" id="active-banner"></div>
        <div class="legend">
          <span><i class="dot" style="background:#ff3b30"></i>顶层 TopLayer</span>
          <span><i class="dot" style="background:#2979ff"></i>底层 BottomLayer</span>
          <span><i class="dot" style="background:#d6e2ee;border:1px solid #22c55e"></i>多层通孔 Multi</span>
          <span><i class="dot" style="background:#ff2ed1"></i>板框 Outline</span>
          <span><i class="dot" style="background:#ff3366"></i>红表笔</span>
          <span><i class="dot" style="background:#00e5ff"></i>黑表笔 GND</span>
        </div>
      </div>
      <svg id="pcb-svg" xmlns="http://www.w3.org/2000/svg"></svg>
      <div class="tooltip" id="tooltip"></div>
      <div class="bottom-status">
        <div class="status-pill" id="cursor-coord">滚轮缩放 · 拖拽平移 · 点击任意焊盘/器件高亮整条网络</div>
        <div class="status-pill" id="zoom-label">100%</div>
      </div>
    </section>
  </div>
</div>

<script>
const DATA = __BOARD_DATA_JSON__;
const SVG_NS = "http://www.w3.org/2000/svg";

const state = {
  showTop: true,
  showBot: true,
  showSilk: true,
  viewBox: { x: 0, y: 0, w: 100, h: 100 },
  baseViewBox: { x: 0, y: 0, w: 100, h: 100 },
  panning: false,
  panStart: null,
  selectedCardEl: null,
  doneSteps: new Set(),
  logs: {},
};

const LOG_STORAGE_KEY = `lceda-bringup:log:${DATA.meta.pcb_name}`;

function loadBringupLogs() {
  try {
    const raw = localStorage.getItem(LOG_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") state.logs = parsed;
    }
  } catch (_err) {
    // file:// 沙箱可能禁用 localStorage，降级为内存态
  }
}

function saveBringupLogs() {
  try {
    localStorage.setItem(LOG_STORAGE_KEY, JSON.stringify(state.logs));
  } catch (_err) {
    // ignore storage errors
  }
}

function getAllPlanSteps() {
  const st = DATA.plan.stages;
  return [
    ...st.stage0_power_off_short_check.map((s) => ({ ...s, stage: "S0" })),
    ...st.stage1_power_on_voltage_check.map((s) => ({ ...s, stage: "S1" })),
    ...st.stage2_clock_and_interface_check.map((s) => ({ ...s, stage: "S2" })),
  ];
}

function parseOhmValue(text) {
  const s = String(text || "").trim().replace(/\s+/g, "");
  if (!s) return null;
  if (/^(ol|open|开路|无穷|∞)$/i.test(s)) return Infinity;
  if (/短路|short|蜂鸣|鸣响|beep/i.test(s)) return 0;
  const m = s.match(/^([0-9]+(?:\.[0-9]+)?)(M|m|k|K|ω|Ω|ohm|OHM|r|R)?(?:ω|Ω|ohm|OHM)?$/);
  if (!m) return null;
  const num = parseFloat(m[1]);
  const unit = m[2] || "";
  if (unit === "k" || unit === "K") return num * 1000;
  if (unit === "M") return num * 1e6;
  if (unit === "m") return num * 1e-3;
  return num;
}

function parseVoltValue(text) {
  const s = String(text || "").trim().replace(/\s+/g, "");
  const m = s.match(/^(-?[0-9]+(?:\.[0-9]+)?)\s*v?$/i);
  return m ? parseFloat(m[1]) : null;
}

function evaluateMeasurement(step, rawValue) {
  const v = String(rawValue || "").trim();
  if (!v) return { status: "", hint: "" };
  if (step.stage === "S0") {
    const ohm = parseOhmValue(v);
    if (ohm === null) return { status: "", hint: "已记录（如输入阻值可自动判短路）" };
    if (ohm < 20) return { status: "fail", hint: `实测 ${v} < 20 Ω，疑似对地短路` };
    return { status: "pass", hint: `实测 ${v}，无硬短路` };
  }
  if (step.stage === "S1") {
    const measured = parseVoltValue(v);
    const nomMatch = String(step.expected_voltage || "").match(/([0-9]+(?:\.[0-9]+)?)/);
    if (measured === null || !nomMatch) return { status: "", hint: "已记录" };
    const nom = parseFloat(nomMatch[1]);
    const tol = nom * 0.1;
    if (Math.abs(measured - nom) <= tol) {
      return { status: "pass", hint: `在 ${nom.toFixed(2)}V ±10% 内` };
    }
    const pct = nom > 0 ? (((measured - nom) / nom) * 100).toFixed(1) : "N/A";
    return { status: "fail", hint: `偏差 ${pct}%（预期 ${nom.toFixed(2)}V ±10%）` };
  }
  return { status: "", hint: "已记录" };
}

function buildBringupReportMarkdown() {
  const m = DATA.meta;
  const now = new Date().toLocaleString("zh-CN", { hour12: false });
  const steps = getAllPlanSteps();
  let passCnt = 0, failCnt = 0, doneCnt = 0;
  const rows = [];
  for (const s of steps) {
    const rec = state.logs[s.step_id] || {};
    const st = rec.status || "";
    if (st === "pass") { passCnt++; doneCnt++; }
    else if (st === "fail") { failCnt++; doneCnt++; }
    else if (rec.value) doneCnt++;
    const label = s.stage === "S0" ? `${s.net} 对地短路检查`
      : s.stage === "S1" ? `${s.net} 上电电压（预期 ${s.expected_voltage}）`
      : s.topic;
    const statusText = st === "pass" ? "PASS" : st === "fail" ? "FAIL" : "PENDING";
    rows.push(`| ${s.step_id} | ${s.stage} | ${label} | ${rec.value || "-"} | ${statusText} | ${rec.note || rec.hint || "-"} |`);
  }
  const verdict = failCnt > 0 ? `存在 ${failCnt} 项 FAIL，建议排查后复测` : (doneCnt === steps.length && steps.length > 0 ? "全部实测项 PASS" : `已完成 ${doneCnt}/${steps.length} 项`);
  return [
    `# ${m.pcb_name} 上电调试（Bring-up）验收报告`,
    "",
    `- **生成时间**：${now}`,
    `- **板卡信息**：${m.width_mm} × ${m.height_mm} mm · ${m.component_count} 器件 · ${m.pad_count} 焊盘 · ${m.net_count} 网络`,
    `- **审计摘要**：P0 致命 ${DATA.audit.summary.p0_blocking} / P1 复核 ${DATA.audit.summary.p1_review}`,
    `- **调试结论**：**${verdict}**（已测 ${doneCnt}/${steps.length}，PASS ${passCnt}，FAIL ${failCnt}）`,
    "",
    "| 步骤 | 阶段 | 测试项 | 实测值 | 结论 | 备注/自动判定 |",
    "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ...rows,
    "",
    "> 由 LCEDA-Bringup 2D 调试看板本地离线生成（零云端上传）。",
    "",
  ].join("\n");
}

function downloadTextFile(filename, content, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 100);
}

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function elSvg(tag, attrs = {}) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

function initHeader() {
  const m = DATA.meta;
  document.getElementById("pcb-title").textContent = m.pcb_name;
  document.getElementById("pcb-meta").textContent =
    `${m.width_mm} × ${m.height_mm} mm · ${m.component_count} 器件 · ${m.pad_count} 焊盘 · ${m.net_count} 网络`;
  const sum = DATA.audit.summary;
  const badges = document.getElementById("audit-badges");
  badges.innerHTML =
    `<span class="badge ${sum.p0_blocking === 0 ? "ok" : "err"}">P0 致命: ${sum.p0_blocking}</span>` +
    `<span class="badge ${sum.p1_review === 0 ? "ok" : "warn"}">P1 复核: ${sum.p1_review}</span>` +
    `<span class="badge">电源轨: ${DATA.audit.power_tree.power_rails.length}</span>`;
}

function initSvgBoard() {
  const svg = document.getElementById("pcb-svg");
  const m = DATA.meta;
  const padMargin = Math.max(m.width_mm, m.height_mm) * 0.08 + 4;
  state.baseViewBox = {
    x: m.min_x - padMargin,
    y: m.min_y - padMargin,
    w: m.width_mm + padMargin * 2,
    h: m.height_mm + padMargin * 2,
  };
  state.viewBox = { ...state.baseViewBox };
  applyViewBox();

  svg.innerHTML = "";
  const gBoard = elSvg("g", { id: "layer-board" });
  const gBot = elSvg("g", { id: "layer-bot" });
  const gInner = elSvg("g", { id: "layer-inner" });
  const gTop = elSvg("g", { id: "layer-top" });
  const gVias = elSvg("g", { id: "layer-vias" });
  const gPads = elSvg("g", { id: "layer-pads" });
  const gSilk = elSvg("g", { id: "layer-silk" });
  const gOverlay = elSvg("g", { id: "layer-overlay" });

  // 嘉立创专业版经典高对比纯黑基板 + 精细 CAD 网格 + 亮品红板框（BoardOutline）
  const gridStep = Math.max(m.width_mm, m.height_mm) > 150 ? 10 : 5;
  gBoard.appendChild(elSvg("rect", {
    x: m.min_x, y: m.min_y, width: m.width_mm, height: m.height_mm,
    rx: 0.4, fill: "#07090e", stroke: "#ff2ed1", "stroke-width": 0.40
  }));
  for (let gx = Math.ceil(m.min_x / gridStep) * gridStep; gx < m.max_x; gx += gridStep) {
    gBoard.appendChild(elSvg("line", {
      x1: gx, y1: m.min_y, x2: gx, y2: m.max_y,
      stroke: "rgba(148,163,184,0.13)", "stroke-width": 0.10
    }));
  }
  for (let gy = Math.ceil(m.min_y / gridStep) * gridStep; gy < m.max_y; gy += gridStep) {
    gBoard.appendChild(elSvg("line", {
      x1: m.min_x, y1: gy, x2: m.max_x, y2: gy,
      stroke: "rgba(148,163,184,0.13)", "stroke-width": 0.10
    }));
  }

  // 走线（高饱和嘉立创专业版顶红 #FF3B30 / 底蓝 #2979FF / 内层品紫 #D946EF）
  for (const t of DATA.traces) {
    const color = t.layer_id === 1 ? "#ff3b30" : t.layer_id === 2 ? "#2979ff" : "#d946ef";
    const line = elSvg("line", {
      x1: t.x1, y1: t.y1, x2: t.x2, y2: t.y2,
      stroke: color, "stroke-width": Math.max(t.w, 0.22), "stroke-linecap": "round",
      opacity: 0.94, "data-net": t.net || "", class: "pcb-trace"
    });
    if (t.layer_id === 1) gTop.appendChild(line);
    else if (t.layer_id === 2) gBot.appendChild(line);
    else gInner.appendChild(line);
  }

  // 过孔（亮银镀铜外环 + 锐利钻孔）
  for (const v of DATA.vias) {
    const grp = elSvg("g", { class: "pcb-via", "data-net": v.net || "" });
    grp.appendChild(elSvg("circle", { cx: v.sx, cy: v.sy, r: v.d / 2, fill: "#cbd5e1", opacity: 0.95 }));
    grp.appendChild(elSvg("circle", { cx: v.sx, cy: v.sy, r: v.hole / 2, fill: "#000000" }));
    gVias.appendChild(grp);
  }

  // 焊盘（嘉立创专业版经典：顶层贴片亮红 #FF453A / 底层贴片亮蓝 #389BFF / 多层通孔亮银绿环 #D6E2EE）
  for (const p of DATA.pads) {
    const isTht = p.hole > 0 || p.layer_id === 12;
    const fill = !p.plated ? "#94a3b8" : isTht ? "#d6e2ee" : (p.layer_id === 2 ? "#389bff" : "#ff453a");
    const strokeCol = !p.plated ? "#475569" : isTht ? "#22c55e" : (p.layer_id === 2 ? "#93c5fd" : "#ff9e99");
    const grp = elSvg("g", {
      class: "pcb-pad-group",
      "data-net": p.net || "",
      "data-des": p.designator || "",
      "data-pad": p.pad_num || "",
    });

    let shape;
    if (isTht && Math.abs(p.w - p.h) < 0.25) {
      shape = elSvg("circle", {
        cx: p.sx, cy: p.sy, r: Math.max(p.w, p.h) / 2,
        fill, stroke: strokeCol, "stroke-width": 0.14, opacity: 0.98, class: "pcb-pad"
      });
    } else {
      const attrs = {
        x: p.sx - p.w / 2, y: p.sy - p.h / 2, width: p.w, height: p.h,
        rx: Math.min(p.w, p.h) * 0.16,
        fill, stroke: strokeCol, "stroke-width": 0.08, opacity: 0.96, class: "pcb-pad"
      };
      if (p.angle && Math.abs(p.angle) > 0.1) {
        attrs.transform = `rotate(${p.angle} ${p.sx} ${p.sy})`;
      }
      shape = elSvg("rect", attrs);
    }
    grp.appendChild(shape);
    if (p.hole > 0.05) {
      grp.appendChild(elSvg("circle", { cx: p.sx, cy: p.sy, r: p.hole / 2, fill: "#000000" }));
    }

    grp.addEventListener("mouseenter", (ev) => showTooltip(ev, formatPadTooltip(p)));
    grp.addEventListener("mousemove", moveTooltip);
    grp.addEventListener("mouseleave", hideTooltip);
    grp.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (p.net) {
        highlightBoard({
          title: `网络点查：${p.net}`,
          subtitle: `点击焊盘 ${p.designator}.${p.pad_num} @ (${p.x_mm}, ${p.y_mm}) mm`,
          nets: [p.net],
          designators: p.designator !== "BOARD" ? [p.designator] : [],
          probe: { sx: p.sx, sy: p.sy, label: `${p.designator}.${p.pad_num}` },
        });
      }
    });
    gPads.appendChild(grp);
  }

  // 器件丝印框与位号（嘉立创经典高对比亮黄白顶层丝印 #FFF9C4 / #FFFFFF）
  for (const c of DATA.components) {
    const [bx, by, bw, bh] = c.box;
    const grp = elSvg("g", { class: "pcb-comp", "data-des": c.designator });
    const silkCol = c.layer_id === 2 ? "#7dd3fc" : "#fff9c4";
    const rect = elSvg("rect", {
      x: bx, y: by, width: bw, height: bh, rx: 0.22,
      fill: "rgba(255,255,255,0.03)", stroke: silkCol,
      "stroke-width": 0.16, "stroke-dasharray": c.layer_id === 2 ? "0.4,0.3" : "",
      opacity: 0.85, class: "pcb-comp-box", "data-des": c.designator
    });
    const fontSize = Math.max(0.9, Math.min(2.1, Math.min(bw, bh) * 0.42));
    const txt = elSvg("text", {
      x: c.sx, y: c.sy + fontSize * 0.34, "text-anchor": "middle",
      fill: "#ffffff", "font-size": fontSize, "font-weight": "700", "font-family": "Consolas, monospace",
      "pointer-events": "none", class: "pcb-comp-text", "data-des": c.designator
    });
    txt.textContent = c.designator;

    rect.addEventListener("mouseenter", (ev) => showTooltip(ev, formatCompTooltip(c)));
    rect.addEventListener("mousemove", moveTooltip);
    rect.addEventListener("mouseleave", hideTooltip);
    rect.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const nonGnd = c.nets.filter((n) => !/^([+-]?)(GND|PGND|AGND|DGND|VSS)\d*$/i.test(n));
      highlightBoard({
        title: `器件反查：${c.label}`,
        subtitle: `角色 ${c.role} · 坐标 (${c.x_mm}, ${c.y_mm}) mm · 关联网络: ${c.nets.join(", ") || "无"}`,
        nets: nonGnd.length ? nonGnd : c.nets,
        designators: [c.designator],
      });
    });

    grp.appendChild(rect);
    grp.appendChild(txt);
    gSilk.appendChild(grp);
  }

  svg.append(gBoard, gBot, gInner, gTop, gVias, gPads, gSilk, gOverlay);
}

function formatPadTooltip(p) {
  const comp = DATA.components.find((c) => c.designator === p.designator);
  const compLine = comp ? `<div>器件：<b>${esc(comp.label)}</b> <span class="pill role">${esc(comp.role)}</span></div>` : "";
  const ohmLine = comp && comp.ohm != null ? `<div>解码阻值：<b>${comp.ohm} Ω</b></div>` : "";
  return `<div class="mono"><b>${esc(p.designator)}.${esc(p.pad_num)}</b> · 网络 <b>${esc(p.net || "未连接")}</b></div>` +
    compLine + ohmLine +
    `<div>坐标：(${p.x_mm}, ${p.y_mm}) mm · 层 ${p.layer_id}${p.hole > 0 ? ` · 孔径 ${p.hole} mm` : ""}</div>`;
}

function formatCompTooltip(c) {
  const ohmLine = c.ohm != null ? `<div>解码阻值：<b>${c.ohm} Ω</b></div>` : "";
  return `<div><b>${esc(c.label)}</b> <span class="pill role">${esc(c.role)}</span></div>` +
    (c.footprint ? `<div>封装：${esc(c.footprint)}</div>` : "") +
    ohmLine +
    `<div>坐标：(${c.x_mm}, ${c.y_mm}) mm · 层 ${c.layer_id}</div>` +
    `<div style="color:#94a3b8">网络：${esc(c.nets.slice(0, 8).join(", ") || "无")}</div>`;
}

function showTooltip(ev, htmlContent) {
  const tip = document.getElementById("tooltip");
  tip.innerHTML = htmlContent;
  tip.style.display = "block";
  moveTooltip(ev);
}
function moveTooltip(ev) {
  const wrap = document.getElementById("canvas-wrap").getBoundingClientRect();
  const tip = document.getElementById("tooltip");
  let left = ev.clientX - wrap.left + 14;
  let top = ev.clientY - wrap.top + 14;
  if (left + 270 > wrap.width) left = Math.max(8, left - 290);
  if (top + 130 > wrap.height) top = Math.max(8, top - 130);
  tip.style.left = left + "px";
  tip.style.top = top + "px";
}
function hideTooltip() {
  document.getElementById("tooltip").style.display = "none";
}

function applyViewBox() {
  const svg = document.getElementById("pcb-svg");
  const v = state.viewBox;
  svg.setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`);
  const pct = Math.round((state.baseViewBox.w / v.w) * 100);
  document.getElementById("zoom-label").textContent = `${pct}%`;
}

function focusOnCoords(sx, sy) {
  const targetW = Math.min(state.baseViewBox.w * 0.45, Math.max(22, state.viewBox.w));
  const targetH = targetW * (state.baseViewBox.h / state.baseViewBox.w);
  state.viewBox = { x: sx - targetW / 2, y: sy - targetH / 2, w: targetW, h: targetH };
  applyViewBox();
}

function clearHighlight() {
  document.querySelectorAll(".dimmed").forEach((e) => e.classList.remove("dimmed"));
  document.querySelectorAll(".hl-trace").forEach((e) => e.classList.remove("hl-trace"));
  document.querySelectorAll(".hl-pad").forEach((e) => e.classList.remove("hl-pad"));
  document.querySelectorAll(".hl-comp-box").forEach((e) => e.classList.remove("hl-comp-box"));
  document.querySelectorAll(".hl-comp-text").forEach((e) => e.classList.remove("hl-comp-text"));
  const overlay = document.getElementById("layer-overlay");
  if (overlay) overlay.innerHTML = "";
  const banner = document.getElementById("active-banner");
  banner.classList.remove("show");
  if (state.selectedCardEl) {
    state.selectedCardEl.classList.remove("selected");
    state.selectedCardEl = null;
  }
}

function drawReticle(overlay, sx, sy, color, caption, alignLeft = false) {
  const g = elSvg("g", { "pointer-events": "none" });
  g.appendChild(elSvg("circle", {
    cx: sx, cy: sy, r: 1.9, fill: "none", stroke: color, "stroke-width": 0.35, class: "pulse"
  }));
  g.appendChild(elSvg("circle", {
    cx: sx, cy: sy, r: 1.0, fill: "none", stroke: color, "stroke-width": 0.25
  }));
  g.appendChild(elSvg("line", { x1: sx - 2.6, y1: sy, x2: sx + 2.6, y2: sy, stroke: color, "stroke-width": 0.2 }));
  g.appendChild(elSvg("line", { x1: sx, y1: sy - 2.6, x2: sx, y2: sy + 2.6, stroke: color, "stroke-width": 0.2 }));
  if (caption) {
    const w = Math.max(9.5, caption.length * 1.35 + 2.2);
    const rx = alignLeft ? (sx - w - 2.0) : (sx + 2.0);
    const ry = sy - 3.9;
    g.appendChild(elSvg("rect", {
      x: rx, y: ry, width: w, height: 2.9, rx: 0.6,
      fill: "rgba(11,17,32,0.94)", stroke: color, "stroke-width": 0.22
    }));
    const t = elSvg("text", {
      x: rx + w / 2, y: ry + 1.95, "text-anchor": "middle", fill: "#ffffff", "font-size": 1.55,
      "font-weight": "700", "font-family": "Microsoft YaHei, Consolas, sans-serif"
    });
    t.textContent = caption;
    g.appendChild(t);
  }
  overlay.appendChild(g);
}

function drawSuspectBadge(overlay, sx, sy, rank, label) {
  const g = elSvg("g", { "pointer-events": "none" });
  g.appendChild(elSvg("circle", { cx: sx, cy: sy - 1.8, r: 1.35, fill: "#f59e0b", stroke: "#0b1120", "stroke-width": 0.2 }));
  const t = elSvg("text", {
    x: sx, y: sy - 1.25, "text-anchor": "middle", fill: "#0b1120",
    "font-size": 1.5, "font-weight": "800", "font-family": "Consolas, sans-serif"
  });
  t.textContent = String(rank);
  g.appendChild(t);
  overlay.appendChild(g);
}

function drawHsMarker(overlay, item) {
  const ns = "http://www.w3.org/2000/svg";
  if (item.segment_mm && item.segment_mm.length === 2) {
    const [[x1, y1], [x2, y2]] = item.segment_mm;
    const line = document.createElementNS(ns, "line");
    line.setAttribute("x1", x1);
    line.setAttribute("y1", DATA.meta.y_flip_sum - y1);
    line.setAttribute("x2", x2);
    line.setAttribute("y2", DATA.meta.y_flip_sum - y2);
    line.setAttribute("stroke", "#f59e0b");
    line.setAttribute("stroke-width", "0.55");
    line.setAttribute("stroke-dasharray", "1.2,0.8");
    overlay.appendChild(line);
  }
  if (item.location && item.location.x_mm != null && item.location.y_mm != null) {
    const sx = item.location.x_mm;
    const sy = DATA.meta.y_flip_sum - item.location.y_mm;
    drawReticle(overlay, sx, sy, "#f59e0b", item.rule_id, false);
  }
}

function highlightBoard({ title, subtitle, nets = [], designators = [], probe = null, showGnd = false, suspects = [], hsMarkers = [] }) {
  clearHighlight();
  const netSet = new Set(nets.filter(Boolean));
  const desSet = new Set(designators.filter(Boolean));
  suspects.forEach((s) => desSet.add(s.designator));

  const hasFilter = netSet.size > 0 || desSet.size > 0;
  if (hasFilter) {
    document.querySelectorAll(".pcb-trace").forEach((el) => {
      const n = el.getAttribute("data-net");
      if (netSet.has(n)) el.classList.add("hl-trace");
      else el.classList.add("dimmed");
    });
    document.querySelectorAll(".pcb-pad-group").forEach((el) => {
      const n = el.getAttribute("data-net");
      const d = el.getAttribute("data-des");
      const padShape = el.querySelector(".pcb-pad");
      if (netSet.has(n) || desSet.has(d)) {
        if (padShape) padShape.classList.add("hl-pad");
      } else {
        el.classList.add("dimmed");
      }
    });
    document.querySelectorAll(".pcb-comp").forEach((el) => {
      const d = el.getAttribute("data-des");
      const box = el.querySelector(".pcb-comp-box");
      const txt = el.querySelector(".pcb-comp-text");
      if (desSet.has(d)) {
        if (box) box.classList.add("hl-comp-box");
        if (txt) txt.classList.add("hl-comp-text");
      } else {
        el.classList.add("dimmed");
      }
    });
  }

  const overlay = document.getElementById("layer-overlay");
  const hasBothProbes = showGnd && DATA.gnd_probe && probe && probe.sx != null && probe.sy != null;
  const closeProbes = hasBothProbes && Math.hypot(probe.sx - DATA.gnd_probe.sx, probe.sy - DATA.gnd_probe.sy) < 16;
  const redOnLeft = closeProbes ? (probe.sx <= DATA.gnd_probe.sx) : false;
  const gndOnLeft = closeProbes ? !redOnLeft : false;
  if (showGnd && DATA.gnd_probe) {
    drawReticle(overlay, DATA.gnd_probe.sx, DATA.gnd_probe.sy, "#38bdf8", `黑表笔 ${DATA.gnd_probe.designator}.${DATA.gnd_probe.pad_num}`, gndOnLeft);
  }
  if (probe && probe.sx != null && probe.sy != null) {
    drawReticle(overlay, probe.sx, probe.sy, "#f43f5e", `红表笔 ${probe.label || ""}`.trim(), redOnLeft);
  }
  suspects.slice(0, 6).forEach((s, idx) => {
    const c = DATA.components.find((x) => x.designator === s.designator);
    if (c) drawSuspectBadge(overlay, c.sx, c.sy, idx + 1, c.designator);
  });
  hsMarkers.forEach((m) => drawHsMarker(overlay, m));

  const banner = document.getElementById("active-banner");
  banner.innerHTML = `<div style="font-weight:700;color:#7dd3fc">${esc(title)}</div>` +
    (subtitle ? `<div style="color:#cbd5e1;margin-top:2px">${esc(subtitle)}</div>` : "");
  banner.classList.add("show");
}

function findPadByTargetText(net) {
  const rail = DATA.audit.power_tree.power_rails.find((r) => r.net === net);
  if (rail && rail.recommended_probe_pad) {
    const rp = rail.recommended_probe_pad;
    return {
      sx: rp.x_mm,
      sy: DATA.meta.y_flip_sum - rp.y_mm,
      label: `${rp.designator}.${rp.pad_num}`,
    };
  }
  const pad = DATA.pads.find((p) => p.net === net && p.designator !== "BOARD");
  return pad ? { sx: pad.sx, sy: pad.sy, label: `${pad.designator}.${pad.pad_num}` } : null;
}

/* ---------------- Tab 1: 上电工单（含实测录数、自动判 PASS/FAIL 与导出报告） ---------------- */
function updateLogSummaryBar() {
  const bar = document.getElementById("log-summary-box");
  if (!bar) return;
  const steps = getAllPlanSteps();
  let passCnt = 0, failCnt = 0, doneCnt = 0;
  for (const s of steps) {
    const rec = state.logs[s.step_id] || {};
    if (rec.status === "pass") { passCnt++; doneCnt++; }
    else if (rec.status === "fail") { failCnt++; doneCnt++; }
    else if (rec.value) doneCnt++;
  }
  const pct = steps.length ? Math.round((doneCnt / steps.length) * 100) : 0;
  const statsEl = document.getElementById("log-stats-text");
  const fillEl = document.getElementById("log-bar-fill");
  if (statsEl) {
    statsEl.innerHTML = `已测 ${doneCnt}/${steps.length} · <span class="txt-green">PASS ${passCnt}</span> · <span class="txt-red">FAIL ${failCnt}</span>`;
  }
  if (fillEl) {
    fillEl.style.width = `${pct}%`;
    fillEl.style.background = failCnt > 0 ? "linear-gradient(90deg, #dc2626, #f59e0b)" : "linear-gradient(90deg, #16a34a, #22c55e)";
  }
}

function buildMeasRowHtml(stepId, placeholder, failSymptom) {
  const rec = state.logs[stepId] || {};
  const st = rec.status || "";
  const val = rec.value || "";
  const hint = rec.hint || "";
  return `
    <div class="meas-row" data-step-row="${esc(stepId)}">
      <input class="meas-input" data-meas-for="${esc(stepId)}" value="${esc(val)}" placeholder="${esc(placeholder)}" />
      <button type="button" class="status-chip ${st === "pass" ? "pass" : ""}" data-set-status="pass" data-step-id="${esc(stepId)}">PASS</button>
      <button type="button" class="status-chip ${st === "fail" ? "fail" : ""}" data-set-status="fail" data-step-id="${esc(stepId)}">FAIL</button>
      ${failSymptom ? `<button type="button" class="jump-trace" data-jump-symptom="${esc(failSymptom)}" style="display:${st === "fail" ? "inline" : "none"}">→ 追踪故障</button>` : ""}
      <div class="card-sub meas-hint" data-hint-for="${esc(stepId)}" style="width:100%;margin-top:2px;font-size:11px;display:${hint ? "block" : "none"}">${esc(hint)}</div>
    </div>`;
}

function renderPlanTab() {
  const pane = document.getElementById("pane-plan");
  const plan = DATA.plan;
  loadBringupLogs();
  let htmlOut = `
    <div class="log-summary" id="log-summary-box">
      <div class="log-summary-top">
        <span>📋 实测录数与验收单</span>
        <span id="log-stats-text" class="mono"></span>
      </div>
      <div class="log-bar"><div class="log-bar-fill" id="log-bar-fill" style="width:0%"></div></div>
      <div class="log-actions">
        <button type="button" class="btn primary" id="btn-export-md">导出验收报告 .md</button>
        <button type="button" class="btn" id="btn-export-json">导出 JSON</button>
        <button type="button" class="btn" id="btn-clear-logs">清空记录</button>
      </div>
    </div>`;

  if (plan.power_links.length) {
    htmlOut += `<div class="section-title">自动识别电源树</div><div style="margin-bottom:8px">`;
    for (const lk of plan.power_links) {
      htmlOut += `<div class="pill pwr mono">${esc(lk.from_net)} → ${esc(lk.component)} → ${esc(lk.to_net)}</div>`;
    }
    htmlOut += `</div>`;
  }

  htmlOut += `<div class="section-title">Stage 0 · 断电防冒烟（蜂鸣档测短路）</div>`;
  for (const s of plan.stages.stage0_power_off_short_check) {
    const rec = state.logs[s.step_id] || {};
    const topSus = (s.if_short_suspects || []).slice(0, 3).map((x) => x.designator).join(" → ");
    htmlOut += `
      <div class="card plan-s0 ${rec.status ? "st-" + rec.status : ""}" data-step="${esc(s.step_id)}" data-net="${esc(s.net)}">
        <div class="card-head">
          <input type="checkbox" class="step-chk" data-id="${esc(s.step_id)}" ${rec.status === "pass" ? "checked" : ""} />
          <span><span class="mono txt-red">${esc(s.step_id)}</span> ${esc(s.net)} 对地短路检查</span>
        </div>
        <div class="card-sub">
          红表笔：<span class="mono txt-red">${esc(s.probe_target)}</span><br/>
          黑表笔：<span class="mono txt-blue">${esc(s.gnd_reference)}</span>
          ${topSus ? `<br/>若短路优先查：<span class="mono txt-amber">${esc(topSus)}</span>` : ""}
        </div>
        ${buildMeasRowHtml(s.step_id, "实测阻值 如 1.2kΩ / 0Ω", `${s.net} 短路`)}
      </div>`;
  }

  htmlOut += `<div class="section-title">Stage 1 · 限流上电逐级测电压</div>`;
  for (const s of plan.stages.stage1_power_on_voltage_check) {
    const rec = state.logs[s.step_id] || {};
    htmlOut += `
      <div class="card plan-s1 ${rec.status ? "st-" + rec.status : ""}" data-step="${esc(s.step_id)}" data-net="${esc(s.net)}">
        <div class="card-head">
          <input type="checkbox" class="step-chk" data-id="${esc(s.step_id)}" ${rec.status === "pass" ? "checked" : ""} />
          <span><span class="mono txt-green">${esc(s.step_id)}</span> ${esc(s.net)} 预期 ${esc(s.expected_voltage)}</span>
        </div>
        <div class="card-sub">测点：<span class="mono">${esc(s.probe_target)}</span></div>
        ${buildMeasRowHtml(s.step_id, `实测电压 如 ${s.expected_voltage}`, `${s.net} 没电压`)}
      </div>`;
  }

  if (plan.stages.stage2_clock_and_interface_check.length) {
    htmlOut += `<div class="section-title">Stage 2 · 时钟与通信接口核验</div>`;
    for (const s of plan.stages.stage2_clock_and_interface_check) {
      const rec = state.logs[s.step_id] || {};
      const jumpQ = (s.targets && s.targets[0]) ? String(s.targets[0]).split(":")[0] : "";
      htmlOut += `
        <div class="card plan-s2 ${rec.status ? "st-" + rec.status : ""}" data-step="${esc(s.step_id)}">
          <div class="card-head">
            <input type="checkbox" class="step-chk" data-id="${esc(s.step_id)}" ${rec.status === "pass" ? "checked" : ""} />
            <span><span class="mono txt-blue">${esc(s.step_id)}</span> ${esc(s.topic)}</span>
          </div>
          <div class="card-sub">${esc(s.action)}<br/><span class="mono">${esc(s.targets.join(", "))}</span></div>
          ${buildMeasRowHtml(s.step_id, "实测现象/备注 如 正常起振 / 119.4Ω", jumpQ)}
        </div>`;
    }
  }

  pane.innerHTML = htmlOut;
  updateLogSummaryBar();

  const stepsById = Object.fromEntries(getAllPlanSteps().map((s) => [s.step_id, s]));
  const syncCardVisual = (stepId) => {
    const rec = state.logs[stepId] || {};
    const card = pane.querySelector(`.card[data-step="${CSS.escape(stepId)}"]`);
    if (card) {
      card.classList.toggle("st-pass", rec.status === "pass");
      card.classList.toggle("st-fail", rec.status === "fail");
      const chk = card.querySelector(".step-chk");
      if (chk) chk.checked = rec.status === "pass";
      card.querySelectorAll(".status-chip").forEach((b) => {
        b.classList.toggle("pass", b.getAttribute("data-set-status") === "pass" && rec.status === "pass");
        b.classList.toggle("fail", b.getAttribute("data-set-status") === "fail" && rec.status === "fail");
      });
      const jt = card.querySelector(".jump-trace");
      if (jt) jt.style.display = rec.status === "fail" ? "inline" : "none";
      const hintEl = card.querySelector(".meas-hint");
      if (hintEl) {
        hintEl.textContent = rec.hint || "";
        hintEl.style.display = rec.hint ? "block" : "none";
      }
    }
    updateLogSummaryBar();
  };

  pane.querySelectorAll(".meas-row").forEach((row) => {
    row.addEventListener("click", (ev) => ev.stopPropagation());
  });

  pane.querySelectorAll(".meas-input").forEach((inp) => {
    inp.addEventListener("input", () => {
      const sid = inp.getAttribute("data-meas-for");
      const step = stepsById[sid];
      const evalRes = step ? evaluateMeasurement(step, inp.value) : { status: "", hint: "" };
      state.logs[sid] = { ...(state.logs[sid] || {}), value: inp.value, status: evalRes.status, hint: evalRes.hint, updated_at: new Date().toISOString() };
      saveBringupLogs();
      syncCardVisual(sid);
    });
  });

  pane.querySelectorAll(".status-chip").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const sid = btn.getAttribute("data-step-id");
      const want = btn.getAttribute("data-set-status");
      const cur = (state.logs[sid] || {}).status || "";
      const next = cur === want ? "" : want;
      state.logs[sid] = { ...(state.logs[sid] || {}), status: next, updated_at: new Date().toISOString() };
      saveBringupLogs();
      syncCardVisual(sid);
    });
  });

  pane.querySelectorAll(".jump-trace").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const q = btn.getAttribute("data-jump-symptom");
      if (!q) return;
      switchTab("trace");
      const input = document.getElementById("trace-input");
      if (input) {
        input.value = q;
        const res = clientSideTrace(q);
        if (res) renderTraceResult(res);
      }
    });
  });

  pane.querySelectorAll(".step-chk").forEach((chk) => {
    chk.addEventListener("click", (ev) => ev.stopPropagation());
    chk.addEventListener("change", () => {
      const sid = chk.getAttribute("data-id");
      state.logs[sid] = { ...(state.logs[sid] || {}), status: chk.checked ? "pass" : "", updated_at: new Date().toISOString() };
      saveBringupLogs();
      syncCardVisual(sid);
    });
  });

  document.getElementById("btn-export-md").addEventListener("click", () => {
    downloadTextFile(`${DATA.meta.pcb_name}_bringup_report.md`, buildBringupReportMarkdown(), "text/markdown;charset=utf-8");
  });
  document.getElementById("btn-export-json").addEventListener("click", () => {
    const out = { pcb_name: DATA.meta.pcb_name, exported_at: new Date().toISOString(), audit_summary: DATA.audit.summary, logs: state.logs };
    downloadTextFile(`${DATA.meta.pcb_name}_bringup_log.json`, JSON.stringify(out, null, 2), "application/json;charset=utf-8");
  });
  document.getElementById("btn-clear-logs").addEventListener("click", () => {
    if (!Object.keys(state.logs).length) return;
    state.logs = {};
    saveBringupLogs();
    renderPlanTab();
  });

  pane.querySelectorAll(".plan-s0").forEach((card) => {
    card.addEventListener("click", () => {
      const sid = card.getAttribute("data-step");
      const step = plan.stages.stage0_power_off_short_check.find((x) => x.step_id === sid);
      if (!step) return;
      const probe = findPadByTargetText(step.net);
      highlightBoard({
        title: `${step.step_id} 断电测短路：${step.net}`,
        subtitle: `红表笔点 ${step.probe_target}，黑表笔接 GND；编号标记为若短路时的排查顺序`,
        nets: [step.net],
        probe,
        showGnd: true,
        suspects: step.if_short_suspects || [],
      });
      card.classList.add("selected");
      state.selectedCardEl = card;
    });
  });

  pane.querySelectorAll(".plan-s1").forEach((card) => {
    card.addEventListener("click", () => {
      const sid = card.getAttribute("data-step");
      const step = plan.stages.stage1_power_on_voltage_check.find((x) => x.step_id === sid);
      if (!step) return;
      const probe = findPadByTargetText(step.net);
      const linkDes = plan.power_links
        .filter((lk) => lk.from_net === step.net || lk.to_net === step.net)
        .map((lk) => lk.designator);
      highlightBoard({
        title: `${step.step_id} 限流上电测压：${step.net}`,
        subtitle: `预期 ${step.expected_voltage} · 点测 ${step.probe_target}`,
        nets: [step.net],
        designators: linkDes,
        probe,
        showGnd: true,
      });
      card.classList.add("selected");
      state.selectedCardEl = card;
    });
  });

  pane.querySelectorAll(".plan-s2").forEach((card) => {
    card.addEventListener("click", () => {
      const sid = card.getAttribute("data-step");
      const step = plan.stages.stage2_clock_and_interface_check.find((x) => x.step_id === sid);
      if (!step) return;
      const nets = [];
      const desList = [];
      for (const t of step.targets) {
        if (t.includes(":")) {
          t.split(":")[1].split("/").forEach((x) => nets.push(x));
        } else if (DATA.components.some((c) => t.startsWith(c.designator + "(") || c.designator === t)) {
          desList.push(t.split("(")[0]);
        } else {
          nets.push(t);
        }
      }
      highlightBoard({
        title: `${step.step_id} ${step.topic}`,
        subtitle: step.action,
        nets,
        designators: desList,
        probe: nets.length ? findPadByTargetText(nets[0]) : null,
      });
      card.classList.add("selected");
      state.selectedCardEl = card;
    });
  });
}

/* ---------------- Tab 2: 故障反查（离线即时引擎 + 后端预计算融合） ---------------- */
function clientSideTrace(query) {
  const q = query.trim();
  if (!q) return null;
  if (DATA.precomputed_traces[q]) return DATA.precomputed_traces[q];

  const qLow = q.toLowerCase();
  const qUp = q.toUpperCase();
  const allNets = Array.from(new Set(DATA.pads.map((p) => p.net).filter(Boolean)));
  const exactComp = DATA.components.find((c) => c.designator.toUpperCase() === qUp);
  const exactNet = allNets.find((n) => n.toUpperCase() === qUp);

  let mode = "fuzzy_lookup";
  if (/短路|short|蜂鸣|发烫|冒烟|过流/.test(qLow)) mode = "power_short";
  else if (/没电|无电压|无输出|0v|不上电|掉压|灯不亮/.test(qLow)) mode = "power_missing";
  else if (/usb|type-c|typec|c口|cc1|cc2|识别|枚举/.test(qLow)) mode = "usb_fault";
  else if (/i2c|iic|sda|scl|oled|传感器|无响应/.test(qLow)) mode = "i2c_fault";
  else if (/uart|串口|乱码|烧录|启动|boot|nrst|晶振|swd/.test(qLow)) mode = "uart_boot_fault";
  else if (/can|485|差分/.test(qLow)) mode = "can_rs485_fault";
  else if (/spi|mosi|miso|sclk/.test(qLow)) mode = "spi_fault";
  else if (exactComp) mode = "component_lookup";
  else if (exactNet) mode = "net_lookup";

  const targetNets = [];
  const extraDes = [];
  const steps = [];
  const rails = DATA.audit.power_tree.power_rails;
  const links = DATA.audit.power_tree.power_links;
  const ifaces = DATA.audit.interfaces_detected;

  const matchRails = () => {
    let hit = rails.filter((r) => qUp.includes(r.net.toUpperCase().replace(/^\+/, "")));
    if (!hit.length) {
      if (/3V3|3\.3V/.test(qUp)) hit = rails.filter((r) => r.nominal_v === 3.3);
      else if (/5V|VBUS/.test(qUp)) hit = rails.filter((r) => r.nominal_v === 5.0);
      else if (/12V/.test(qUp)) hit = rails.filter((r) => r.nominal_v === 12.0);
    }
    return hit.length ? hit : rails;
  };

  if (mode === "component_lookup" && exactComp) {
    extraDes.push(exactComp.designator);
    exactComp.nets.filter((n) => !/GND|VSS/i.test(n)).forEach((n) => targetNets.push(n));
    steps.push(`定位器件 ${exactComp.label} @ (${exactComp.x_mm}, ${exactComp.y_mm}) mm，复核引脚焊接、方向及关联网络通断。`);
  } else if (mode === "power_short") {
    matchRails().forEach((r) => targetNets.push(r.net));
    steps.push(`【断电】万用表蜂鸣档测 ${targetNets.join(", ")} 对地阻值，按编号顺序优先排查跨地 MLCC 电容与保护器件。`);
  } else if (mode === "power_missing") {
    matchRails().forEach((r) => {
      targetNets.push(r.net);
      links.filter((lk) => lk.to_net === r.net).forEach((lk) => {
        targetNets.unshift(lk.from_net);
        extraDes.push(lk.designator);
      });
    });
    steps.push(`沿供电链路从上游至下游逐级点测电压（${Array.from(new Set(targetNets)).join(" → ")}），先确认无对地短路。`);
  } else if (mode === "usb_fault") {
    ifaces.usb_cc.forEach((n) => targetNets.push(n));
    ifaces.diff_pairs.filter((x) => x.startsWith("USB:")).forEach((x) => x.split(":")[1].split("/").forEach((n) => targetNets.push(n)));
    rails.filter((r) => /VBUS|5V/i.test(r.net)).forEach((r) => targetNets.push(r.net));
    steps.push("优先核查 VBUS 5V、CC1/CC2 独立 5.1kΩ 下拉及 USB D+/D- 差分引脚焊接。");
  } else if (mode === "i2c_fault") {
    ifaces.i2c.forEach((n) => targetNets.push(n));
    steps.push("测 SDA/SCL 空闲电平应接近上拉电源，核查 4.7kΩ 上拉电阻与从机地址 ACK。");
  } else if (mode === "uart_boot_fault") {
    ifaces.uart.forEach((n) => targetNets.push(n));
    DATA.components.filter((c) => c.role === "crystal").forEach((c) => extraDes.push(c.designator));
    steps.push("确认供电稳定、NRST 为高电平、晶振起振及串口 TX↔RX 交叉共地。");
  } else if (mode === "can_rs485_fault") {
    ifaces.diff_pairs.filter((x) => /^(CAN|RS485):/.test(x)).forEach((x) => x.split(":")[1].split("/").forEach((n) => targetNets.push(n)));
    steps.push("断电直测差分两线间终端阻值（单端约 120Ω / 双端约 60Ω），核查 H/L 或 A/B 极性。");
  } else if (mode === "spi_fault") {
    ifaces.spi.forEach((n) => targetNets.push(n));
    steps.push("核查 SPI 线序（不交叉）、CS 片选拉低及 SCLK 时钟波形。");
  } else if (exactNet) {
    targetNets.push(exactNet);
    steps.push(`网络 ${exactNet} 已高亮，请沿关联焊盘复核通断与对地阻抗。`);
  } else {
    allNets.filter((n) => n.toUpperCase().includes(qUp)).slice(0, 8).forEach((n) => targetNets.push(n));
    DATA.components.filter((c) => c.designator.toUpperCase().includes(qUp) || (c.part_number || "").toUpperCase().includes(qUp))
      .slice(0, 6).forEach((c) => extraDes.push(c.designator));
    steps.push(targetNets.length || extraDes.length ? `已按关键词 "${q}" 匹配到板卡节点。` : `未找到匹配 "${q}" 的网络或器件，可尝试输入具体位号（如 U1）或电源轨名。`);
  }

  const uniqNets = Array.from(new Set(targetNets));
  const netSet = new Set(uniqNets);
  const roleOrderShort = { capacitor: 1, protection: 2, regulator: 3, connector: 4, ic: 5, inductor: 6, led: 7, resistor: 8 };
  const roleOrderSig = { resistor: 1, protection: 2, connector: 3, crystal: 4, regulator: 5, ic: 6, capacitor: 7 };
  const prio = mode === "power_short" ? roleOrderShort : roleOrderSig;

  const suspects = DATA.components
    .filter((c) => c.nets.some((n) => netSet.has(n)))
    .map((c) => {
      const bridgesGnd = c.nets.some((n) => /GND|VSS/i.test(n));
      const p = (prio[c.role] || 9) - (mode === "power_short" && bridgesGnd ? 0.5 : 0);
      return {
        priority: p,
        designator: c.designator,
        label: c.label,
        role: c.role,
        xy_mm: [c.x_mm, c.y_mm],
        reason: mode === "power_short" && bridgesGnd ? "跨接目标电源与 GND（高风险短路嫌疑）" : `关联 ${c.role} 器件`,
      };
    })
    .sort((a, b) => a.priority - b.priority || a.designator.localeCompare(b.designator))
    .slice(0, 10);

  const probes = uniqNets.slice(0, 6).map((n) => {
    const pad = findPadByTargetText(n);
    return pad ? { net: n, found: true, label: `${pad.label} @ (${pad.sx.toFixed(2)}, ${(DATA.meta.y_flip_sum - pad.sy).toFixed(2)}) mm`, sx: pad.sx, sy: pad.sy } : { net: n, found: false, label: "无焊盘" };
  });

  return {
    query: q,
    matched_modes: [mode],
    primary_mode: mode,
    target_nets: uniqNets,
    probe_pads: probes,
    power_chain: [],
    related_audit_findings: DATA.audit.findings.filter((f) => String(f.net || "").split("/").some((p) => netSet.has(p))),
    ranked_suspects: suspects,
    troubleshooting_steps: steps,
    highlight_nets: uniqNets,
    highlight_designators: Array.from(new Set([...extraDes, ...suspects.map((s) => s.designator)])),
  };
}

function renderTraceTab() {
  const pane = document.getElementById("pane-trace");
  pane.innerHTML = `
    <div class="search-row">
      <input id="trace-input" class="search-input" placeholder="输入症状或网络/位号，如 3V3 短路 / I2C 无响应 / U4" />
      <button id="trace-btn" class="btn primary">追踪</button>
    </div>
    <div class="chip-wrap" id="trace-chips">
      ${DATA.quick_symptoms.map((s) => `<span class="chip">${esc(s)}</span>`).join("")}
    </div>
    <div id="trace-result"></div>
  `;

  const input = document.getElementById("trace-input");
  const run = (q) => {
    input.value = q;
    const res = clientSideTrace(q);
    if (!res) return;
    renderTraceResult(res);
  };

  document.getElementById("trace-btn").addEventListener("click", () => run(input.value));
  input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") run(input.value); });
  pane.querySelectorAll(".chip").forEach((ch) => ch.addEventListener("click", () => run(ch.textContent)));

  if (DATA.initial_symptom) {
    switchTab("trace");
    run(DATA.initial_symptom);
  }
}

function renderTraceResult(res) {
  const box = document.getElementById("trace-result");
  const firstProbe = (res.probe_pads || []).find((p) => p.found);
  const probeObj = firstProbe
    ? {
        sx: firstProbe.sx != null ? firstProbe.sx : firstProbe.x_mm,
        sy: firstProbe.sy != null ? firstProbe.sy : (DATA.meta.y_flip_sum - firstProbe.y_mm),
        label: firstProbe.designator ? `${firstProbe.designator}.${firstProbe.pad_num}` : firstProbe.label.split(" ")[0],
      }
    : null;

  highlightBoard({
    title: `故障追踪：${res.query}`,
    subtitle: `锁定网络：${res.target_nets.join(", ") || "无直接匹配"} · 嫌疑器件 ${res.ranked_suspects.length} 个`,
    nets: res.highlight_nets || res.target_nets,
    designators: res.highlight_designators || [],
    probe: probeObj,
    showGnd: res.primary_mode === "power_short" || res.primary_mode === "power_missing",
    suspects: res.ranked_suspects || [],
  });

  let htmlOut = "";
  if (res.related_audit_findings && res.related_audit_findings.length) {
    htmlOut += `<div class="section-title">命中防呆体检告警</div>`;
    for (const f of res.related_audit_findings) {
      htmlOut += `<div class="card"><span class="pill ${f.severity === "P0" ? "p0" : "p1"}">${esc(f.severity)}/${esc(f.rule_id)}</span> ${esc(f.message)}</div>`;
    }
  }

  if (res.probe_pads && res.probe_pads.length) {
    htmlOut += `<div class="section-title">推荐万用表 / 示波器点测焊盘</div>`;
    for (const p of res.probe_pads.slice(0, 5)) {
      htmlOut += `<div class="pill mono">${esc(p.net)}: ${esc(p.label)}</div>`;
    }
  }

  if (res.ranked_suspects && res.ranked_suspects.length) {
    htmlOut += `<div class="section-title">嫌疑器件排查顺序（点击定位放大）</div>`;
    res.ranked_suspects.forEach((s, idx) => {
      htmlOut += `
        <div class="suspect-item" data-des="${esc(s.designator)}">
          <span class="rank-dot">${idx + 1}</span>
          <div>
            <div style="font-size:12.5px;font-weight:700" class="mono">${esc(s.label)} <span class="pill role">${esc(s.role)}</span></div>
            <div style="font-size:11.5px;color:#94a3b8;margin-top:2px">${esc(s.reason)} · (${s.xy_mm[0]}, ${s.xy_mm[1]}) mm</div>
          </div>
        </div>`;
    });
  }

  if (res.troubleshooting_steps && res.troubleshooting_steps.length) {
    htmlOut += `<div class="section-title">分步排障建议</div><ol class="step-list">` +
      res.troubleshooting_steps.map((s) => `<li>${esc(s)}</li>`).join("") + `</ol>`;
  }

  box.innerHTML = htmlOut;
  box.querySelectorAll(".suspect-item").forEach((el) => {
    el.addEventListener("click", () => {
      const des = el.getAttribute("data-des");
      const comp = DATA.components.find((c) => c.designator === des);
      if (comp) focusOnCoords(comp.sx, comp.sy);
    });
  });
}

/* ---------------- Tab 3: 防呆体检 ---------------- */
function renderAuditTab() {
  const pane = document.getElementById("pane-audit");
  const audit = DATA.audit;
  const dft = audit.dft_coverage;
  let htmlOut = `
    <div class="section-title">DFT 可测性覆盖率</div>
    <div class="card">
      <div class="card-head">专用测试点覆盖：${dft.power_rails_with_tp} / ${dft.power_rail_count} 条电源轨</div>
      <div class="card-sub">
        ${dft.rails_missing_dedicated_tp.length
          ? `未配独立 TP 焊盘的电源轨：<span class="mono">${esc(dft.rails_missing_dedicated_tp.join(", "))}</span>（工单已自动改用排针/大焊盘电容替代）`
          : "所有关键电源轨均已配置专用测试点！"}
      </div>
    </div>
  `;

  htmlOut += `<div class="section-title">识别到的接口与时钟</div><div style="margin-bottom:8px">`;
  const ifaceMap = [
    ["差分对", audit.interfaces_detected.diff_pairs],
    ["I2C", audit.interfaces_detected.i2c],
    ["SPI", audit.interfaces_detected.spi],
    ["UART", audit.interfaces_detected.uart],
    ["Type-C CC", audit.interfaces_detected.usb_cc],
    ["晶振", audit.interfaces_detected.crystals],
  ];
  let anyIface = false;
  for (const [label, arr] of ifaceMap) {
    if (arr && arr.length) {
      anyIface = true;
      htmlOut += `<div class="card-sub"><b>${label}</b>：${arr.map((x) => `<span class="pill mono">${esc(x)}</span>`).join("")}</div>`;
    }
  }
  if (!anyIface) htmlOut += `<div class="card-sub">当前未检测到命名标准化的通信总线网络。</div>`;
  htmlOut += `</div>`;

  htmlOut += `<div class="section-title">电路防呆与高速 SI/EMI 检查明细（${audit.findings.length} 项）</div>`;
  const hs = audit.highspeed || {};
  if (hs && hs.impedance_mode) {
    const planeTxt = hs.plane_check_available ? "参考面跨分割已启用" : "无邻近地平面铜皮（未检跨分割）";
    const impTxt = hs.dielectric_configured ? "已含介质叠层" : "仅几何连续性（未编造阻抗值）";
    htmlOut += `<div class="card-sub" style="margin-bottom:8px;display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap">
      <span>高速网 <b>${hs.highspeed_net_count || 0}</b> · ${planeTxt} · ${impTxt}</span>
      ${audit.findings.some((x) => String(x.rule_id || "").startsWith("HS-")) ? `<button id="btn-show-all-hs" class="btn" style="padding:3px 8px;font-size:11px">标出全部高速风险</button>` : ""}
    </div>`;
  }
  if (!audit.findings.length) {
    htmlOut += `<div class="card" style="border-color:#166534;background:#052e16"><div class="card-head" style="color:#86efac">✅ 全部电路防呆与高速规则通过（0 P0 / 0 P1）</div></div>`;
  } else {
    audit.findings.forEach((f, idx) => {
      htmlOut += `
        <div class="card audit-item" data-idx="${idx}">
          <div class="card-head">
            <span class="pill ${f.severity === "P0" ? "p0" : "p1"}">${esc(f.severity)} · ${esc(f.rule_id)}</span>
            <span class="mono">${esc(f.net)}</span>
          </div>
          <div class="card-sub">${esc(f.message)}</div>
        </div>`;
    });
  }
  pane.innerHTML = htmlOut;

  const btnAllHs = document.getElementById("btn-show-all-hs");
  if (btnAllHs) {
    btnAllHs.addEventListener("click", () => {
      const hsList = audit.findings.filter((x) => String(x.rule_id || "").startsWith("HS-") && (x.location || x.segment_mm));
      const hsNets = [...new Set(hsList.flatMap((x) => String(x.net || "").split("/").filter(Boolean)))];
      highlightBoard({
        title: `全部高速 SI/EMI 风险点（${hsList.length} 处）`,
        subtitle: "黄色虚线与标靶指示跨分割 / 缺回流地孔 / 远端退耦 / 串扰 / 残桩 / 锐角位置",
        nets: hsNets,
        hsMarkers: hsList,
      });
    });
  }

  pane.querySelectorAll(".audit-item").forEach((card) => {
    card.addEventListener("click", () => {
      const f = audit.findings[Number(card.getAttribute("data-idx"))];
      const nets = String(f.net || "").split("/").filter(Boolean);
      const des = DATA.components.filter((c) => String(f.target || "").includes(c.designator)).map((c) => c.designator);
      const isHs = String(f.rule_id || "").startsWith("HS-") && (f.location || f.segment_mm);
      highlightBoard({
        title: `[${f.severity}/${f.rule_id}] ${f.net}`,
        subtitle: f.message,
        nets,
        designators: des,
        probe: isHs ? null : (nets.length ? findPadByTargetText(nets[0]) : null),
        hsMarkers: isHs ? [f] : [],
      });
      card.classList.add("selected");
      state.selectedCardEl = card;
    });
  });
}

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.getAttribute("data-tab") === name));
  document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("active", p.id === "pane-" + name));
}

function initInteractions() {
  document.querySelectorAll(".tab").forEach((t) => {
    t.addEventListener("click", () => switchTab(t.getAttribute("data-tab")));
  });

  const toggleLayer = (btnId, layerId, key) => {
    document.getElementById(btnId).addEventListener("click", (ev) => {
      state[key] = !state[key];
      ev.currentTarget.classList.toggle("active", state[key]);
      const g = document.getElementById(layerId);
      if (g) g.style.display = state[key] ? "" : "none";
    });
  };
  toggleLayer("toggle-top", "layer-top", "showTop");
  toggleLayer("toggle-bot", "layer-bot", "showBot");
  toggleLayer("toggle-silk", "layer-silk", "showSilk");

  document.getElementById("btn-fit").addEventListener("click", () => {
    state.viewBox = { ...state.baseViewBox };
    applyViewBox();
  });
  document.getElementById("btn-clear").addEventListener("click", clearHighlight);
  const themeBtn = document.getElementById("btn-theme");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const isDark = document.body.classList.toggle("dark");
      themeBtn.textContent = isDark ? "浅色模式" : "深色模式";
    });
  }

  const svg = document.getElementById("pcb-svg");
  function screenToSvg(clientX, clientY) {
    const ctm = svg.getScreenCTM();
    if (!ctm) return { x: state.viewBox.x, y: state.viewBox.y };
    const pt = svg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const mapped = pt.matrixTransform(ctm.inverse());
    return { x: mapped.x, y: mapped.y };
  }
  svg.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const before = screenToSvg(ev.clientX, ev.clientY);
    const factor = ev.deltaY < 0 ? 0.85 : 1.18;
    const nw = Math.max(8, Math.min(state.baseViewBox.w * 4, state.viewBox.w * factor));
    const nh = nw * (state.viewBox.h / state.viewBox.w);
    const rx = (before.x - state.viewBox.x) / state.viewBox.w;
    const ry = (before.y - state.viewBox.y) / state.viewBox.h;
    state.viewBox.x = before.x - nw * rx;
    state.viewBox.y = before.y - nh * ry;
    state.viewBox.w = nw;
    state.viewBox.h = nh;
    applyViewBox();
  }, { passive: false });

  svg.addEventListener("mousedown", (ev) => {
    if (ev.button !== 0) return;
    state.panning = true;
    const p0 = screenToSvg(ev.clientX, ev.clientY);
    state.panStart = { sx: p0.x, sy: p0.y, cx: ev.clientX, cy: ev.clientY, vx: state.viewBox.x, vy: state.viewBox.y };
    svg.classList.add("panning");
  });
  window.addEventListener("mousemove", (ev) => {
    const rect = svg.getBoundingClientRect();
    const cur = screenToSvg(ev.clientX, ev.clientY);
    const wyPcb = DATA.meta.y_flip_sum - cur.y;
    if (ev.clientX >= rect.left && ev.clientX <= rect.right && ev.clientY >= rect.top && ev.clientY <= rect.bottom) {
      document.getElementById("cursor-coord").textContent =
        `嘉立创坐标: (${cur.x.toFixed(2)}, ${wyPcb.toFixed(2)}) mm · 滚轮缩放 · 拖拽平移 · 点击焊盘/器件高亮网络`;
    }
    if (!state.panning || !state.panStart) return;
    const scale = Math.min(rect.width / state.viewBox.w, rect.height / state.viewBox.h) || 1;
    const dx = (ev.clientX - state.panStart.cx) / scale;
    const dy = (ev.clientY - state.panStart.cy) / scale;
    state.viewBox.x = state.panStart.vx - dx;
    state.viewBox.y = state.panStart.vy - dy;
    applyViewBox();
  });
  window.addEventListener("mouseup", () => {
    state.panning = false;
    svg.classList.remove("panning");
  });
  window.addEventListener("keydown", (ev) => {
    if (ev.target && /INPUT|TEXTAREA/.test(ev.target.tagName)) return;
    if (ev.key === "Escape") clearHighlight();
    if (ev.key === "f" || ev.key === "F") {
      state.viewBox = { ...state.baseViewBox };
      applyViewBox();
    }
  });
}

initHeader();
initSvgBoard();
renderPlanTab();
renderTraceTab();
renderAuditTab();
initInteractions();
</script>
</body>
</html>
"""
