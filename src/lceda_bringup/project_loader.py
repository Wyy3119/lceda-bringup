"""零依赖嘉立创 EDA 专业版工程加载器（支持 .eprj3 目录、.epcb2/.epru 文件及 .epro2 归档）。

亮点特性：
1. 完整解析 DOCHEAD(DEVICE) 器件目录与 COMPONENT.attrs.DeviceName，还原真实芯片型号与角色标签（LDO/DC-DC/保险丝/MLCC/连接器）；
2. 自动解码立创/国巨常见贴片电阻料号（如 0603WAF5101T5E → 5.1 kΩ，0603WAF4701T5E → 4.7 kΩ）；
3. 精确将封装局部焊盘换算为全局 mm 坐标（兼容顶层、底层 Y 镜像旋转、多层通孔与非金属化孔）。
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .models import (
    BoardOutline,
    BoardProject,
    Component,
    CopperRegion,
    DeviceSpec,
    Pad,
    TraceSegment,
    Via,
)

MIL_TO_MM = 0.0254
TEN_MIL_TO_MM = 0.254  # POURED.pourFill[*].path 单位为 10 mil = 0.254 mm
_PCB_SUFFIXES = (".epcb2", ".epru", ".epcb")


def decode_resistance_ohm(text: str) -> Optional[float]:
    """从阻值写法（4.7K / 120R / 4K7）或贴片料号（0603WAF5101T5E）解析电阻值（单位 Ω）。"""
    if not text:
        return None
    s = str(text).strip().upper()
    s = re.sub(r"([KMR])\s*(?:Ω|OHMS?)", r"\1", s)
    s = s.replace("OHMS", "R").replace("OHM", "R").replace("Ω", "R")

    # 1. 标准数值+单位：4.7K, 5.1K, 120R, 10M, 0R
    m = re.search(r"(?<![A-Z0-9])(\d+(?:\.\d+)?)\s*([KMR])(?![A-Z0-9])", s)
    if m:
        val, unit = float(m.group(1)), m.group(2)
        return val * (1_000.0 if unit == "K" else 1_000_000.0 if unit == "M" else 1.0)

    # 2. 欧洲小数记法：4K7, 5K1, 2R2（排除 5.1K5% 这类小数+公差误匹配）
    m2 = re.search(r"(?<![A-Z0-9.])(\d+)([KMR])(\d+)(?![A-Z0-9])", s)
    if m2:
        val = float(f"{m2.group(1)}.{m2.group(3)}")
        unit = m2.group(2)
        return val * (1_000.0 if unit == "K" else 1_000_000.0 if unit == "M" else 1.0)

    # 3. 常见贴片电阻料号（如 0603WAF5101T5E / 0402WGF4701TCE / RC0603FR-0710KL / AC0603DR-07470RL）
    m_yageo = re.search(r"(?:RC|AC|CR)\d{4}[A-Z]{2}-\d{2}(\d+(?:\.\d+)?)([KMR])(\d*)[A-Z]?$", s)
    if m_yageo:
        head, unit, tail = m_yageo.group(1), m_yageo.group(2), m_yageo.group(3)
        val = float(f"{head}.{tail}") if tail else float(head)
        return val * (1_000.0 if unit == "K" else 1_000_000.0 if unit == "M" else 1.0)
    m_rmc = re.search(r"RMC\d{4}(\d+(?:\.\d+)?)([KMR])", s)
    if m_rmc:
        val, unit = float(m_rmc.group(1)), m_rmc.group(2)
        return val * (1_000.0 if unit == "K" else 1_000_000.0 if unit == "M" else 1.0)
    m_eia4 = re.search(r"(?:WAF|WGF|WAJ|WGJ|W8F|W4F|F)(\d{3})(\d)(?:[A-Z]|$)", s)
    if m_eia4:
        sig, exp = int(m_eia4.group(1)), int(m_eia4.group(2))
        if exp <= 6:
            return float(sig * (10 ** exp))
    m_eiar = re.search(r"(?:WAF|WGF|WAJ|WGJ)(\d+)R(\d+)", s)
    if m_eiar:
        return float(f"{m_eiar.group(1)}.{m_eiar.group(2)}")
    m_eia3 = re.search(r"(?:WAF|WGF|WAJ|WGJ)(\d{2})(\d)(?:[A-Z]|$)", s)
    if m_eia3:
        sig, exp = int(m_eia3.group(1)), int(m_eia3.group(2))
        if exp <= 6:
            return float(sig * (10 ** exp))
    return None


def classify_component_role(
    designator: str,
    part_number: str,
    footprint_name: str,
    tags: List[str],
) -> str:
    """综合位号前缀、型号关键词与 DEVICE 分类标签判定器件硬件角色。"""
    des = designator.upper().strip()
    joined = " ".join([part_number, footprint_name] + tags).upper()

    if re.match(r"^TP\d+", des) or "TESTPOINT" in joined or "测试点" in joined:
        return "testpoint"
    if any(k in joined for k in ("稳压", "LDO", "DC-DC", "BUCK", "BOOST", "AMS1117", "SY808", "TPS54", "LM2596", "MP1584", "ME6211", "充电", "TP4056", "IP5306")):
        return "regulator"
    if any(k in joined for k in ("TVS", "ESD", "保险丝", "FUSE", "压敏", "浪涌")) or re.match(r"^(F|FB|TVS|ESD|D_ESD)\d+", des):
        return "protection"
    if re.match(r"^(Y|X|XTAL)\d+", des) or any(k in joined for k in ("晶振", "CRYSTAL", "OSC")):
        return "crystal"
    if re.match(r"^LED\d+", des) or "发光二极管" in joined or "LED" in tags:
        return "led"
    if re.match(r"^(R|RN)\d+", des) or "电阻" in joined or "RESISTOR" in joined:
        return "resistor"
    if re.match(r"^C\d+", des) or "电容" in joined or "CAPACITOR" in joined or "MLCC" in joined:
        return "capacitor"
    if re.match(r"^L\d+", des) or "电感" in joined or "INDUCTOR" in joined or "磁珠" in joined or "FERRITE BEAD" in joined:
        return "inductor"
    if re.match(r"^(U|IC)\d+", des) or any(k in joined for k in ("电源芯片", "驱动IC", "接口芯片", "单片机", "MCU", "GATE DRIVER")):
        return "ic"
    if re.match(r"^(J|P|CN|CON|USB|H)\d+", des) or any(k in joined for k in ("连接器", "排针", "排母", "TYPE-C", "USB", "端子", "CONNECTOR", "RECEPTACLE")):
        return "connector"
    return "other"


def _read_pcb_from_zip(zip_path: Path, pcb_name: Optional[str] = None) -> Tuple[str, List[str]]:
    """读取 ZIP 封装（.epro2/.zip 或 ZIP 容器化的 .epcb2）内的 PCB JSONL 文本行。"""
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = sorted(
            n for n in zf.namelist()
            if not n.endswith("/") and Path(n).suffix.lower() in _PCB_SUFFIXES
        )
        if not members:
            raise ValueError(f"压缩包 {zip_path} 中未找到 PCB 文件（.epcb2/.epru）")
        chosen_name = _pick_pcb_candidate(members, pcb_name, label=str(zip_path))
        lines = zf.read(chosen_name).decode("utf-8", errors="ignore").splitlines()
        return Path(chosen_name).name, lines


def _iter_pcb_source(path: Path, pcb_name: Optional[str] = None) -> Tuple[str, List[str]]:
    """统一读取 .eprj3 目录、单个 .epcb2/.epru 文件（含 ZIP 容器化 .epcb2）或 .epro2/.zip 归档内的 PCB 文本行。"""
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"找不到工程路径: {target}")

    # 情况 1：指向 .eprj3 文件或其工程根目录
    if target.is_file() and target.suffix.lower() == ".eprj3":
        target = target.parent
    if target.is_dir():
        pcb_files = sorted(
            p for p in target.rglob("*")
            if p.is_file() and p.suffix.lower() in _PCB_SUFFIXES
        )
        if not pcb_files:
            raise ValueError(f"目录 {target} 中未找到 PCB 文件（.epcb2/.epru）")
        chosen = _pick_pcb_candidate(pcb_files, pcb_name, label=str(target))
        if zipfile.is_zipfile(chosen):
            return _read_pcb_from_zip(chosen)
        return chosen.name, chosen.read_text(encoding="utf-8", errors="ignore").splitlines()

    # 情况 2：单个裸 PCB 文件（亦兼容嘉立创 V4.1 导出的 ZIP 容器化 .epcb2）
    if target.suffix.lower() in _PCB_SUFFIXES:
        if zipfile.is_zipfile(target):
            return _read_pcb_from_zip(target, pcb_name=pcb_name)
        return target.name, target.read_text(encoding="utf-8", errors="ignore").splitlines()

    # 情况 3：.epro2 / .zip 归档包
    if zipfile.is_zipfile(target):
        return _read_pcb_from_zip(target, pcb_name=pcb_name)

    raise ValueError(f"不支持的工程文件格式: {target}")


def _pick_pcb_candidate(candidates: List[Any], pcb_name: Optional[str], label: str) -> Any:
    if pcb_name:
        for item in candidates:
            name = item.name if isinstance(item, Path) else str(item)
            if name == pcb_name or Path(name).name == pcb_name:
                return item
        raise ValueError(f"在 {label} 中未找到指定 PCB '{pcb_name}'")
    if len(candidates) > 1:
        names = [c.name if isinstance(c, Path) else str(c) for c in candidates]
        raise ValueError(f"{label} 包含多个 PCB 文件 {names}，请使用 --pcb 指定目标文件名")
    return candidates[0]


def _extract_poly_bounds_mm(path_arr: Any) -> Optional[Tuple[float, float, float, float]]:
    """提取板框 POLY path（支持折线与 ['R', x0, y0, w, h, rot, r] 矩形）的 mm 包围盒。"""
    if not isinstance(path_arr, list) or not path_arr:
        return None
    if isinstance(path_arr[0], str) and path_arr[0].upper() == "R" and len(path_arr) >= 5:
        x0, y0, w, h = (float(path_arr[i]) * MIL_TO_MM for i in (1, 2, 3, 4))
        return (min(x0, x0 + w), min(y0, y0 - h), max(x0, x0 + w), max(y0, y0 - h))
    if isinstance(path_arr[0], str) and path_arr[0].upper() == "CIRCLE" and len(path_arr) >= 4:
        cx, cy, r = (float(path_arr[i]) * MIL_TO_MM for i in (1, 2, 3))
        r = abs(r)
        return (cx - r, cy - r, cx + r, cy + r)

    xs: List[float] = []
    ys: List[float] = []
    i = 0
    while i < len(path_arr):
        tok = path_arr[i]
        if isinstance(tok, (int, float)) and i + 1 < len(path_arr) and isinstance(path_arr[i + 1], (int, float)):
            xs.append(float(tok) * MIL_TO_MM)
            ys.append(float(path_arr[i + 1]) * MIL_TO_MM)
            i += 2
        elif isinstance(tok, str) and tok.upper() == "ARC":
            i += 4
        else:
            i += 1
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _flatten_arc_points(
    sx: float,
    sy: float,
    ex: float,
    ey: float,
    angle_deg: float,
    max_step_deg: float = 20.0,
) -> List[Tuple[float, float]]:
    """根据起终点与圆心角（度）采样圆弧离散点（不含起点、含终点）。"""
    if abs(angle_deg) < 1e-3 or abs(angle_deg) >= 359.9:
        return [(ex, ey)]
    dx, dy = ex - sx, ey - sy
    chord = math.hypot(dx, dy)
    if chord < 1e-6:
        return [(ex, ey)]
    rad = math.radians(angle_deg)
    sin_half = math.sin(rad / 2.0)
    if abs(sin_half) < 1e-6:
        return [(ex, ey)]
    # 有向弦中点偏移求解圆心：与 EasyEDA/SVG ARC 角度方向一致
    half_chord = chord / 2.0
    offset = half_chord / math.tan(rad / 2.0)
    nx, ny = -dy / chord, dx / chord
    cx = (sx + ex) / 2.0 + nx * offset
    cy = (sy + ey) / 2.0 + ny * offset
    radius = math.hypot(sx - cx, sy - cy)
    start_ang = math.atan2(sy - cy, sx - cx)
    steps = max(2, min(16, int(math.ceil(abs(angle_deg) / max_step_deg))))
    pts: List[Tuple[float, float]] = []
    for k in range(1, steps):
        a = start_ang + rad * (k / steps)
        pts.append((cx + radius * math.cos(a), cy + radius * math.sin(a)))
    pts.append((ex, ey))
    return pts


def _parse_single_ring_mm(path_arr: Any, scale: float) -> List[Tuple[float, float]]:
    """解析单条 EasyEDA path（支持 R / CIRCLE / L / ARC）为全局 mm 顶点环。"""
    if not isinstance(path_arr, list) or not path_arr:
        return []
    first = path_arr[0]
    if isinstance(first, str) and first.upper() == "R" and len(path_arr) >= 5:
        x0, y0, w, h = (float(path_arr[i]) * scale for i in (1, 2, 3, 4))
        x1, y1 = x0 + w, y0 - h
        lx, rx = min(x0, x1), max(x0, x1)
        by, ty = min(y0, y1), max(y0, y1)
        return [(lx, by), (rx, by), (rx, ty), (lx, ty)]
    if isinstance(first, str) and first.upper() == "CIRCLE" and len(path_arr) >= 4:
        cx, cy, r = (float(path_arr[i]) * scale for i in (1, 2, 3))
        r = abs(r)
        return [(cx + r * math.cos(2 * math.pi * k / 16), cy + r * math.sin(2 * math.pi * k / 16)) for k in range(16)]

    pts: List[Tuple[float, float]] = []
    i = 0
    n = len(path_arr)
    while i < n:
        tok = path_arr[i]
        if isinstance(tok, (int, float)) and i + 1 < n and isinstance(path_arr[i + 1], (int, float)):
            pts.append((float(tok) * scale, float(path_arr[i + 1]) * scale))
            i += 2
        elif isinstance(tok, str) and tok.upper() == "ARC" and i + 3 < n:
            try:
                ang = float(path_arr[i + 1])
                ex = float(path_arr[i + 2]) * scale
                ey = float(path_arr[i + 3]) * scale
                if pts:
                    pts.extend(_flatten_arc_points(pts[-1][0], pts[-1][1], ex, ey, ang, max_step_deg=35.0))
                else:
                    pts.append((ex, ey))
            except (TypeError, ValueError):
                pass
            i += 4
        else:
            i += 1
    return pts


def _parse_path_rings_mm(path_obj: Any, scale: float) -> List[List[Tuple[float, float]]]:
    """解析可能为单环或嵌套多环（外框+孔洞）的 EasyEDA path 结构。"""
    if not isinstance(path_obj, list) or not path_obj:
        return []
    if isinstance(path_obj[0], list):
        rings: List[List[Tuple[float, float]]] = []
        for sub in path_obj:
            r = _parse_single_ring_mm(sub, scale)
            if len(r) >= 3:
                rings.append(r)
        return rings
    r = _parse_single_ring_mm(path_obj, scale)
    return [r] if len(r) >= 3 else []


def _rings_bbox(rings: List[List[Tuple[float, float]]]) -> Optional[Tuple[float, float, float, float]]:
    xs = [pt[0] for ring in rings for pt in ring]
    ys = [pt[1] for ring in rings for pt in ring]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _local_to_global_mm(
    lx_mil: float,
    ly_mil: float,
    cx_mil: float,
    cy_mil: float,
    angle_deg: float,
    is_bottom: bool,
) -> Tuple[float, float]:
    """将封装局部坐标（mil）换算至 PCB 全局坐标（mm）；底层先做局部 Y 镜像再逆时针旋转。"""
    px = lx_mil
    py = -ly_mil if is_bottom else ly_mil
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    gx = cx_mil + (px * ca - py * sa)
    gy = cy_mil + (px * sa + py * ca)
    return (gx * MIL_TO_MM, gy * MIL_TO_MM)


def load_project(path: Path | str, pcb_name: Optional[str] = None) -> BoardProject:
    """解析嘉立创 .eprj3 / .epcb2 / .epru / .epro2 工程为结构化 BoardProject。"""
    source_path = Path(path)
    resolved_pcb_name, raw_lines = _iter_pcb_source(source_path, pcb_name=pcb_name)

    # 按 DOCHEAD 将流拆分为独立文档，并按 (type, id) 保留最新 ticket
    docs: List[Tuple[Dict[str, Any], Dict[Tuple[str, str], Tuple[int, Any]]]] = []
    cur_head: Optional[Dict[str, Any]] = None
    cur_recs: Dict[Tuple[str, str], Tuple[int, Any]] = {}
    parse_errors = 0

    for line in raw_lines:
        s = line.strip()
        if not s or "||" not in s:
            continue
        h_part, b_part = s.split("||", 1)
        if b_part.endswith("|"):
            b_part = b_part[:-1]
        try:
            header = json.loads(h_part)
            body = json.loads(b_part) if b_part else None
        except json.JSONDecodeError:
            parse_errors += 1
            continue

        rtype = str(header.get("type", ""))
        if rtype == "DOCHEAD":
            if cur_head is not None:
                docs.append((cur_head, cur_recs))
            cur_head = body if isinstance(body, dict) else {}
            cur_recs = {}
            continue

        if cur_head is None:
            # 容错：无前置 DOCHEAD 时视作主 PCB 文档
            cur_head = {"docType": "PCB"}
            cur_recs = {}

        rid = str(header.get("id", rtype))
        tk = int(header.get("ticket", 0) or 0)
        key = (rtype, rid)
        if key not in cur_recs or tk >= cur_recs[key][0]:
            cur_recs[key] = (tk, body)

    if cur_head is not None:
        docs.append((cur_head, cur_recs))

    # 1. 提取 DEVICE 元数据（同时按 uuid 与 title 建索引，支持 Component → Device → Footprint 二级解析）与 FOOTPRINT 局部焊盘定义
    devices_by_uuid: Dict[str, DeviceSpec] = {}
    devices_by_title: Dict[str, DeviceSpec] = {}
    footprints: Dict[str, Dict[str, Any]] = {}
    pcb_recs: Dict[Tuple[str, str], Any] = {}

    for head, recs in docs:
        dtype = str(head.get("docType", "")).upper()
        active = {k: v[1] for k, v in recs.items() if v[1] not in (None, "")}
        if dtype == "DEVICE":
            meta = active.get(("META", "META"))
            dev_uuid = str(head.get("uuid", "")).strip()
            if isinstance(meta, dict):
                meta_attrs = meta.get("attributes") if isinstance(meta.get("attributes"), dict) else {}
                title = str(meta.get("title", "")).strip()
                desc = str(meta.get("description") or meta_attrs.get("Description") or "").strip()
                spec = DeviceSpec(
                    uuid=dev_uuid,
                    title=title,
                    tags=[str(x) for x in meta.get("tags", []) if x],
                    description=desc,
                    footprint_uuid=str(meta_attrs.get("Footprint", "") or "").strip(),
                    manufacturer_part=str(meta_attrs.get("Manufacturer Part", "") or "").strip(),
                    value=str(meta_attrs.get("Value", "") or "").strip(),
                )
                if dev_uuid:
                    devices_by_uuid[dev_uuid] = spec
                if title:
                    devices_by_title[title] = spec
        elif dtype == "FOOTPRINT":
            fp_uuid = str(head.get("uuid", ""))
            meta = active.get(("META", "META"))
            fp_title = str(meta.get("title", "")) if isinstance(meta, dict) else ""
            fp_pads: List[Dict[str, Any]] = []
            for (rt, _), rec in active.items():
                if rt == "PAD" and isinstance(rec, dict):
                    fp_pads.append(rec)
            if fp_uuid:
                footprints[fp_uuid] = {"title": fp_title, "pads": fp_pads}
        elif dtype == "PCB":
            pcb_recs = active

    # 2. 从主 PCB 文档提取层、板框、器件属性、焊盘、走线与过孔
    layers: Dict[int, str] = {}
    layer_phys_rows: List[Tuple[int, int, float, float]] = []  # (z_index, layer_id, thickness_mil, permittivity)
    outline_bounds: List[Tuple[float, float, float, float]] = []
    outline_is_circle = False
    comp_raw: Dict[str, Dict[str, Any]] = {}
    comp_attrs: Dict[str, Dict[str, str]] = defaultdict(dict)
    pad_net_overrides: Dict[Tuple[str, str], str] = {}
    standalone_pads: List[Pad] = []
    traces: List[TraceSegment] = []
    vias: List[Via] = []
    raw_pours: Dict[str, Tuple[str, int, Any]] = {}
    raw_poured: List[Tuple[str, Any]] = []
    copper_regions: List[CopperRegion] = []

    for (rt, rid), rec in pcb_recs.items():
        if not isinstance(rec, dict):
            continue
        if rt == "LAYER":
            lid = rec.get("layerId")
            if lid is None:
                m_lid = re.search(r"(\d+)", rid)
                lid = int(m_lid.group(1)) if m_lid else 0
            layers[int(lid)] = str(rec.get("layerName", f"Layer_{lid}"))
        elif rt == "LAYER_PHYS":
            m_lid = re.search(r"(\d+)", rid)
            if m_lid:
                z_idx = int(rec.get("zIndex", 0) or 0)
                thick = float(rec.get("thickness", 0.0) or 0.0)
                perm = float(rec.get("permittivity", 0.0) or 0.0)
                layer_phys_rows.append((z_idx, int(m_lid.group(1)), thick, perm))
        elif rt == "POLY" and int(rec.get("layerId", 0)) == 11:
            p_arr = rec.get("path")
            if isinstance(p_arr, list) and p_arr and isinstance(p_arr[0], str) and p_arr[0].upper() == "CIRCLE":
                outline_is_circle = True
            b = _extract_poly_bounds_mm(p_arr)
            if b:
                outline_bounds.append(b)
        elif rt == "COMPONENT":
            comp_raw[rid] = rec
        elif rt == "ATTR":
            pid = str(rec.get("parentId", ""))
            k = str(rec.get("key", ""))
            v = str(rec.get("value", "") or "")
            if pid and k:
                comp_attrs[pid][k] = v
        elif rt == "PAD_NET":
            # 嘉立创专业版 PAD_NET 的 id 为 JSON 数组 ["PAD_NET", comp_id, pad_num, fp_pad_id]，网络在 padNet 中
            cid = str(rec.get("componentId", ""))
            pnum = str(rec.get("padNumber", rec.get("num", "")))
            fp_pad_id = ""
            if not cid and rid.startswith("["):
                try:
                    id_arr = json.loads(rid)
                    if isinstance(id_arr, list) and len(id_arr) >= 3:
                        cid = str(id_arr[1])
                        pnum = str(id_arr[2])
                        if len(id_arr) >= 4:
                            fp_pad_id = str(id_arr[3])
                except json.JSONDecodeError:
                    pass
            net = str(rec.get("padNet") or rec.get("netName") or "")
            if cid and pnum and net:
                pad_net_overrides[(cid, pnum)] = net
                if fp_pad_id:
                    pad_net_overrides[(cid, fp_pad_id)] = net
        elif rt == "LINE":
            sx = float(rec.get("startX", 0.0)) * MIL_TO_MM
            sy = float(rec.get("startY", 0.0)) * MIL_TO_MM
            ex = float(rec.get("endX", 0.0)) * MIL_TO_MM
            ey = float(rec.get("endY", 0.0)) * MIL_TO_MM
            traces.append(TraceSegment(
                id=rid,
                net=str(rec.get("netName", "") or ""),
                layer_id=int(rec.get("layerId", 1)),
                start_mm=(sx, sy),
                end_mm=(ex, ey),
                width_mm=float(rec.get("width", 10.0)) * MIL_TO_MM,
            ))
        elif rt == "ARC":
            sx = float(rec.get("startX", 0.0)) * MIL_TO_MM
            sy = float(rec.get("startY", 0.0)) * MIL_TO_MM
            ex = float(rec.get("endX", 0.0)) * MIL_TO_MM
            ey = float(rec.get("endY", 0.0)) * MIL_TO_MM
            ang = float(rec.get("angle", 0.0) or 0.0)
            w_mm = float(rec.get("width", 10.0)) * MIL_TO_MM
            lid = int(rec.get("layerId", 1))
            net = str(rec.get("netName", "") or "")
            pts = [(sx, sy)] + _flatten_arc_points(sx, sy, ex, ey, ang, max_step_deg=20.0)
            for k in range(len(pts) - 1):
                traces.append(TraceSegment(
                    id=f"{rid}#{k}",
                    net=net,
                    layer_id=lid,
                    start_mm=pts[k],
                    end_mm=pts[k + 1],
                    width_mm=w_mm,
                    is_arc=True,
                ))
        elif rt == "POUR":
            raw_pours[rid] = (str(rec.get("netName", "") or ""), int(rec.get("layerId", 1)), rec.get("path"))
        elif rt == "POURED":
            parent_id = ""
            if rid.startswith("["):
                try:
                    id_arr = json.loads(rid)
                    if isinstance(id_arr, list) and len(id_arr) >= 2:
                        parent_id = str(id_arr[1])
                except json.JSONDecodeError:
                    pass
            if parent_id and isinstance(rec.get("pourFill"), list):
                raw_poured.append((parent_id, rec["pourFill"]))
        elif rt == "FILL":
            net = str(rec.get("netName", "") or "")
            lid = int(rec.get("layerId", 1))
            rings = _parse_path_rings_mm(rec.get("path"), MIL_TO_MM)
            bb = _rings_bbox(rings)
            if rings and bb:
                copper_regions.append(CopperRegion(id=rid, net=net, layer_id=lid, kind="fill", rings_mm=rings, bbox_mm=bb))
        elif rt == "REGION":
            rtype_s = str(rec.get("regionType", "") or "").upper()
            prohib = [str(x).upper() for x in (rec.get("prohibitType") or [])]
            if rtype_s == "PROHIBIT" and ("COPPER" in prohib or "ALL" in prohib or "POUR" in prohib):
                lid = int(rec.get("layerId", 1))
                rings = _parse_path_rings_mm(rec.get("path"), MIL_TO_MM)
                bb = _rings_bbox(rings)
                if rings and bb:
                    copper_regions.append(CopperRegion(id=rid, net="", layer_id=lid, kind="prohibit", rings_mm=rings, bbox_mm=bb))
        elif rt == "VIA":
            vias.append(Via(
                id=rid,
                net=str(rec.get("netName", "") or ""),
                x_mm=float(rec.get("centerX", 0.0)) * MIL_TO_MM,
                y_mm=float(rec.get("centerY", 0.0)) * MIL_TO_MM,
                hole_mm=float(rec.get("holeDiameter", 12.0)) * MIL_TO_MM,
                diameter_mm=float(rec.get("viaDiameter", 24.0)) * MIL_TO_MM,
            ))
        elif rt == "PAD":
            # PCB 顶层独立焊盘（如安装孔、测试焊盘）
            hole_info = rec.get("hole") if isinstance(rec.get("hole"), dict) else {}
            dp = rec.get("defaultPad") if isinstance(rec.get("defaultPad"), dict) else {}
            hole_w = float(hole_info.get("width", 0.0) or 0.0) * MIL_TO_MM
            pw = float(dp.get("width", hole_info.get("width", 0.0)) or 0.0) * MIL_TO_MM
            ph = float(dp.get("height", hole_info.get("height", 0.0)) or 0.0) * MIL_TO_MM
            standalone_pads.append(Pad(
                designator="BOARD",
                pad_num=str(rec.get("num", rid)),
                net=str(rec.get("netName", "") or ""),
                layer_id=int(rec.get("layerId", 12)),
                x_mm=float(rec.get("centerX", 0.0)) * MIL_TO_MM,
                y_mm=float(rec.get("centerY", 0.0)) * MIL_TO_MM,
                width_mm=pw,
                height_mm=ph,
                hole_mm=hole_w,
                plated=bool(rec.get("plated", True)),
            ))

    # 3. 组装元器件与封装全局焊盘
    components: List[Component] = []
    all_pads: List[Pad] = list(standalone_pads)

    for cid, c in comp_raw.items():
        attrs = comp_attrs.get(cid, {})
        inline_attrs = c.get("attrs") if isinstance(c.get("attrs"), dict) else {}

        designator = (
            attrs.get("Designator")
            or str(inline_attrs.get("Designator", "") or "")
            or str(c.get("designator", "") or cid[:8])
        ).strip()

        # 解析器件型号与 Device UUID（支持 attrs.DeviceName JSON 字符串、ATTR.Device 与 Name 字段）
        part_number = ""
        dev_uuid_from_name = ""
        raw_dev = inline_attrs.get("DeviceName") or attrs.get("DeviceName") or ""
        if isinstance(raw_dev, str) and raw_dev.strip().startswith("{"):
            try:
                dev_json = json.loads(raw_dev)
                part_number = str(dev_json.get("name", "")).strip()
                dev_uuid_from_name = str(dev_json.get("uuid", "")).strip()
            except json.JSONDecodeError:
                part_number = ""
        elif isinstance(raw_dev, str):
            part_number = raw_dev.strip()

        dev_uuid = (attrs.get("Device") or str(inline_attrs.get("Device", "") or "") or dev_uuid_from_name).strip()
        dev_spec = devices_by_uuid.get(dev_uuid) or devices_by_title.get(part_number)

        if not part_number and dev_spec:
            part_number = dev_spec.manufacturer_part or dev_spec.title

        raw_name = attrs.get("Name", "") or str(inline_attrs.get("Name", "") or "")
        value = "" if raw_name.startswith("={") else raw_name.strip()
        if not value:
            val_attr = attrs.get("Value", "") or str(inline_attrs.get("Value", "") or "")
            value = "" if val_attr.startswith("={") else val_attr.strip()
        if not value and dev_spec and dev_spec.value:
            value = dev_spec.value

        tags = list(dev_spec.tags) if dev_spec else []
        fp_uuid = (
            attrs.get("Footprint")
            or str(inline_attrs.get("Footprint", "") or c.get("footprint", "") or "")
            or (dev_spec.footprint_uuid if dev_spec else "")
        ).strip()
        fp_entry = footprints.get(fp_uuid, {})
        fp_title = str(fp_entry.get("title", ""))

        # 仅用器件分类标签（tags）判定角色，避免规格描述中的“导通电阻/直流电阻”误将 MOS/开关IC/磁珠判为 resistor
        role = classify_component_role(designator, part_number or value, fp_title, tags)
        ohm = decode_resistance_ohm(value) or decode_resistance_ohm(part_number) if role == "resistor" else None

        cx_mil = float(c.get("x", 0.0))
        cy_mil = float(c.get("y", 0.0))
        angle_deg = float(c.get("angle", 0.0) or 0.0)
        layer_id = int(c.get("layerId", 1))
        is_bottom = (layer_id == 2)

        components.append(Component(
            id=cid,
            designator=designator,
            value=value,
            part_number=part_number,
            footprint_name=fp_title,
            role=role,
            tags=tags,
            layer_id=layer_id,
            x_mm=cx_mil * MIL_TO_MM,
            y_mm=cy_mil * MIL_TO_MM,
            angle_deg=angle_deg,
            ohm=ohm,
        ))

        # 焊盘网络映射（不同版本存储在 c["netMap"] 或 c["padNet"] 或 PAD_NET 记录中）
        net_map: Dict[str, str] = {}
        for map_key in ("netMap", "padNet", "pinNet"):
            raw_map = c.get(map_key)
            if isinstance(raw_map, dict):
                for pk, nv in raw_map.items():
                    if nv:
                        net_map[str(pk)] = str(nv)
        # 兼容 attrs 中 "PadNet" 或直接嵌入 pads 的情况
        for pk, nv in pad_net_overrides.items():
            if pk[0] == cid and nv:
                net_map[pk[1]] = nv

        for fp_pad in fp_entry.get("pads", []):
            pnum = str(fp_pad.get("num", ""))
            lx = float(fp_pad.get("centerX", 0.0))
            ly = float(fp_pad.get("centerY", 0.0))
            gx_mm, gy_mm = _local_to_global_mm(lx, ly, cx_mil, cy_mil, angle_deg, is_bottom)

            pad_lid = int(fp_pad.get("layerId", 1))
            if pad_lid == 1 and is_bottom:
                eff_lid = 2
            elif pad_lid == 2 and is_bottom:
                eff_lid = 1
            else:
                eff_lid = pad_lid

            hole_info = fp_pad.get("hole") if isinstance(fp_pad.get("hole"), dict) else {}
            dp = fp_pad.get("defaultPad") if isinstance(fp_pad.get("defaultPad"), dict) else {}
            hole_mm = float(hole_info.get("width", 0.0) or 0.0) * MIL_TO_MM
            pw_mm = float(dp.get("width", 0.0) or 0.0) * MIL_TO_MM
            ph_mm = float(dp.get("height", 0.0) or 0.0) * MIL_TO_MM

            net = net_map.get(pnum, str(fp_pad.get("netName", "") or ""))
            all_pads.append(Pad(
                designator=designator,
                pad_num=pnum,
                net=net,
                layer_id=eff_lid,
                x_mm=gx_mm,
                y_mm=gy_mm,
                width_mm=pw_mm,
                height_mm=ph_mm,
                hole_mm=hole_mm,
                plated=bool(fp_pad.get("plated", True)),
                angle_deg=(float(fp_pad.get("padAngle", 0.0) or 0.0) + angle_deg) % 360.0,
                component_id=cid,
            ))

    # 3.5 组装铺铜区域（优先使用 POURED 实铺铜轮廓 [10 mil]，否则回退未重铺 POUR 边界 [1 mil]）
    poured_parents = set()
    for pid, fills in raw_poured:
        meta = raw_pours.get(pid)
        if not meta:
            continue
        p_net, p_lid, _ = meta
        for f_idx, item in enumerate(fills):
            if not isinstance(item, dict) or not item.get("fill", False):
                continue
            rings = _parse_path_rings_mm(item.get("path"), TEN_MIL_TO_MM)
            bb = _rings_bbox(rings)
            if rings and bb:
                copper_regions.append(CopperRegion(
                    id=f"{pid}#{f_idx}", net=p_net, layer_id=p_lid, kind="poured", rings_mm=rings, bbox_mm=bb,
                ))
                poured_parents.add(pid)
    for pid, (p_net, p_lid, p_path) in raw_pours.items():
        if pid in poured_parents:
            continue
        rings = _parse_path_rings_mm(p_path, MIL_TO_MM)
        bb = _rings_bbox(rings)
        if rings and bb:
            copper_regions.append(CopperRegion(id=pid, net=p_net, layer_id=p_lid, kind="pour", rings_mm=rings, bbox_mm=bb))

    # 3.55 统一大小写网络名（兼容嘉立创 V4.1.140+ 中 PAD_NET 保留混合大小写而 LINE/VIA 存全大写的情况）
    canonical_nets: Dict[str, str] = {}
    for p in all_pads:
        if p.net:
            canonical_nets.setdefault(p.net.upper(), p.net)
    for t in traces:
        if t.net:
            canonical_nets.setdefault(t.net.upper(), t.net)
    for v in vias:
        if v.net:
            canonical_nets.setdefault(v.net.upper(), v.net)
    for r in copper_regions:
        if r.net:
            canonical_nets.setdefault(r.net.upper(), r.net)
    if canonical_nets:
        for p in all_pads:
            if p.net:
                p.net = canonical_nets[p.net.upper()]
        for t in traces:
            if t.net:
                t.net = canonical_nets[t.net.upper()]
        for v in vias:
            if v.net:
                v.net = canonical_nets[v.net.upper()]
        for r in copper_regions:
            if r.net:
                r.net = canonical_nets[r.net.upper()]

    # 3.6 解析物理叠层顺序（zIndex >= 1000 且对应铜箔层 ID）与真实介质配置标志
    stackup_order = [
        lid for _, lid, _, _ in sorted(
            (row for row in layer_phys_rows if row[0] >= 1000 and (row[1] in (1, 2) or 15 <= row[1] <= 46)),
            key=lambda x: x[0],
        )
    ]
    dielectric_configured = any(
        row[0] >= 1000 and row[1] >= 300 and row[2] > 0.0 and row[3] > 0.0
        for row in layer_phys_rows
    )

    # 4. 汇总板框
    outline: Optional[BoardOutline] = None
    if outline_bounds:
        outline = BoardOutline(
            min_x_mm=min(b[0] for b in outline_bounds),
            min_y_mm=min(b[1] for b in outline_bounds),
            max_x_mm=max(b[2] for b in outline_bounds),
            max_y_mm=max(b[3] for b in outline_bounds),
        )

    return BoardProject(
        source_path=str(source_path),
        pcb_name=resolved_pcb_name,
        layers=layers,
        outline=outline,
        components=components,
        pads=all_pads,
        traces=traces,
        vias=vias,
        copper_regions=copper_regions,
        stackup_order=stackup_order,
        dielectric_configured=dielectric_configured,
        outline_is_circle=outline_is_circle and len(outline_bounds) == 1,
        parse_errors=parse_errors,
    )
