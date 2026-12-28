"""高速 SI / EMI / PI 与 AI 画板盲区几何审计引擎（HS-01 ~ HS-09，零外部依赖）。

全部基于嘉立创 .eprj3 / .epro2 原生铜皮、走线（含圆弧）、过孔、焊盘与物理叠层几何计算：
- HS-01：高速差分对扩域（PCIe/DDI/DP/HDMI/SATA/LAN/MIPI/LVDS/DDR）等长、过孔对称与对内间距突变
- HS-02：高速/差分/时钟换层过孔回流地孔（Stitching GND Via）距离检测
- HS-03：去耦电容到 IC 电源引脚真实物理距离检测（专治 AI 拓扑连通但物理远摆）
- HS-04：高速线 3W 并行串扰耦合风险检测
- HS-05：高速线锐角/90° 拐角与非焊盘颈缩区线宽突变检测
- HS-06：高速线悬挂残桩（Dangling Stub）检测
- HS-07：高速线跨越参考地平面分割缝 / 铜皮禁布挖空区检测（依赖 POUR/POURED/FILL/REGION）
- HS-08：走线距板边安全边距（DFM）与主电源干路过细载流预警
- HS-09：晶振投影区/紧贴 1.0 mm 内穿过异网走线检测（抑制时钟耦合与起振抖动）

诚实边界：仅在工程实际配置了介电常数与介质厚度（dielectric_configured=True）时才提示已具备阻抗估算输入，
绝不凭空编造 50Ω/90Ω/100Ω 绝对阻抗数值。
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from .models import BoardProject, CopperRegion, Pad, TraceSegment, Via

_GND_RE = re.compile(r"(^|[_+\-])(GND|PGND|AGND|DGND|VSS|GNDA|GNDD|COM)\d*($|[_+\-])", re.IGNORECASE)
_CLK_RE = re.compile(
    r"(^|[_-])(CLK|SCLK|SCK|MCLK|BCLK|LRCLK|PCLK|XTAL|OSC|HSE|LSE|REFCLK|DQS|CK)([_-]|\d|$)",
    re.IGNORECASE,
)
_HS_HINT_RE = re.compile(
    r"(^|[_-])(DDI|HDMI|PCIE|EXP_|SATA|LAN\d*|ETH\d*|RGMII|SGMII|MIPI|LVDS|CSI|DSI|USB\d*_(?:TX|RX|DP|DM|D[+-])|DDR|DQ\d+|DQS|CLK|SCLK|SCK|XTAL|OSC|QSPI|SDIO|SPI\d*_(?:MOSI|MISO|IO\d))",
    re.IGNORECASE,
)
_MAIN_PWR_RE = re.compile(r"^[+-]?(VBUS|5V|V5|12V|24V|VBAT|VSYS|VIN)(?:[_-](?:IN|MAIN|RAW|FUSED|EXT))?$", re.IGNORECASE)

_DIFF_PATTERNS: List[Tuple[str, re.Pattern[str], Any]] = [
    ("PCIE", re.compile(r"^(.*?(?:PCIE|EXP_).*?)(?:_|\b)(DP|P)$", re.IGNORECASE), lambda m: [f"{m.group(1)}_{'DN' if m.group(2).upper() == 'DP' else 'N'}"]),
    ("VIDEO", re.compile(r"^(.*?(?:DDI|HDMI|DP\d|TMDS).*?)(?:_)(DP|P)$", re.IGNORECASE), lambda m: [f"{m.group(1)}_{'DN' if m.group(2).upper() == 'DP' else 'N'}"]),
    ("SATA", re.compile(r"^(.*?SATA.*?)(?:_)(DP|P)$", re.IGNORECASE), lambda m: [f"{m.group(1)}_{'DN' if m.group(2).upper() == 'DP' else 'N'}"]),
    ("LAN", re.compile(r"^(.*?(?:LAN|ETH|RGMII|SGMII).*?)(?:([_-])(DP|P)|\+)$", re.IGNORECASE), lambda m: [f"{m.group(1)}{m.group(2)}{'DN' if m.group(3).upper() == 'DP' else 'N'}" if m.group(3) else f"{m.group(1)}-"]),
    ("MIPI", re.compile(r"^(.*?(?:MIPI|CSI|DSI|LVDS).*?)(?:([_-])(DP|P)|\+)$", re.IGNORECASE), lambda m: [f"{m.group(1)}{m.group(2)}{'DN' if m.group(3).upper() == 'DP' else 'N'}" if m.group(3) else f"{m.group(1)}-"]),
    ("DDR", re.compile(r"^(.*?(?:DQS|DDR.*CK|CK).*?)(?:([_-])(P)|\+)$", re.IGNORECASE), lambda m: [f"{m.group(1)}{m.group(2)}N" if m.group(3) else f"{m.group(1)}-"]),
    ("HS", re.compile(r"^(.+?)(?:([_-])(DP)|\+)$", re.IGNORECASE), lambda m: [f"{m.group(1)}{m.group(2)}DN" if m.group(3) else f"{m.group(1)}-"]),
]


def _is_gnd(net: str) -> bool:
    return bool(net and _GND_RE.search(net))


_NON_DIFF_HS_PREFIX_RE = re.compile(
    r"^(?:M|MOT|MOTOR|SPK|SPKR|SPEAKER|BATT?|BAT|B|LED|BUZZ|BUZ|HEAT|FAN|RELAY|COIL|SOL|CELL|PV|VIN|VOUT|VCC|VDD|PWR|SHUNT|ISEN|OUT|IN|CH|J|P|CN)\d*$",
    re.IGNORECASE,
)


def find_extended_diff_pairs(all_nets: Set[str], exclude_pairs: Optional[Set[Tuple[str, str]]] = None) -> List[Dict[str, str]]:
    """识别主板/高速板上除 USB/CAN/RS485 外的高速差分对（PCIe/DDI/HDMI/SATA/LAN/MIPI/LVDS/DDR/通用 DP-DN/+/-）。"""
    upper_map = {n.upper(): n for n in all_nets if n}
    seen: Set[Tuple[str, str]] = set(exclude_pairs or ())
    pairs: List[Dict[str, str]] = []
    for net in sorted(all_nets):
        if not net or _is_gnd(net) or net.startswith(("+V", "-V", "VCC", "VDD")):
            continue
        for proto, pat, make_cands in _DIFF_PATTERNS:
            m = pat.match(net)
            if not m:
                continue
            # 通用 +/- 或 _DP/_DN 排除 USB/CAN/RS485 及电机/电池/LED/电源/端子等非高速网络
            if proto == "HS" and (
                re.search(r"USB|CAN|485", net, re.IGNORECASE)
                or _NON_DIFF_HS_PREFIX_RE.match(m.group(1))
            ):
                break
            matched = False
            for cand in make_cands(m):
                real_n = upper_map.get(cand.upper())
                if real_n and real_n != net:
                    key = tuple(sorted((net, real_n)))
                    if key not in seen:
                        seen.add(key)
                        pairs.append({"protocol": proto, "net_p": net, "net_n": real_n})
                    matched = True
                    break
            if matched:
                break
    return pairs


def _seg_point_dist(px: float, py: float, s: TraceSegment) -> float:
    x1, y1 = s.start_mm
    x2, y2 = s.end_mm
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _seg_overlap_and_gap(a: TraceSegment, b: TraceSegment) -> Optional[Tuple[float, float, Tuple[float, float]]]:
    """判定两段近似平行线段的正交重叠长度、中心距与中点坐标。"""
    ax1, ay1 = a.start_mm
    ax2, ay2 = a.end_mm
    bx1, by1 = b.start_mm
    bx2, by2 = b.end_mm
    adx, ady = ax2 - ax1, ay2 - ay1
    bdx, bdy = bx2 - bx1, by2 - by1
    alen = math.hypot(adx, ady)
    blen = math.hypot(bdx, bdy)
    if alen < 0.2 or blen < 0.2:
        return None
    ux, uy = adx / alen, ady / alen
    if abs((bdx * ux + bdy * uy) / blen) < 0.90:
        return None
    t0 = (bx1 - ax1) * ux + (by1 - ay1) * uy
    t1 = (bx2 - ax1) * ux + (by2 - ay1) * uy
    lo, hi = max(0.0, min(t0, t1)), min(alen, max(t0, t1))
    overlap = hi - lo
    if overlap < 0.35:
        return None
    mid_t = (lo + hi) / 2.0
    mx, my = ax1 + ux * mid_t, ay1 + uy * mid_t
    # b 中点到 a 所在直线的垂直距离
    nx, ny = -uy, ux
    d0 = abs((bx1 - ax1) * nx + (by1 - ay1) * ny)
    d1 = abs((bx2 - ax1) * nx + (by2 - ay1) * ny)
    gap = (d0 + d1) / 2.0
    return (overlap, gap, (round(mx, 3), round(my, 3)))


class _PointGrid:
    def __init__(self, pts: List[Tuple[float, float]], cell_mm: float = 2.0) -> None:
        self.cell = cell_mm
        self.pts = pts
        self.grid: Dict[Tuple[int, int], List[int]] = {}
        inv = 1.0 / cell_mm
        for idx, (x, y) in enumerate(pts):
            self.grid.setdefault((math.floor(x * inv), math.floor(y * inv)), []).append(idx)
        if pts:
            xs = [math.floor(p[0] * inv) for p in pts]
            ys = [math.floor(p[1] * inv) for p in pts]
            self.max_ring = max(max(xs) - min(xs), max(ys) - min(ys))
        else:
            self.max_ring = 0

    def nearest_dist(self, x: float, y: float, max_search_mm: float = 12.0) -> Optional[float]:
        if not self.pts:
            return None
        cx, cy = math.floor(x / self.cell), math.floor(y / self.cell)
        best = float("inf")
        limit_ring = min(self.max_ring, int(math.ceil(max_search_mm / self.cell)) + 1)
        for ring in range(0, limit_ring + 1):
            if ring > 0 and best < float("inf") and (ring - 1) * self.cell >= best:
                break
            if ring == 0:
                cells = [(cx, cy)]
            else:
                x0, x1, y0, y1 = cx - ring, cx + ring, cy - ring, cy + ring
                cells = [(gx, y0) for gx in range(x0, x1 + 1)] + [(gx, y1) for gx in range(x0, x1 + 1)] + \
                        [(x0, gy) for gy in range(y0 + 1, y1)] + [(x1, gy) for gy in range(y0 + 1, y1)]
            for key in cells:
                bucket = self.grid.get(key)
                if not bucket:
                    continue
                for idx in bucket:
                    px, py = self.pts[idx]
                    d = math.hypot(x - px, y - py)
                    if d < best:
                        best = d
        return None if best == float("inf") else best


def _find_adjacent_ref_layers(project: BoardProject, layer_id: int, gnd_regions_by_layer: Dict[int, List[CopperRegion]]) -> List[int]:
    order = project.stackup_order
    if order and layer_id in order:
        idx = order.index(layer_id)
        adj = []
        if idx > 0 and gnd_regions_by_layer.get(order[idx - 1]):
            adj.append(order[idx - 1])
        if idx + 1 < len(order) and gnd_regions_by_layer.get(order[idx + 1]):
            adj.append(order[idx + 1])
        return adj
    # 双层板无 LAYER_PHYS 时，若对侧有地铜皮则互为参考面
    if layer_id == 1 and gnd_regions_by_layer.get(2):
        return [2]
    if layer_id == 2 and gnd_regions_by_layer.get(1):
        return [1]
    return []


def _build_region_grid(regions: List[CopperRegion], cell_mm: float = 10.0) -> Dict[Tuple[int, int], List[CopperRegion]]:
    grid: Dict[Tuple[int, int], List[CopperRegion]] = {}
    inv = 1.0 / cell_mm
    for reg in regions:
        min_x, min_y, max_x, max_y = reg.bbox_mm
        x0, x1 = math.floor(min_x * inv), math.floor(max_x * inv)
        y0, y1 = math.floor(min_y * inv), math.floor(max_y * inv)
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 2500:
            grid.setdefault((-999999, -999999), []).append(reg)
            continue
        for gx in range(x0, x1 + 1):
            for gy in range(y0, y1 + 1):
                grid.setdefault((gx, gy), []).append(reg)
    return grid


def _point_covered_by_grid(x: float, y: float, grid: Dict[Tuple[int, int], List[CopperRegion]], cell_mm: float = 10.0) -> bool:
    for reg in grid.get((math.floor(x / cell_mm), math.floor(y / cell_mm)), ()):
        if reg.contains_point(x, y):
            return True
    for reg in grid.get((-999999, -999999), ()):
        if reg.contains_point(x, y):
            return True
    return False


def run_highspeed_audit(
    project: BoardProject,
    power_tree: Dict[str, Any],
    base_diff_pairs: List[Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """执行 HS-01 ~ HS-09 高速 SI/EMI/PI 与 AI 画板盲区审计，返回 (findings, summary)。"""
    all_nets = project.all_nets()
    comp_map = project.component_by_designator()
    net_len = project.net_trace_length_mm()
    net_vias = project.net_via_count()

    base_pair_keys = {tuple(sorted((p["net_p"], p["net_n"]))) for p in base_diff_pairs}
    ext_diff_pairs = find_extended_diff_pairs(all_nets, exclude_pairs=base_pair_keys)
    all_diff_pairs = list(base_diff_pairs) + ext_diff_pairs

    partner_map: Dict[str, str] = {}
    for p in all_diff_pairs:
        partner_map[p["net_p"]] = p["net_n"]
        partner_map[p["net_n"]] = p["net_p"]

    hs_nets: Set[str] = set(partner_map.keys())
    power_rail_nets: Set[str] = {r["net"] for r in power_tree.get("power_rails", ())}
    for n in all_nets:
        if not n or _is_gnd(n) or n in power_rail_nets:
            continue
        if _CLK_RE.search(n) or _HS_HINT_RE.search(n):
            hs_nets.add(n)

    findings: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {f"HS-0{i}": 0 for i in range(1, 10)}

    # 按网络/层缓存走线与焊盘
    traces_by_net_layer: Dict[Tuple[str, int], List[TraceSegment]] = defaultdict(list)
    hs_traces: List[TraceSegment] = []
    pads_by_net: Dict[str, List[Pad]] = defaultdict(list)
    for t in project.traces:
        if not t.net:
            continue
        traces_by_net_layer[(t.net, t.layer_id)].append(t)
        if t.net in hs_nets and t.length_mm > 0.05:
            hs_traces.append(t)
    for p in project.pads:
        if p.net:
            pads_by_net[p.net].append(p)
    vias_by_net: Dict[str, List[Via]] = defaultdict(list)
    for v in project.vias:
        if v.net:
            vias_by_net[v.net].append(v)

    # ---------- HS-01: 扩展高速差分对等长、过孔对称与对内间距突变 ----------
    hs01_total = 0
    for pair in ext_diff_pairs:
        proto, np_n, nn_n = pair["protocol"], pair["net_p"], pair["net_n"]
        lp, ln = round(net_len.get(np_n, 0.0), 3), round(net_len.get(nn_n, 0.0), 3)
        vp, vn = net_vias.get(np_n, 0), net_vias.get(nn_n, 0)
        if lp == 0 and ln == 0:
            continue
        skew = round(abs(lp - ln), 3)
        limit = 2.0 if proto in ("LAN", "DDR") else 1.0
        reasons: List[str] = []
        loc = None
        if skew > limit:
            reasons.append(f"等长偏差 {skew} mm > {limit} mm")
        if vp != vn:
            reasons.append(f"换层过孔不对称（{vp} vs {vn}）")

        # 采样同层对内中心距评估耦合突变
        gaps: List[Tuple[float, Tuple[float, float], int]] = []
        for (n_key, lid), segs_p in traces_by_net_layer.items():
            if n_key != np_n:
                continue
            segs_n = traces_by_net_layer.get((nn_n, lid), ())
            if not segs_n:
                continue
            for sa in segs_p[:24]:
                if sa.length_mm < 0.4:
                    continue
                for sb in segs_n[:24]:
                    res = _seg_overlap_and_gap(sa, sb)
                    if res and res[1] <= 1.5:
                        gaps.append((res[1], res[2], lid))
                        break
        if len(gaps) >= 3:
            gvals = [g[0] for g in gaps]
            g_min, g_max = min(gvals), max(gvals)
            if (g_max - g_min) > 0.25 and g_max > g_min * 2.2:
                reasons.append(f"对内耦合间距突变（{g_min:.2f}→{g_max:.2f} mm）")
                worst_g = max(gaps, key=lambda x: x[0])
                loc = {"x_mm": worst_g[1][0], "y_mm": worst_g[1][1], "layer_id": worst_g[2]}

        if reasons:
            hs01_total += 1
            if loc is None and traces_by_net_layer:
                first_s = next((s for s in hs_traces if s.net == np_n), None)
                if first_s:
                    loc = {"x_mm": round((first_s.start_mm[0] + first_s.end_mm[0]) / 2, 3), "y_mm": round((first_s.start_mm[1] + first_s.end_mm[1]) / 2, 3), "layer_id": first_s.layer_id}
            if counts["HS-01"] < 12:
                counts["HS-01"] += 1
                item: Dict[str, Any] = {
                    "rule_id": "HS-01",
                    "severity": "P1",
                    "category": "high_speed",
                    "net": f"{np_n}/{nn_n}",
                    "target": f"{proto} 差分对",
                    "message": f"{proto} 高速差分对 {np_n}/{nn_n}：" + "；".join(reasons),
                    "advisory": True,
                }
                if loc:
                    item["location"] = loc
                findings.append(item)

    # ---------- HS-02: 高速换层过孔回流地孔距离 ----------
    gnd_via_pts = [(v.x_mm, v.y_mm) for v in project.vias if _is_gnd(v.net)]
    gnd_via_grid = _PointGrid(gnd_via_pts, cell_mm=2.0)
    hs02_total = 0
    hs02_worst: List[Tuple[float, Via]] = []
    if gnd_via_pts:
        for net in sorted(hs_nets):
            for v in vias_by_net.get(net, ()):
                d = gnd_via_grid.nearest_dist(v.x_mm, v.y_mm, max_search_mm=15.0)
                if d is None or d > 2.5:
                    hs02_total += 1
                    hs02_worst.append((d if d is not None else 99.0, v))
        hs02_worst.sort(key=lambda x: -x[0])
        for dist_mm, v in hs02_worst[:10]:
            counts["HS-02"] += 1
            dist_txt = f"{dist_mm:.2f} mm" if dist_mm < 50 else ">15 mm"
            findings.append({
                "rule_id": "HS-02",
                "severity": "P1",
                "category": "return_path",
                "net": v.net,
                "target": f"VIA @ ({v.x_mm:.2f}, {v.y_mm:.2f}) mm",
                "message": f"高速信号 {v.net} 换层过孔附近 {dist_txt} 内无 GND 回流过孔（建议 ≤ 2.0 mm），换层回流环路偏大",
                "advisory": True,
                "location": {"x_mm": round(v.x_mm, 3), "y_mm": round(v.y_mm, 3), "layer_id": 12},
            })

    # ---------- HS-03: 去耦电容到 IC 电源引脚真实物理距离 ----------
    hs03_total = 0
    hs03_candidates: List[Tuple[float, str, Pad, Pad]] = []
    for rail in power_tree.get("power_rails", ()):
        pnet = rail["net"]
        cap_set = set(rail.get("decoupling_caps", ()))
        if not cap_set:
            continue
        cap_pads = [p for p in pads_by_net.get(pnet, ()) if p.designator in cap_set]
        ic_pads = [
            p for p in pads_by_net.get(pnet, ())
            if p.designator != "BOARD" and comp_map.get(p.designator) and comp_map[p.designator].role in ("ic", "regulator")
        ]
        if not cap_pads or not ic_pads:
            continue
        worst_d = -1.0
        worst_ic: Optional[Pad] = None
        worst_cap: Optional[Pad] = None
        for ip in ic_pads:
            best_cp = min(cap_pads, key=lambda cp: math.hypot(ip.x_mm - cp.x_mm, ip.y_mm - cp.y_mm))
            d = math.hypot(ip.x_mm - best_cp.x_mm, ip.y_mm - best_cp.y_mm)
            if d > worst_d:
                worst_d, worst_ic, worst_cap = d, ip, best_cp
        if worst_ic and worst_cap and worst_d > 10.0:
            hs03_total += 1
            hs03_candidates.append((worst_d, pnet, worst_ic, worst_cap))
    hs03_candidates.sort(key=lambda x: -x[0])
    for d, pnet, ip, cp in hs03_candidates[:10]:
        counts["HS-03"] += 1
        findings.append({
            "rule_id": "HS-03",
            "severity": "P1",
            "category": "pi_decoupling",
            "net": pnet,
            "target": f"{ip.designator}.{ip.pad_num} → {cp.designator}.{cp.pad_num}",
            "message": f"电源轨 {pnet} 上 {ip.designator}.{ip.pad_num} 距最近去耦电容 {cp.designator} 达 {d:.1f} mm（> 10.0 mm），高频退耦环路电感偏大",
            "advisory": True,
            "location": {"x_mm": round(ip.x_mm, 3), "y_mm": round(ip.y_mm, 3), "layer_id": ip.layer_id},
            "segment_mm": [[round(ip.x_mm, 3), round(ip.y_mm, 3)], [round(cp.x_mm, 3), round(cp.y_mm, 3)]],
        })

    # ---------- HS-04: 3W 高速串扰并行耦合风险 ----------
    seg_grid: Dict[Tuple[int, int, int], List[int]] = {}
    cell_xt = 2.0
    inv_xt = 1.0 / cell_xt
    for idx, seg in enumerate(hs_traces):
        if seg.length_mm < 0.4:
            continue
        pad_xt = max(3.0 * seg.width_mm, 0.6)
        x0 = math.floor((min(seg.start_mm[0], seg.end_mm[0]) - pad_xt) * inv_xt)
        x1 = math.floor((max(seg.start_mm[0], seg.end_mm[0]) + pad_xt) * inv_xt)
        y0 = math.floor((min(seg.start_mm[1], seg.end_mm[1]) - pad_xt) * inv_xt)
        y1 = math.floor((max(seg.start_mm[1], seg.end_mm[1]) + pad_xt) * inv_xt)
        if (x1 - x0 + 1) * (y1 - y0 + 1) > 120:
            continue
        for gx in range(x0, x1 + 1):
            for gy in range(y0, y1 + 1):
                seg_grid.setdefault((seg.layer_id, gx, gy), []).append(idx)

    coupled_len: Dict[Tuple[str, str], float] = defaultdict(float)
    coupled_loc: Dict[Tuple[str, str], Tuple[float, float, int]] = {}
    checked_pairs: Set[Tuple[int, int]] = set()
    for bucket in seg_grid.values():
        bl = len(bucket)
        if bl < 2 or bl > 80:
            continue
        for i in range(bl):
            ia = bucket[i]
            sa = hs_traces[ia]
            for j in range(i + 1, bl):
                ib = bucket[j]
                sb = hs_traces[ib]
                if sa.net == sb.net or partner_map.get(sa.net) == sb.net:
                    continue
                pk = (ia, ib) if ia < ib else (ib, ia)
                if pk in checked_pairs:
                    continue
                checked_pairs.add(pk)
                res = _seg_overlap_and_gap(sa, sb)
                if not res:
                    continue
                ov, gap, mid = res
                min_w = 3.0 * max(sa.width_mm, sb.width_mm, 0.1)
                if 0.05 < gap < min_w:
                    nkey = tuple(sorted((sa.net, sb.net)))
                    coupled_len[nkey] += ov
                    coupled_loc.setdefault(nkey, (mid[0], mid[1], sa.layer_id))

    hs04_items = [(ln, nkey) for nkey, ln in coupled_len.items() if ln >= 2.0]
    hs04_items.sort(key=lambda x: -x[0])
    hs04_total = len(hs04_items)
    for ln, (na, nb) in hs04_items[:10]:
        mx, my, lid = coupled_loc[(na, nb)]
        counts["HS-04"] += 1
        findings.append({
            "rule_id": "HS-04",
            "severity": "P1",
            "category": "crosstalk_3w",
            "net": f"{na}/{nb}",
            "target": f"{na} ↔ {nb}",
            "message": f"高速信号 {na} 与 {nb} 同层平行间距违反 3W 规则，累计强耦合长度 {ln:.1f} mm，建议拉开间距或包地隔离",
            "advisory": True,
            "location": {"x_mm": mx, "y_mm": my, "layer_id": lid},
        })

    # ---------- HS-05 & HS-06: 90°/锐角拐角、线宽突变、悬挂残桩 ----------
    def _snap(pt: Tuple[float, float]) -> Tuple[int, int]:
        return (round(pt[0] * 20), round(pt[1] * 20))  # 0.05 mm 量化

    hs05_total = 0
    hs06_total = 0
    for (net, lid), segs in sorted(traces_by_net_layer.items()):
        if net not in hs_nets or not segs:
            continue
        # 包含全部同网同层线段（含 <0.05 mm 焊盘入口微短线），避免虚假 HS-06 Stub
        adj: Dict[Tuple[int, int], List[Tuple[TraceSegment, Tuple[float, float]]]] = defaultdict(list)
        for s in segs:
            adj[_snap(s.start_mm)].append((s, s.end_mm))
            adj[_snap(s.end_mm)].append((s, s.start_mm))
        net_pads = [p for p in pads_by_net.get(net, ()) if p.layer_id in (lid, 12)]
        net_vs = vias_by_net.get(net, ())

        # HS-05: 度=2 顶点夹角与线宽突变
        for key, items in adj.items():
            if len(items) != 2:
                continue
            (sa, ea), (sb, eb) = items
            vx, vy = key[0] / 20.0, key[1] / 20.0
            # 若任一侧是圆弧离散段，跳过锐角判定，避免圆弧弦误报
            if not (sa.is_arc or sb.is_arc) and sa.length_mm >= 0.35 and sb.length_mm >= 0.35:
                uax, uay = ea[0] - vx, ea[1] - vy
                ubx, uby = eb[0] - vx, eb[1] - vy
                la, lb = math.hypot(uax, uay), math.hypot(ubx, uby)
                if la > 1e-6 and lb > 1e-6:
                    cos_int = max(-1.0, min(1.0, (uax * ubx + uay * uby) / (la * lb)))
                    int_deg = math.degrees(math.acos(cos_int))
                    if int_deg <= 95.0:
                        hs05_total += 1
                        if counts["HS-05"] < 12:
                            counts["HS-05"] += 1
                            findings.append({
                                "rule_id": "HS-05",
                                "severity": "P1",
                                "category": "impedance_geom",
                                "net": net,
                                "target": f"@ ({vx:.2f}, {vy:.2f}) mm",
                                "message": f"高速信号 {net} 存在锐角/直角拐弯（内角 {int_deg:.0f}°），建议改为 135° 斜角或圆弧走线",
                                "advisory": True,
                                "location": {"x_mm": round(vx, 3), "y_mm": round(vy, 3), "layer_id": lid},
                            })
            w_min, w_max = min(sa.width_mm, sb.width_mm), max(sa.width_mm, sb.width_mm)
            if w_min > 0.01 and sa.length_mm >= 0.05 and sb.length_mm >= 0.05 and (w_max - w_min) >= 0.05 and (w_max / w_min) >= 1.6:
                near_pad = any(math.hypot(vx - p.x_mm, vy - p.y_mm) <= 0.6 for p in net_pads)
                if not near_pad:
                    hs05_total += 1
                    if counts["HS-05"] < 12:
                        counts["HS-05"] += 1
                        findings.append({
                            "rule_id": "HS-05",
                            "severity": "P1",
                            "category": "impedance_geom",
                            "net": net,
                            "target": f"@ ({vx:.2f}, {vy:.2f}) mm",
                            "message": f"高速信号 {net} 非焊盘区线宽突变（{w_min:.2f}→{w_max:.2f} mm），存在阻抗不连续反射风险",
                            "advisory": True,
                            "location": {"x_mm": round(vx, 3), "y_mm": round(vy, 3), "layer_id": lid},
                        })

        # HS-06: 悬挂残桩（度=1 且远离任何同网络焊盘、过孔及 T 型支路）
        for key, items in adj.items():
            if len(items) != 1:
                continue
            seg, _ = items[0]
            if seg.length_mm < 0.8:
                continue
            vx, vy = key[0] / 20.0, key[1] / 20.0
            near_term = (
                any(math.hypot(vx - p.x_mm, vy - p.y_mm) <= max(p.width_mm, p.height_mm, 0.6) * 0.75 + 0.35 for p in net_pads)
                or any(math.hypot(vx - v.x_mm, vy - v.y_mm) <= max(v.diameter_mm, 0.6) + 0.35 for v in net_vs)
                or any(other is not seg and _seg_point_dist(vx, vy, other) <= max(other.width_mm, seg.width_mm, 0.25) + 0.25 for other in segs)
            )
            if not near_term:
                hs06_total += 1
                if counts["HS-06"] < 8:
                    counts["HS-06"] += 1
                    findings.append({
                        "rule_id": "HS-06",
                        "severity": "P1",
                        "category": "stub",
                        "net": net,
                        "target": f"STUB @ ({vx:.2f}, {vy:.2f}) mm",
                        "message": f"高速信号 {net} 存在悬挂残桩 Stub（端长 {seg.length_mm:.2f} mm 未连接焊盘/过孔），易引发高频信号反射",
                        "advisory": True,
                        "location": {"x_mm": round(vx, 3), "y_mm": round(vy, 3), "layer_id": lid},
                        "segment_mm": [[round(seg.start_mm[0], 3), round(seg.start_mm[1], 3)], [round(seg.end_mm[0], 3), round(seg.end_mm[1], 3)]],
                    })

    # ---------- HS-07: 参考平面跨分割 / 铜皮禁布挖空区检测 ----------
    gnd_regions_raw: Dict[int, List[CopperRegion]] = defaultdict(list)
    prohibit_by_layer: Dict[int, List[CopperRegion]] = defaultdict(list)
    for reg in project.copper_regions:
        if reg.kind == "prohibit":
            prohibit_by_layer[reg.layer_id].append(reg)
        elif _is_gnd(reg.net):
            gnd_regions_raw[reg.layer_id].append(reg)

    # 仅将具备实质 GND 铺铜面积（>= 板面 12%）的铜层视为参考地平面，避免电源层/信号层上的零星地皮引发虚假跨分割
    board_area = (project.outline.width_mm * project.outline.height_mm) if (project.outline and project.outline.width_mm > 0 and project.outline.height_mm > 0) else 0.0
    gnd_regions_by_layer: Dict[int, List[CopperRegion]] = {}
    for lid, regs in gnd_regions_raw.items():
        if board_area <= 0.0:
            gnd_regions_by_layer[lid] = regs
        else:
            max_reg_area = max((r.bbox_mm[2] - r.bbox_mm[0]) * (r.bbox_mm[3] - r.bbox_mm[1]) for r in regs)
            sum_reg_area = sum((r.bbox_mm[2] - r.bbox_mm[0]) * (r.bbox_mm[3] - r.bbox_mm[1]) for r in regs)
            if max(max_reg_area, sum_reg_area) >= 0.12 * board_area:
                gnd_regions_by_layer[lid] = regs

    gnd_grids: Dict[int, Dict[Tuple[int, int], List[CopperRegion]]] = {
        lid: _build_region_grid(regs) for lid, regs in gnd_regions_by_layer.items()
    }
    prohib_grids: Dict[int, Dict[Tuple[int, int], List[CopperRegion]]] = {
        lid: _build_region_grid(regs) for lid, regs in prohibit_by_layer.items()
    }

    plane_check_layers: Set[int] = set()
    hs07_total = 0
    seen_split_net_layer: Dict[Tuple[str, int], int] = defaultdict(int)
    for seg in hs_traces:
        if seg.length_mm < 1.0:
            continue
        adj_refs = _find_adjacent_ref_layers(project, seg.layer_id, gnd_regions_by_layer)
        if not adj_refs:
            continue
        plane_check_layers.add(seg.layer_id)
        if counts["HS-07"] >= 12 and seen_split_net_layer[(seg.net, seg.layer_id)] >= 2:
            continue
        # 在内缩端点区间内均匀采样，避免焊盘周边正常避空误报
        inset = min(0.35 / seg.length_mm, 0.25)
        n_samples = max(2, min(6, int(seg.length_mm / 1.0)))
        uncovered_pts: List[Tuple[float, float]] = []
        ref_lid = adj_refs[0]
        for k in range(n_samples):
            t = inset + (1.0 - 2.0 * inset) * (k / max(1, n_samples - 1))
            sx = seg.start_mm[0] + (seg.end_mm[0] - seg.start_mm[0]) * t
            sy = seg.start_mm[1] + (seg.end_mm[1] - seg.start_mm[1]) * t
            covered = False
            for rl in adj_refs:
                if _point_covered_by_grid(sx, sy, gnd_grids[rl]):
                    if rl not in prohib_grids or not _point_covered_by_grid(sx, sy, prohib_grids[rl]):
                        covered = True
                        break
            if not covered:
                uncovered_pts.append((sx, sy))
        if uncovered_pts:
            # 确认至少有一个相邻区域在采样点附近（区分“局部跨分割/挖空”与“整板未敷铜边缘”）
            hs07_total += 1
            if seen_split_net_layer[(seg.net, seg.layer_id)] < 2 and counts["HS-07"] < 12:
                seen_split_net_layer[(seg.net, seg.layer_id)] += 1
                counts["HS-07"] += 1
                mx, my = uncovered_pts[len(uncovered_pts) // 2]
                layer_name = project.layers.get(seg.layer_id, f"L{seg.layer_id}")
                ref_name = project.layers.get(ref_lid, f"L{ref_lid}")
                findings.append({
                    "rule_id": "HS-07",
                    "severity": "P1",
                    "category": "plane_split",
                    "net": seg.net,
                    "target": f"{layer_name} → 参考面 {ref_name} @ ({mx:.2f}, {my:.2f}) mm",
                    "message": f"高速信号 {seg.net}（{layer_name}）在 ({mx:.2f}, {my:.2f}) mm 处下方参考地平面（{ref_name}）缺失或跨分割/挖空，存在严重 EMI 与回流断裂风险",
                    "advisory": True,
                    "location": {"x_mm": round(mx, 3), "y_mm": round(my, 3), "layer_id": seg.layer_id},
                    "segment_mm": [[round(seg.start_mm[0], 3), round(seg.start_mm[1], 3)], [round(seg.end_mm[0], 3), round(seg.end_mm[1], 3)]],
                })

    # ---------- HS-08: 走线距板边安全边距（DFM）+ 主电源干路过细 ----------
    hs08_total = 0
    edge_flagged_nets: Set[str] = set()
    if project.outline and project.outline.width_mm > 1.0 and project.outline.height_mm > 1.0:
        ol = project.outline
        cx = (ol.min_x_mm + ol.max_x_mm) / 2.0
        cy = (ol.min_y_mm + ol.max_y_mm) / 2.0
        rad = min(ol.width_mm, ol.height_mm) / 2.0
        for seg in project.traces:
            if not seg.net or seg.length_mm < 0.2 or seg.net in edge_flagged_nets:
                continue
            half_w = seg.width_mm / 2.0
            bad_pt: Optional[Tuple[float, float]] = None
            min_edge = 999.0
            for px, py in (seg.start_mm, seg.end_mm):
                if project.outline_is_circle:
                    edge_d = rad - math.hypot(px - cx, py - cy) - half_w
                else:
                    edge_d = min(px - ol.min_x_mm, ol.max_x_mm - px, py - ol.min_y_mm, ol.max_y_mm - py) - half_w
                if edge_d < min_edge:
                    min_edge, bad_pt = edge_d, (px, py)
            if bad_pt and 0.0 <= min_edge < 0.30:
                edge_flagged_nets.add(seg.net)
                hs08_total += 1
                if counts["HS-08"] < 8:
                    counts["HS-08"] += 1
                    findings.append({
                        "rule_id": "HS-08",
                        "severity": "P1",
                        "category": "dfm_edge",
                        "net": seg.net,
                        "target": f"@ ({bad_pt[0]:.2f}, {bad_pt[1]:.2f}) mm",
                        "message": f"网络 {seg.net} 走线边缘距板边仅 {min_edge:.2f} mm（< 0.30 mm 嘉立创铣边安全建议），存在露铜/伤线风险",
                        "advisory": True,
                        "location": {"x_mm": round(bad_pt[0], 3), "y_mm": round(bad_pt[1], 3), "layer_id": seg.layer_id},
                    })

    thin_pwr_len: Dict[str, float] = defaultdict(float)
    thin_pwr_loc: Dict[str, TraceSegment] = {}
    for seg in project.traces:
        if seg.net and _MAIN_PWR_RE.match(seg.net) and 0.0 < seg.width_mm < 0.25:
            thin_pwr_len[seg.net] += seg.length_mm
            thin_pwr_loc.setdefault(seg.net, seg)
    for pnet, tot_len in sorted(thin_pwr_len.items()):
        if tot_len >= 2.0:
            hs08_total += 1
            s = thin_pwr_loc[pnet]
            if counts["HS-08"] < 10:
                counts["HS-08"] += 1
                findings.append({
                    "rule_id": "HS-08",
                    "severity": "P1",
                    "category": "current_capacity",
                    "net": pnet,
                    "target": f"w={s.width_mm:.2f} mm",
                    "message": f"主电源轨 {pnet} 存在累计 {tot_len:.1f} mm 细走线（线宽 {s.width_mm:.2f} mm < 0.25 mm / 10 mil），大电流下压降与温升偏高",
                    "advisory": True,
                    "location": {"x_mm": round((s.start_mm[0] + s.end_mm[0]) / 2, 3), "y_mm": round((s.start_mm[1] + s.end_mm[1]) / 2, 3), "layer_id": s.layer_id},
                })

    # ---------- HS-09: 晶振本体下方/紧贴 1.0 mm 内穿过异网信号线 ----------
    hs09_total = 0
    comp_nets_map = project.component_nets()
    for comp in project.components:
        if comp.role != "crystal":
            continue
        x_nets = comp_nets_map.get(comp.designator, set())
        adj_layers: Set[int] = {comp.layer_id}
        if project.stackup_order and comp.layer_id in project.stackup_order:
            idx = project.stackup_order.index(comp.layer_id)
            if idx > 0:
                adj_layers.add(project.stackup_order[idx - 1])
            if idx + 1 < len(project.stackup_order):
                adj_layers.add(project.stackup_order[idx + 1])
        else:
            adj_layers.add(2 if comp.layer_id == 1 else 1)
        off_nets: List[str] = []
        off_seen: Set[str] = set()
        for seg in project.traces:
            if seg.layer_id not in adj_layers or not seg.net or _is_gnd(seg.net) or seg.net in x_nets:
                continue
            if _seg_point_dist(comp.x_mm, comp.y_mm, seg) <= 1.0:
                if seg.net not in off_seen:
                    off_seen.add(seg.net)
                    off_nets.append(seg.net)
                if len(off_nets) >= 4:
                    break
        if off_nets:
            hs09_total += 1
            counts["HS-09"] += 1
            findings.append({
                "rule_id": "HS-09",
                "severity": "P1",
                "category": "crystal_keepout",
                "net": "/".join(off_nets[:3]),
                "target": f"{comp.display_label()} 周边",
                "message": f"晶振 {comp.display_label()} 下方/紧贴 1.0 mm 内穿过异网走线 {'、'.join(off_nets[:3])}，易引入开关噪声导致起振抖动或时钟辐射耦合",
                "advisory": True,
                "location": {"x_mm": round(comp.x_mm, 3), "y_mm": round(comp.y_mm, 3), "layer_id": comp.layer_id},
            })

    hs_summary = {
        "extended_diff_pairs": [f"{p['protocol']}:{p['net_p']}/{p['net_n']}" for p in ext_diff_pairs],
        "highspeed_net_count": len(hs_nets),
        "gnd_copper_layers": sorted(gnd_regions_by_layer.keys()),
        "plane_check_available": bool(plane_check_layers),
        "stackup_copper_layers": len(project.stackup_order),
        "dielectric_configured": project.dielectric_configured,
        "impedance_mode": "stackup_configured" if project.dielectric_configured else "geometry_continuity_only",
        "counts_total": {
            "HS-01": hs01_total,
            "HS-02": hs02_total,
            "HS-03": hs03_total,
            "HS-04": hs04_total,
            "HS-05": hs05_total,
            "HS-06": hs06_total,
            "HS-07": hs07_total,
            "HS-08": hs08_total,
            "HS-09": hs09_total,
        },
        "reported_findings": len(findings),
    }
    return findings, hs_summary
