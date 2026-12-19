"""高密度板可测性（DFT）物理间隙求解器与 1:1 Pogo-Pin 针床测试底板 `.eprj3` 生成器。

核心工程能力：
1. DFT 可测性求解（`analyze_dft_accessibility`）：
   - 覆盖所有电源轨、GND 与关键通信/启动接口网络，计算最佳表笔焊盘的真实边缘间隙（`min_neighbor_clearance_mm`）；
   - 评估底层针床可达性（THT 通孔或底层焊盘）并输出 0~100 分量化 DFT 评分与高速差分零桩线（Stub）防呆提醒。
2. 1:1 Pogo-Pin 测试治具底板 `.eprj3` 生成（`generate_pogo_fixture_eprj3`）：
   - 自动避让探针最小中心距冲突（同一网络自动切换备选焊盘，绝不生成物理碰撞焊盘）；
   - 严格遵循嘉立创 EDA 专业版 `.eprj3` / `.epcb2`（LF 行尾 + 16 位十六进制 ID + 单调 ticket）规范写出测试架底板工程，
     附带 `fixture_pinmap.csv` 与 `fixture_test_plan.md`；
   - 落盘后自动用 `load_project()` 反向回读做闭环校验，实测验证所有探针坐标偏移 <= 0.005 mm（零偏移保证）。
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .circuit_audit import is_gnd_net, run_circuit_audit
from .drc_runner import build_official_eprj3_index
from .models import BoardProject, Pad
from .project_loader import MIL_TO_MM, load_project

MM_TO_MIL = 1.0 / MIL_TO_MM


def _pad_radius_mm(pad: Pad) -> float:
    return max(pad.width_mm, pad.height_mm, pad.hole_mm, 0.5) * 0.5


def _layers_conflict(lid_a: int, lid_b: int) -> bool:
    """判断两颗焊盘是否在板卡同一铜面可接触（任一为多层通孔 12 则双面均冲突）。"""
    return lid_a == lid_b or lid_a == 12 or lid_b == 12


class _PadSpatialIndex:
    """2D 均匀网格空间索引，将高密度主板（数千焊盘）的最近异网络边缘隙查询从 O(N^2) 加速至近似 O(N)。"""

    def __init__(self, pads: List[Pad], cell_mm: float = 2.0) -> None:
        self.cell_mm = cell_mm
        self.radii = [_pad_radius_mm(p) for p in pads]
        self.max_r = max(self.radii) if self.radii else 0.25
        self.grid: Dict[Tuple[int, int], List[int]] = {}
        self.pads = pads
        if not pads:
            self.gx_min = self.gx_max = self.gy_min = self.gy_max = 0
            return
        inv = 1.0 / cell_mm
        gxs: List[int] = []
        gys: List[int] = []
        for idx, p in enumerate(pads):
            gx = math.floor(p.x_mm * inv)
            gy = math.floor(p.y_mm * inv)
            gxs.append(gx)
            gys.append(gy)
            self.grid.setdefault((gx, gy), []).append(idx)
        self.gx_min, self.gx_max = min(gxs), max(gxs)
        self.gy_min, self.gy_max = min(gys), max(gys)
        self.max_ring = max(self.gx_max - self.gx_min, self.gy_max - self.gy_min)

    def nearest_foreign_clearance(self, pad: Pad) -> Tuple[float, float, Optional[str]]:
        if not self.pads:
            return (99.0, 99.0, None)
        r_self = _pad_radius_mm(pad)
        cx = math.floor(pad.x_mm / self.cell_mm)
        cy = math.floor(pad.y_mm / self.cell_mm)
        best_edge = float("inf")
        best_center = float("inf")
        nearest_label: Optional[str] = None
        pads = self.pads
        radii = self.radii
        grid = self.grid
        for ring in range(0, self.max_ring + 1):
            if ring > 0 and best_edge < float("inf"):
                min_possible = (ring - 1) * self.cell_mm - r_self - self.max_r
                if min_possible >= best_edge:
                    break
            if ring == 0:
                cells = [(cx, cy)]
            else:
                x0, x1 = cx - ring, cx + ring
                y0, y1 = cy - ring, cy + ring
                cells = []
                for gx in range(x0, x1 + 1):
                    cells.append((gx, y0))
                    cells.append((gx, y1))
                for gy in range(y0 + 1, y1):
                    cells.append((x0, gy))
                    cells.append((x1, gy))
            for key in cells:
                bucket = grid.get(key)
                if not bucket:
                    continue
                for idx in bucket:
                    other = pads[idx]
                    if other is pad:
                        continue
                    if pad.net and other.net == pad.net:
                        continue
                    if not _layers_conflict(pad.layer_id, other.layer_id):
                        continue
                    center_d = math.hypot(pad.x_mm - other.x_mm, pad.y_mm - other.y_mm)
                    edge_d = center_d - r_self - radii[idx]
                    if (edge_d, center_d) < (best_edge, best_center):
                        best_edge = edge_d
                        best_center = center_d
                        nearest_label = f"{other.designator}.{other.pad_num}({other.net or 'NC'})"
        if best_edge == float("inf"):
            return (99.0, 99.0, None)
        return (round(max(best_edge, 0.0), 3), round(best_center, 3), nearest_label)


def compute_pad_clearance_mm(
    pad: Pad,
    all_pads: List[Pad],
    spatial_index: Optional[_PadSpatialIndex] = None,
) -> Tuple[float, float, Optional[str]]:
    """计算指定焊盘到最近异网络同面焊盘的真实边缘间隙与中心距（返回 edge_mm, center_mm, nearest_label）。"""
    if spatial_index is not None:
        return spatial_index.nearest_foreign_clearance(pad)
    return _PadSpatialIndex(all_pads).nearest_foreign_clearance(pad)


def _collect_critical_nets(project: BoardProject, audit: Dict[str, Any]) -> List[Tuple[str, str]]:
    """收集需要纳入 DFT 可测性评估的关键网络列表 [(net, category), ...]。"""
    ordered: List[Tuple[str, str]] = []
    seen: Set[str] = set()

    def _add(net: str, cat: str) -> None:
        if net and net not in seen:
            seen.add(net)
            ordered.append((net, cat))

    pt = audit["power_tree"]
    for g in pt["gnd_nets"][:2]:
        _add(g, "gnd")
    for r in pt["power_rails"]:
        _add(r["net"], "power")

    ifaces = audit["interfaces_detected"]
    for n in ifaces["usb_cc"]:
        _add(n, "usb_cc")
    for item in ifaces["diff_pairs"]:
        proto, pair_str = item.split(":", 1)
        for n in pair_str.split("/"):
            _add(n, f"diff_{proto.lower()}")
    for n in ifaces["i2c"]:
        _add(n, "i2c")
    for n in ifaces["uart"]:
        _add(n, "uart")
    for n in ifaces["spi"]:
        _add(n, "spi")

    for n in sorted(project.all_nets()):
        if re.search(r"(^|[_-])(BOOT\d*|NRST|RESET|SWDIO|SWCLK)\d*$", n, re.IGNORECASE):
            _add(n, "mcu_debug")

    # 纯无源排线/转接板（未按电源或标准通信总线命名）时，自动回退纳入所有活跃导通网络（最多 32 条）
    if not ordered:
        for n in sorted(project.all_nets())[:32]:
            _add(n, "signal")

    return ordered


def _rank_pogo_candidates(
    project: BoardProject,
    net: str,
    spatial_index: Optional[_PadSpatialIndex] = None,
    comp_map: Optional[Dict[str, Any]] = None,
) -> List[Pad]:
    """为某条网络按针床/表笔友好度排序候选焊盘（先避开 <0.35mm 密脚拥挤点 → 底层/通孔优先 → 角色与间隙优先）。"""
    cmap = comp_map if comp_map is not None else project.component_by_designator()
    all_pads = project.pads
    sidx = spatial_index if spatial_index is not None else _PadSpatialIndex(all_pads)
    cands = [p for p in all_pads if p.net == net and p.designator != "BOARD"]

    def _key(pad: Pad) -> Tuple[int, int, int, float, float, str, str]:
        edge_mm, _, _ = sidx.nearest_foreign_clearance(pad)
        not_congested = 1 if edge_mm >= 0.35 else 0
        bottom_ok = 1 if pad.layer_id in (2, 12) else 0
        comp = cmap.get(pad.designator)
        role = comp.role if comp else "other"
        role_prio = {
            "testpoint": 6,
            "connector": 5,
            "capacitor": 4,
            "resistor": 4,
            "protection": 4,
            "regulator": 2,
            "ic": 1,
        }.get(role, 1)
        return (-not_congested, -bottom_ok, -role_prio, -edge_mm, -pad.area_mm2, pad.designator, pad.pad_num)

    return sorted(cands, key=_key)


def analyze_dft_accessibility(
    project: BoardProject,
    min_clearance_mm: float = 0.65,
    *,
    _audit: Optional[Dict[str, Any]] = None,
    _spatial_index: Optional[_PadSpatialIndex] = None,
    _ranked_cache: Optional[Dict[str, List[Pad]]] = None,
) -> Dict[str, Any]:
    """对板卡所有关键电源/接口/调试网络执行物理探针间隙与针床可测性（DFT）量化评估。"""
    audit = _audit if _audit is not None else run_circuit_audit(project)
    critical = _collect_critical_nets(project, audit)
    all_pads = project.pads
    sidx = _spatial_index if _spatial_index is not None else _PadSpatialIndex(all_pads)
    comp_map = project.component_by_designator()

    probes: List[Dict[str, Any]] = []
    recommendations: List[str] = []
    safe_cnt = 0
    bottom_cnt = 0
    reachable_cnt = 0

    for net, cat in critical:
        hand_pad = project.best_probe_pad(net)
        pogo_cands = _rank_pogo_candidates(project, net, spatial_index=sidx, comp_map=comp_map)
        if _ranked_cache is not None:
            _ranked_cache[net] = pogo_cands
        chosen = pogo_cands[0] if pogo_cands else hand_pad
        if not chosen:
            probes.append({
                "net": net,
                "category": cat,
                "reachable": False,
                "bottom_accessible": False,
                "clearance_status": "unreachable",
            })
            recommendations.append(f"网络 `{net}` 无可探测物理焊盘，建议补充 Ø1.0 mm 测试点")
            continue

        reachable_cnt += 1
        clearance_mm, center_pitch_mm, nearest = sidx.nearest_foreign_clearance(chosen)
        bottom_ok = chosen.layer_id in (2, 12)
        if bottom_ok:
            bottom_cnt += 1

        if clearance_mm >= min_clearance_mm:
            c_status = "safe"
            safe_cnt += 1
        elif clearance_mm >= 0.35:
            c_status = "tight"
            recommendations.append(
                f"网络 `{net}` 最佳测点 `{chosen.designator}.{chosen.pad_num}` 边缘间隙 {clearance_mm} mm（中心距 {center_pitch_mm} mm < 推荐安全隙 {min_clearance_mm} mm），表笔易滑针"
            )
        else:
            c_status = "congested"
            recommendations.append(
                f"网络 `{net}` 测点 `{chosen.designator}.{chosen.pad_num}` 极度拥挤（边缘间隙 {clearance_mm} mm / 中心距 {center_pitch_mm} mm），建议外引专用 Ø1.0 mm 测试焊盘"
            )

        stub_warn = cat.startswith("diff_")
        probes.append({
            "net": net,
            "category": cat,
            "reachable": True,
            "designator": chosen.designator,
            "pad_num": chosen.pad_num,
            "layer_id": chosen.layer_id,
            "x_mm": round(chosen.x_mm, 3),
            "y_mm": round(chosen.y_mm, 3),
            "bottom_accessible": bottom_ok,
            "min_neighbor_clearance_mm": clearance_mm,
            "min_neighbor_center_pitch_mm": center_pitch_mm,
            "nearest_neighbor": nearest,
            "clearance_status": c_status,
            "high_speed_no_stub_warning": stub_warn,
        })

    total = max(len(critical), 1)
    tp_cov = audit["dft_coverage"]
    tp_ratio = (
        tp_cov["power_rails_with_tp"] / tp_cov["power_rail_count"]
        if tp_cov["power_rail_count"] > 0 else 1.0
    )
    dft_score = round(
        40.0 * (reachable_cnt / total)
        + 30.0 * (safe_cnt / total)
        + 20.0 * (bottom_cnt / total)
        + 10.0 * tp_ratio,
        1,
    )

    return {
        "project": project.summary(),
        "min_clearance_threshold_mm": min_clearance_mm,
        "summary": {
            "critical_net_count": len(critical),
            "reachable_count": reachable_cnt,
            "clearance_safe_count": safe_cnt,
            "bottom_pogo_ready_count": bottom_cnt,
            "dft_score_100": dft_score,
        },
        "probes": probes,
        "recommendations": recommendations[:20],
    }


def _hex16(seed: str) -> str:
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def _extract_boilerplate_records(source_path: Path) -> List[str]:
    """若存在真实 .eprj3/.epcb2/.epro2 源文件，提取其板级 LAYER/RULE/PREFERENCE 样板记录（官方推荐）。"""
    import zipfile

    lines: List[str] = []
    try:
        if source_path.is_file() and source_path.suffix.lower() == ".eprj3":
            source_path = source_path.parent
        if source_path.is_dir():
            pcbs = sorted(p for p in source_path.rglob("*") if p.suffix.lower() in (".epcb2", ".epru"))
            if pcbs:
                lines = pcbs[0].read_text(encoding="utf-8", errors="ignore").splitlines()
        elif source_path.is_file() and source_path.suffix.lower() in (".epcb2", ".epru"):
            lines = source_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        elif source_path.is_file() and zipfile.is_zipfile(source_path):
            with zipfile.ZipFile(source_path, "r") as zf:
                pcbs = sorted(n for n in zf.namelist() if Path(n).suffix.lower() in (".epcb2", ".epru"))
                if pcbs:
                    lines = zf.read(pcbs[0]).decode("utf-8", errors="ignore").splitlines()
    except Exception:
        return []

    keep_types = {"LAYER", "LAYER_PHYS", "RULE", "PREFERENCE", "PRIMITIVE", "PANELIZE", "D3_ATTRIBUTE"}
    in_pcb = False
    out: List[str] = []
    for raw in lines:
        s = raw.strip()
        if "||" not in s:
            continue
        h_part, b_part = s.split("||", 1)
        try:
            hdr = json.loads(h_part)
        except json.JSONDecodeError:
            continue
        rt = hdr.get("type")
        if rt == "DOCHEAD":
            body_clean = b_part[:-1] if b_part.endswith("|") else b_part
            try:
                in_pcb = json.loads(body_clean).get("docType") == "PCB"
            except json.JSONDecodeError:
                in_pcb = False
            continue
        if in_pcb and rt in keep_types:
            out.append(s)
    return out


def generate_pogo_fixture_eprj3(
    project: BoardProject,
    output_dir: Path | str,
    *,
    fixture_name: Optional[str] = None,
    border_mm: float = 6.0,
    pogo_drill_mm: float = 1.3,
    pogo_pad_mm: float = 2.2,
    min_pogo_pitch_mm: float = 1.9,
) -> Dict[str, Any]:
    """按待测板测试点 1:1 坐标自动生成零偏移 Pogo-Pin 针床测试底板 `.eprj3` 工程与引脚映射。"""
    out_root = Path(output_dir).resolve()
    base_stem = re.sub(r"[^A-Za-z0-9_\-]", "_", Path(project.pcb_name).stem or "Board")
    fname = fixture_name or f"{base_stem}_PogoFixture"
    proj_dir = out_root / fname
    pcb_dir = proj_dir / "pcb"
    pcb_dir.mkdir(parents=True, exist_ok=True)

    audit = run_circuit_audit(project)
    sidx = _PadSpatialIndex(project.pads)
    ranked_cache: Dict[str, List[Pad]] = {}
    dft = analyze_dft_accessibility(project, _audit=audit, _spatial_index=sidx, _ranked_cache=ranked_cache)
    critical = _collect_critical_nets(project, audit)

    # 1. 带最小探针中心距防碰撞约束的 1:1 探针选点求解
    placed_probes: List[Dict[str, Any]] = []
    skipped_collisions: List[Dict[str, Any]] = []

    for net, cat in critical:
        cands = ranked_cache.get(net) or _rank_pogo_candidates(project, net, spatial_index=sidx)
        if not cands:
            continue
        chosen: Optional[Pad] = None
        for cand in cands:
            conflict = any(
                math.hypot(cand.x_mm - ex["x_mm"], cand.y_mm - ex["y_mm"]) < min_pogo_pitch_mm
                for ex in placed_probes
            )
            if not conflict:
                chosen = cand
                break
        if chosen is None:
            skipped_collisions.append({
                "net": net,
                "category": cat,
                "reason": f"该网络所有候选焊盘均与已布设探针中心距 < {min_pogo_pitch_mm} mm（物理探针套管冲突）",
            })
            continue

        pin_des = f"P{len(placed_probes) + 1}"
        placed_probes.append({
            "fixture_designator": pin_des,
            "fixture_net": f"TP_{net}",
            "dut_net": net,
            "category": cat,
            "dut_pad": f"{chosen.designator}.{chosen.pad_num}",
            "dut_layer_id": chosen.layer_id,
            "x_mm": round(chosen.x_mm, 3),
            "y_mm": round(chosen.y_mm, 3),
        })

    # 2. 计算治具外框（在待测板外框基础上四周扩展 border_mm，布置 4 颗 Ø3.2 mm 定位导柱孔）
    if project.outline:
        ox0, oy0, ox1, oy1 = (
            project.outline.min_x_mm,
            project.outline.min_y_mm,
            project.outline.max_x_mm,
            project.outline.max_y_mm,
        )
    elif placed_probes:
        ox0 = min(p["x_mm"] for p in placed_probes) - 5.0
        oy0 = min(p["y_mm"] for p in placed_probes) - 5.0
        ox1 = max(p["x_mm"] for p in placed_probes) + 5.0
        oy1 = max(p["y_mm"] for p in placed_probes) + 5.0
    else:
        ox0, oy0, ox1, oy1 = 0.0, 0.0, 60.0, 40.0

    fx0, fy0, fx1, fy1 = ox0 - border_mm, oy0 - border_mm, ox1 + border_mm, oy1 + border_mm
    tooling_inset = max(border_mm * 0.5, 3.0)
    tooling_holes: List[Tuple[str, float, float, float]] = [
        ("MH1", fx0 + tooling_inset, fy0 + tooling_inset, 3.2),
        ("MH2", fx1 - tooling_inset, fy0 + tooling_inset, 3.2),
        ("MH3", fx1 - tooling_inset, fy1 - tooling_inset, 3.2),
        ("MH4", fx0 + tooling_inset, fy1 - tooling_inset, 3.2),
    ]
    # 若待测板本身已有独立安装孔，也按 1:1 坐标映射到治具导柱孔
    dut_mh_idx = 0
    for pad in project.pads:
        if pad.designator == "BOARD" and pad.hole_mm >= 2.0:
            dut_mh_idx += 1
            tooling_holes.append((f"DUT_MH{dut_mh_idx}", round(pad.x_mm, 3), round(pad.y_mm, 3), round(pad.hole_mm, 2)))

    # 3. 按官方 V4.1.78 .epcb2 格式组装多文档日志（LF 行尾 + 16 位十六进制 ID + 高位单调 ticket）
    dev_uuid = _hex16("device:POGO_PIN_R75_3S")
    fp_uuid = _hex16("footprint:POGO_R75_1.3MM")
    board_uuid = _hex16(f"board:{fname}")
    pcb_uuid = _hex16(f"pcb:{fname}")
    now_ms = int(time.time() * 1000)
    drill_mil = round(pogo_drill_mm * MM_TO_MIL, 2)
    pad_mil = round(pogo_pad_mm * MM_TO_MIL, 2)

    ticket = 30000

    def rec(rtype: str, rid: Optional[str], body: Dict[str, Any]) -> str:
        nonlocal ticket
        ticket += 1
        if rtype == "DOCHEAD":
            hdr: Dict[str, Any] = {"type": "DOCHEAD", "ticket": ticket}
        else:
            hdr = {"type": rtype, "ticket": ticket, "id": rid}
        return f"{json.dumps(hdr, ensure_ascii=False, separators=(',', ':'))}||{json.dumps(body, ensure_ascii=False, separators=(',', ':'))}|"

    def make_attr(parent_id: str, local_suffix: str, key: str, value: str, x: Optional[float] = None, y: Optional[float] = None, visible: bool = False, z: int = 1) -> str:
        return rec("ATTR", f"{parent_id}{local_suffix}", {
            "partitionId": "", "groupID": 0, "parentId": parent_id, "layerId": 3,
            "x": x, "y": y, "key": key, "value": value,
            "keyVisible": False, "valueVisible": visible,
            "fontFamily": "default", "fontSize": 40, "strokeWidth": 6,
            "bold": 0, "italic": 0, "origin": "LEFT_BOTTOM", "angle": 0,
            "reverse": False, "expansion": 0, "mirror": False, "locked": False,
            "zIndex": z, "specialColor": None,
        })

    epcb_lines: List[str] = [
        # DEVICE 文档块
        rec("DOCHEAD", None, {"docType": "DEVICE", "client": "000aca670fe0b55c", "uuid": dev_uuid, "updateTime": now_ms, "version": str(now_ms), "editVersion": "4.1.78", "user": {}}),
        rec("META", "META", {
            "title": "POGO_PIN_R75_3S",
            "tags": ["测试治具", "弹簧探针(Pogo-Pin)"],
            "description": f"P75/R75 针床测试探针套管（钻孔 {pogo_drill_mm} mm / 焊盘 {pogo_pad_mm} mm）",
            "source": "",
        }),
        # FOOTPRINT 文档块（严格使用 V4.1.78 holeType/padType 字段）
        rec("DOCHEAD", None, {"docType": "FOOTPRINT", "client": "000aca670fe0b55c", "uuid": fp_uuid, "updateTime": now_ms, "version": str(now_ms), "editVersion": "4.1.78", "user": {}}),
        rec("META", "META", {"title": "POGO_R75_1.3MM", "description": "", "tags": ["Pogo-Pin"], "source": ""}),
        rec("PAD", "e1", {
            "groupId": 0, "netName": "", "layerId": 12, "num": "1",
            "centerX": 0, "centerY": 0, "padAngle": 0,
            "hole": {"holeType": "ROUND", "width": drill_mil, "height": drill_mil, "cornerRadius": 0},
            "defaultPad": {"padType": "ELLIPSE", "width": pad_mil, "height": pad_mil},
            "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
            "plated": True, "padType": "NORMAL",
            "topSolderExpansion": None, "bottomSolderExpansion": None,
            "topPasteExpansion": None, "bottomPasteExpansion": None,
            "locked": False, "zIndex": 1, "connectMode": None,
            "spokeSpace": None, "spokeWidth": None, "spokeAngle": None, "padLen": 0,
        }),
        # 主 PCB 文档块（uuid 与 .eprj3 profile.pcbs 严格对齐）
        rec("DOCHEAD", None, {"docType": "PCB", "client": "000aca670fe0b55c", "uuid": pcb_uuid, "updateTime": now_ms, "version": str(now_ms), "editVersion": "4.1.78", "user": {}}),
        rec("META", "META", {"title": fname, "parent": "", "source": "", "board": board_uuid, "zIndex": None}),
    ]

    # 优先继承待测板官方板级 LAYER/RULE 样板，否则写出最小标准层定义
    boilerplate = _extract_boilerplate_records(Path(project.source_path))
    if boilerplate:
        epcb_lines.extend(boilerplate)
    else:
        for lid, lname in (
            (1, "Top Layer"),
            (2, "Bottom Layer"),
            (3, "Top Silkscreen Layer"),
            (11, "Board Outline Layer"),
            (12, "Multi-Layer"),
        ):
            epcb_lines.append(rec("LAYER", f'["LAYER",{lid}]', {"layerId": lid, "layerName": lname}))

    # 治具外框 POLY (layerId=11) + 待测板 1:1 丝印对齐参考框 (layerId=3)
    f_pts = [round(v * MM_TO_MIL, 2) for v in (fx0, fy0, fx1, fy0, fx1, fy1, fx0, fy1, fx0, fy0)]
    epcb_lines.append(rec("POLY", _hex16("outline_fixture"), {
        "partitionId": "", "groupId": 0, "netName": "", "layerId": 11, "width": 10,
        "path": [f_pts[0], f_pts[1], "L", *f_pts[2:]],
        "locked": False, "zIndex": -1, "polyType": "NORMAL",
    }))
    d_pts = [round(v * MM_TO_MIL, 2) for v in (ox0, oy0, ox1, oy0, ox1, oy1, ox0, oy1, ox0, oy0)]
    epcb_lines.append(rec("POLY", _hex16("silk_dut_outline"), {
        "partitionId": "", "groupId": 0, "netName": "", "layerId": 3, "width": 8,
        "path": [d_pts[0], d_pts[1], "L", *d_pts[2:]],
        "locked": False, "zIndex": -1, "polyType": "NORMAL",
    }))

    # 定位孔 / 导柱孔（非金属化独立孔，严禁绑定电气网络，完整 V4.1.78 PAD 结构）
    for mh_name, mx, my, dia in tooling_holes:
        h_mil = round(dia * MM_TO_MIL, 2)
        epcb_lines.append(rec("PAD", _hex16(f"mh:{mh_name}:{mx}:{my}"), {
            "partitionId": "", "groupId": 0, "netName": "", "layerId": 12, "num": mh_name,
            "centerX": round(mx * MM_TO_MIL, 2), "centerY": round(my * MM_TO_MIL, 2), "padAngle": 0,
            "hole": {"holeType": "ROUND", "width": h_mil, "height": h_mil, "cornerRadius": 0},
            "defaultPad": {"padType": "ELLIPSE", "width": h_mil, "height": h_mil},
            "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
            "plated": False, "padType": "NORMAL",
            "topSolderExpansion": None, "bottomSolderExpansion": None,
            "topPasteExpansion": None, "bottomPasteExpansion": None,
            "locked": False, "zIndex": -1, "connectMode": None,
            "spokeSpace": None, "spokeWidth": None, "spokeAngle": None,
            "unusedInnerLayers": [], "padLen": 0, "propagationDelay": 0, "attrsMap": {},
        }))

    # 1:1 放置全部 Pogo-Pin 探针器件 + 网络定义 + PAD_NET
    for item in placed_probes:
        des = item["fixture_designator"]
        fnet = item["fixture_net"]
        cid = _hex16(f"pogo:{des}:{fnet}")
        x_mil = round(item["x_mm"] * MM_TO_MIL, 2)
        y_mil = round(item["y_mm"] * MM_TO_MIL, 2)

        epcb_lines.append(rec("NET", json.dumps(["NET", fnet], ensure_ascii=False), {
            "netType": None, "specialColor": None, "retLine": True,
            "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None,
        }))
        epcb_lines.append(rec("COMPONENT", cid, {
            "partitionId": "", "groupId": 0, "layerId": 1,
            "x": x_mil, "y": y_mil, "angle": 0,
            "attrs": {
                "Unique ID": "", "Reuse Block": "", "Group ID": "", "Channel ID": "",
                "DeviceName": json.dumps({"name": "POGO_PIN_R75_3S", "source": "", "uuid": dev_uuid}, ensure_ascii=False),
            },
            "locked": False, "zIndex": -1, "pinSwap": False,
            "pinSwapInfo": {f"{cid}e1": {"pinClass": "", "differentialPairClass": ""}},
            "footprintPrimitives": True,
        }))
        epcb_lines.append(make_attr(cid, "ee0", "Footprint", fp_uuid, visible=False, z=-1))
        epcb_lines.append(make_attr(cid, "e0", "Device", dev_uuid, visible=False, z=-1))
        epcb_lines.append(make_attr(cid, "e2", "Designator", des, x=x_mil + 30, y=y_mil + 30, visible=True, z=2))
        epcb_lines.append(make_attr(cid, "e1", "Name", item["dut_net"], x=x_mil + 30, y=y_mil - 50, visible=False, z=1))
        epcb_lines.append(rec("PAD_NET", json.dumps(["PAD_NET", cid, "1", "e1"], ensure_ascii=False), {
            "partitionId": "", "padNet": fnet, "padLen": None, "propagationDelay": None, "attrsMap": {},
        }))

    # 严格以 LF 写出 .epcb2 与 .eprj3 索引文件
    epcb_path = pcb_dir / f"{fname}.epcb2"
    epcb_path.write_text("\n".join(epcb_lines) + "\n", encoding="utf-8", newline="\n")

    eprj3_path = proj_dir / f"{fname}.eprj3"
    eprj3_meta = build_official_eprj3_index(
        project_name=fname,
        pcb_title=fname,
        pcb_uuid=pcb_uuid,
        board_uuid=board_uuid,
        description=f"1:1 Pogo-Pin Test Fixture generated by LCEDA-Bringup for {project.pcb_name} ({len(placed_probes)} probes)",
    )
    eprj3_path.write_text(json.dumps(eprj3_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    # 写出探针坐标表 fixture_pinmap.csv
    csv_path = proj_dir / "fixture_pinmap.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["fixture_designator", "fixture_net", "dut_net", "category", "dut_pad", "dut_layer_id", "x_mm", "y_mm"],
        )
        writer.writeheader()
        for row in placed_probes:
            writer.writerow(row)

    # 写出自动化针床测试指导文档 fixture_test_plan.md
    plan_md_path = proj_dir / "fixture_test_plan.md"
    md_lines = [
        f"# 1:1 针床测试底板工程说明（{fname}）",
        "",
        f"- **待测板（DUT）**：`{project.pcb_name}`",
        f"- **治具外框尺寸**：`{round(fx1 - fx0, 2)} × {round(fy1 - fy0, 2)} mm`（较 DUT 四周外扩 `{border_mm} mm`）",
        f"- **已布设 Pogo-Pin 探针**：`{len(placed_probes)}` 根（规格：钻孔 `{pogo_drill_mm} mm` / 焊盘 `{pogo_pad_mm} mm`，最小防碰撞中心距 `{min_pogo_pitch_mm} mm`）",
        f"- **原板 DFT 可测性评分**：`{dft['summary']['dft_score_100']} / 100`",
        "",
        "## 探针坐标对照表（1:1 顶视重合坐标）",
        "",
        "| 治具探针 | 治具网络 | 待测板网络 | 类别 | 对应待测板焊盘 | X (mm) | Y (mm) |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for row in placed_probes:
        md_lines.append(
            f"| `{row['fixture_designator']}` | `{row['fixture_net']}` | `{row['dut_net']}` | {row['category']} | `{row['dut_pad']}` | {row['x_mm']:.3f} | {row['y_mm']:.3f} |"
        )
    if skipped_collisions:
        md_lines.extend(["", "## 因探针中心距冲突跳过的网络（建议待测板改版时外引测试点）", ""])
        for sk in skipped_collisions:
            md_lines.append(f"- **`{sk['net']}`**（{sk['category']}）：{sk['reason']}")
    plan_md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8", newline="\n")

    # 4. 闭环零偏移回读自检（加载刚生成的 .eprj3 验证 parse_errors == 0 与坐标偏移 <= 0.005 mm）
    reloaded = load_project(eprj3_path)
    reloaded_pads = {p.designator: p for p in reloaded.pads if p.designator != "BOARD"}
    max_err_mm = 0.0
    for item in placed_probes:
        rp = reloaded_pads.get(item["fixture_designator"])
        if rp is None:
            max_err_mm = 999.0
            break
        err = math.hypot(rp.x_mm - item["x_mm"], rp.y_mm - item["y_mm"])
        if err > max_err_mm:
            max_err_mm = err

    return {
        "fixture_dir": str(proj_dir),
        "eprj3_path": str(eprj3_path),
        "epcb2_path": str(epcb_path),
        "pinmap_csv_path": str(csv_path),
        "test_plan_md_path": str(plan_md_path),
        "probe_count": len(placed_probes),
        "tooling_hole_count": len(tooling_holes),
        "skipped_collisions": skipped_collisions,
        "dft_score_100": dft["summary"]["dft_score_100"],
        "roundtrip_verification": {
            "parse_errors": reloaded.parse_errors,
            "reloaded_components": len(reloaded.components),
            "max_coordinate_error_mm": round(max_err_mm, 5),
            "zero_offset_verified": reloaded.parse_errors == 0 and len(reloaded.components) == len(placed_probes) and max_err_mm <= 0.005,
        },
        "probes": placed_probes,
    }
