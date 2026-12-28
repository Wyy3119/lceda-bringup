"""生成 3 套 100% 原创、符合嘉立创 V4.1.78 官方规范的公开 `.eprj3` 演示工程（位于 cases/）。

运行方式（仓库根目录）：
    PYTHONPATH=src python scripts/build_public_cases.py

生成内容：
1. cases/01_stm32_sensor_node/      — 健康标杆 STM32 传感器控制板（0 P0 / 0 P1，完整两级电源树 + 独立 CC + I2C 上拉 + 专用测试点）
2. cases/02_esp32_typec_pitfalls/   — 典型翻车排错板（埋入 4 类 DRC 漏检隐患：CC 共用 P0 / I2C 缺上拉 / BOOT0 悬空 / 非金属孔绑地）
3. cases/03_industrial_can_rs485/   — 工业 CAN/RS485/USB 控制板（120Ω CAN 正常、RS485 缺端接、USB 差分偏斜+过孔不对称 + 针床演示）
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup.drc_runner import build_official_eprj3_index

MM_TO_MIL = 1.0 / 0.0254


def _h16(seed: str) -> str:
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


class Eprj3Builder:
    """严格遵循嘉立创 EDA 专业版 V4.1.78 格式规范的轻量 .eprj3 构造器。"""

    def __init__(self, project_name: str, description: str, width_mm: float, height_mm: float):
        self.project_name = project_name
        self.description = description
        self.width_mm = width_mm
        self.height_mm = height_mm
        self.board_uuid = _h16(f"board:{project_name}")
        self.pcb_uuid = _h16(f"pcb:{project_name}")
        self.now_ms = 1797600000000
        self.ticket = 100
        self.devices: List[Dict[str, Any]] = []
        self.footprints: List[Dict[str, Any]] = []
        self.pcb_records: List[str] = []
        self.nets: set[str] = set()
        self.extra_layers: List[Tuple[int, str, str]] = []
        self.use_4layer_stackup: bool = False

    def _rec(self, rtype: str, rid: Optional[str], body: Dict[str, Any]) -> str:
        self.ticket += 1
        hdr: Dict[str, Any] = {"type": rtype, "ticket": self.ticket}
        if rid is not None:
            hdr["id"] = rid
        return f"{json.dumps(hdr, ensure_ascii=False, separators=(',', ':'))}||{json.dumps(body, ensure_ascii=False, separators=(',', ':'))}|"

    def _make_attr(
        self,
        parent_id: str,
        suffix: str,
        key: str,
        value: str,
        x_mil: Optional[float] = None,
        y_mil: Optional[float] = None,
        visible: bool = False,
        z: int = 1,
    ) -> str:
        return self._rec("ATTR", f"{parent_id}{suffix}", {
            "partitionId": "", "groupID": 0, "parentId": parent_id, "layerId": 3,
            "x": x_mil, "y": y_mil, "key": key, "value": value,
            "keyVisible": False, "valueVisible": visible,
            "fontFamily": "default", "fontSize": 40, "strokeWidth": 6,
            "bold": 0, "italic": 0, "origin": "LEFT_BOTTOM", "angle": 0,
            "reverse": False, "expansion": 0, "mirror": False, "locked": False,
            "zIndex": z, "specialColor": None,
        })

    def add_footprint(self, name: str, pads: List[Tuple[str, float, float, float, float, float, int]]) -> str:
        """pads: [(num, lx_mm, ly_mm, w_mm, h_mm, hole_mm, layer_id), ...]"""
        fp_uuid = _h16(f"fp:{self.project_name}:{name}")
        lines = [
            self._rec("DOCHEAD", None, {
                "docType": "FOOTPRINT", "client": "000aca670fe0b55c", "uuid": fp_uuid,
                "updateTime": self.now_ms, "version": str(self.now_ms), "editVersion": "4.1.78", "user": {},
            }),
            self._rec("META", "META", {"title": name, "description": "", "tags": [name], "source": ""}),
        ]
        pad_ids: Dict[str, str] = {}
        for idx, (num, lx, ly, pw, ph, hole, lid) in enumerate(pads, 1):
            pid = f"e{idx}"
            pad_ids[num] = pid
            is_tht = hole > 0 or lid == 12
            lines.append(self._rec("PAD", pid, {
                "groupId": 0, "netName": "", "layerId": lid, "num": num,
                "centerX": round(lx * MM_TO_MIL, 2), "centerY": round(ly * MM_TO_MIL, 2), "padAngle": 0,
                "hole": {"holeType": "ROUND", "width": round(hole * MM_TO_MIL, 2), "height": round(hole * MM_TO_MIL, 2), "cornerRadius": 0},
                "defaultPad": {
                    "padType": "ELLIPSE" if is_tht else "RECT",
                    "width": round(pw * MM_TO_MIL, 2),
                    "height": round(ph * MM_TO_MIL, 2),
                },
                "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
                "plated": True, "padType": "NORMAL",
                "topSolderExpansion": None, "bottomSolderExpansion": None,
                "topPasteExpansion": None, "bottomPasteExpansion": None,
                "locked": False, "zIndex": idx, "connectMode": None,
                "spokeSpace": None, "spokeWidth": None, "spokeAngle": None, "padLen": 0,
            }))
        self.footprints.append({"uuid": fp_uuid, "name": name, "lines": lines, "pad_ids": pad_ids})
        return fp_uuid

    def add_device(self, title: str, tags: List[str], fp_uuid: str, description: str = "") -> str:
        dev_uuid = _h16(f"dev:{self.project_name}:{title}")
        lines = [
            self._rec("DOCHEAD", None, {
                "docType": "DEVICE", "client": "000aca670fe0b55c", "uuid": dev_uuid,
                "updateTime": self.now_ms, "version": str(self.now_ms), "editVersion": "4.1.78", "user": {},
            }),
            self._rec("META", "META", {
                "title": title, "tags": tags, "description": description, "source": "",
                "attributes": {"Manufacturer Part": title, "Footprint": fp_uuid, "Description": description},
            }),
        ]
        self.devices.append({"uuid": dev_uuid, "title": title, "fp_uuid": fp_uuid, "lines": lines})
        return dev_uuid

    def place_component(
        self,
        designator: str,
        dev_uuid: str,
        dev_title: str,
        fp_uuid: str,
        x_mm: float,
        y_mm: float,
        pin_nets: Dict[str, str],
        angle_deg: float = 0.0,
        layer_id: int = 1,
    ) -> None:
        cid = _h16(f"comp:{self.project_name}:{designator}")
        fp_entry = next(f for f in self.footprints if f["uuid"] == fp_uuid)
        x_mil = round(x_mm * MM_TO_MIL, 2)
        y_mil = round(y_mm * MM_TO_MIL, 2)
        pin_swap_info = {f"{cid}{pid}": {"pinClass": "", "differentialPairClass": ""} for pid in fp_entry["pad_ids"].values()}

        self.pcb_records.append(self._rec("COMPONENT", cid, {
            "partitionId": "", "groupId": 0, "layerId": layer_id,
            "x": x_mil, "y": y_mil, "angle": angle_deg,
            "attrs": {
                "Unique ID": "", "Reuse Block": "", "Group ID": "", "Channel ID": "",
                "DeviceName": json.dumps({"name": dev_title, "source": "", "uuid": dev_uuid}, ensure_ascii=False),
            },
            "locked": False, "zIndex": -1, "pinSwap": False,
            "pinSwapInfo": pin_swap_info, "footprintPrimitives": True,
        }))
        self.pcb_records.append(self._make_attr(cid, "ee0", "Footprint", fp_uuid, visible=False, z=-1))
        self.pcb_records.append(self._make_attr(cid, "e0", "Device", dev_uuid, visible=False, z=-1))
        self.pcb_records.append(self._make_attr(cid, "e2", "Designator", designator, x_mil=x_mil, y_mil=y_mil + 45, visible=True, z=2))
        self.pcb_records.append(self._make_attr(cid, "e1", "Name", dev_title, x_mil=x_mil, y_mil=y_mil - 45, visible=False, z=1))

        for pnum, net in pin_nets.items():
            if not net:
                continue
            self.nets.add(net)
            pid = fp_entry["pad_ids"][pnum]
            self.pcb_records.append(self._rec("PAD_NET", json.dumps(["PAD_NET", cid, pnum, pid], ensure_ascii=False), {
                "partitionId": "", "padNet": net, "padLen": None, "propagationDelay": None, "attrsMap": {},
            }))

    def add_mounting_hole(self, num: str, x_mm: float, y_mm: float, hole_mm: float = 3.2, plated: bool = False, net: str = "") -> None:
        if net:
            self.nets.add(net)
        h_mil = round(hole_mm * MM_TO_MIL, 2)
        pad_mil = round((hole_mm + (1.2 if plated else 0.0)) * MM_TO_MIL, 2)
        self.pcb_records.append(self._rec("PAD", _h16(f"mh:{self.project_name}:{num}"), {
            "partitionId": "", "groupId": 0, "netName": net, "layerId": 12, "num": num,
            "centerX": round(x_mm * MM_TO_MIL, 2), "centerY": round(y_mm * MM_TO_MIL, 2), "padAngle": 0,
            "hole": {"holeType": "ROUND", "width": h_mil, "height": h_mil, "cornerRadius": 0},
            "defaultPad": {"padType": "ELLIPSE", "width": pad_mil, "height": pad_mil},
            "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0,
            "plated": plated, "padType": "NORMAL",
            "topSolderExpansion": None, "bottomSolderExpansion": None,
            "topPasteExpansion": None, "bottomPasteExpansion": None,
            "locked": False, "zIndex": -1, "connectMode": None,
            "spokeSpace": None, "spokeWidth": None, "spokeAngle": None,
            "unusedInnerLayers": [], "padLen": 0, "propagationDelay": 0, "attrsMap": {},
        }))

    def add_trace(self, net: str, x1_mm: float, y1_mm: float, x2_mm: float, y2_mm: float, width_mm: float = 0.25, layer_id: int = 1) -> None:
        self.nets.add(net)
        tid = _h16(f"tr:{self.project_name}:{net}:{x1_mm}:{y1_mm}:{x2_mm}:{y2_mm}:{layer_id}:{self.ticket}")
        self.pcb_records.append(self._rec("LINE", tid, {
            "partitionId": "", "groupId": 0, "netName": net, "layerId": layer_id,
            "startX": round(x1_mm * MM_TO_MIL, 2), "startY": round(y1_mm * MM_TO_MIL, 2),
            "endX": round(x2_mm * MM_TO_MIL, 2), "endY": round(y2_mm * MM_TO_MIL, 2),
            "width": round(width_mm * MM_TO_MIL, 2), "locked": False, "zIndex": -1,
        }))

    def add_via(self, net: str, x_mm: float, y_mm: float, hole_mm: float = 0.3, dia_mm: float = 0.6) -> None:
        self.nets.add(net)
        vid = _h16(f"via:{self.project_name}:{net}:{x_mm}:{y_mm}:{self.ticket}")
        self.pcb_records.append(self._rec("VIA", vid, {
            "partitionId": "", "groupId": 0, "netName": net, "layerId": 12,
            "centerX": round(x_mm * MM_TO_MIL, 2), "centerY": round(y_mm * MM_TO_MIL, 2),
            "holeDiameter": round(hole_mm * MM_TO_MIL, 2), "viaDiameter": round(dia_mm * MM_TO_MIL, 2),
            "locked": False, "zIndex": -1,
        }))

    def add_pour_rect(self, net: str, layer_id: int, x0_mm: float, y0_mm: float, x1_mm: float, y1_mm: float) -> None:
        if net:
            self.nets.add(net)
        pid = _h16(f"pour:{self.project_name}:{net}:{layer_id}:{x0_mm}:{y0_mm}:{self.ticket}")
        x0, y0 = round(x0_mm * MM_TO_MIL, 2), round(y0_mm * MM_TO_MIL, 2)
        x1, y1 = round(x1_mm * MM_TO_MIL, 2), round(y1_mm * MM_TO_MIL, 2)
        self.pcb_records.append(self._rec("POUR", pid, {
            "partitionId": "", "groupId": 0, "netName": net, "layerId": layer_id, "width": 0.2,
            "name": f"POUR_{self.ticket}", "order": 0,
            "path": [[x0, y0, "L", x1, y0, x1, y1, x0, y1, x0, y0]],
            "pourType": {"pourType": "SOLID", "fineness": 8}, "keepIsland": False, "locked": False, "zIndex": -1,
        }))

    def write(self, target_dir: Path) -> Path:
        pcb_dir = target_dir / "pcb"
        pcb_dir.mkdir(parents=True, exist_ok=True)

        lines: List[str] = []
        for d in self.devices:
            lines.extend(d["lines"])
        for fp in self.footprints:
            lines.extend(fp["lines"])

        lines.append(self._rec("DOCHEAD", None, {
            "docType": "PCB", "client": "000aca670fe0b55c", "uuid": self.pcb_uuid,
            "updateTime": self.now_ms, "version": str(self.now_ms), "editVersion": "4.1.78", "user": {},
        }))
        lines.append(self._rec("META", "META", {
            "title": self.project_name, "parent": "", "source": "", "board": self.board_uuid, "zIndex": None,
        }))

        layer_defs = [
            (1, "TOP", "Top Layer"),
            (2, "BOTTOM", "Bottom Layer"),
            (3, "TOP_SILKSCREEN", "Top Silkscreen Layer"),
            (4, "BOTTOM_SILKSCREEN", "Bottom Silkscreen Layer"),
            (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer"),
            (6, "BOTTOM_SOLDER_MASK", "Bottom Solder Mask Layer"),
            (11, "BOARD_OUTLINE", "Board Outline Layer"),
            (12, "MULTI", "Multi-Layer"),
        ] + list(self.extra_layers)
        for lid, ltype, lname in layer_defs:
            lines.append(self._rec("LAYER", f'["LAYER",{lid}]', {
                "layerId": lid, "layerType": ltype, "layerName": lname, "visible": True,
            }))
        if self.use_4layer_stackup:
            for z_idx, lid, thick in ((1000, 1, 1.378), (1001, 361, 4.0), (1002, 15, 0.598), (1003, 362, 42.0), (1004, 16, 0.598), (1005, 363, 4.0), (1006, 2, 1.378)):
                lines.append(self._rec("LAYER_PHYS", f'["LAYER_PHYS",{lid}]', {
                    "material": "FR4" if lid >= 300 else "COPPER", "thickness": thick,
                    "permittivity": 0, "lossTangent": 0, "isKeepIsland": True, "zIndex": z_idx,
                }))

        # 板框
        w_mil = round(self.width_mm * MM_TO_MIL, 2)
        h_mil = round(self.height_mm * MM_TO_MIL, 2)
        lines.append(self._rec("POLY", _h16(f"outline:{self.project_name}"), {
            "partitionId": "", "groupId": 0, "netName": "", "layerId": 11, "width": 10,
            "path": [0, 0, "L", w_mil, 0, w_mil, h_mil, 0, h_mil, 0, 0],
            "locked": False, "zIndex": -1, "polyType": "NORMAL",
        }))

        for net in sorted(self.nets):
            lines.append(self._rec("NET", json.dumps(["NET", net], ensure_ascii=False), {
                "netType": None, "specialColor": None, "retLine": True,
                "differentialName": None, "isPositiveNet": False, "equalLengthGroupName": None,
            }))

        lines.extend(self.pcb_records)

        epcb_path = pcb_dir / f"{self.project_name}.epcb2"
        epcb_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

        eprj_path = target_dir / f"{self.project_name}.eprj3"
        idx_obj = build_official_eprj3_index(
            project_name=self.project_name,
            pcb_title=self.project_name,
            pcb_uuid=self.pcb_uuid,
            board_uuid=self.board_uuid,
            description=self.description,
        )
        eprj_path.write_text(json.dumps(idx_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        return eprj_path


def _add_common_footprints(b: Eprj3Builder) -> Dict[str, str]:
    return {
        "R0603": b.add_footprint("R0603", [("1", -0.8, 0.0, 0.9, 0.95, 0.0, 1), ("2", 0.8, 0.0, 0.9, 0.95, 0.0, 1)]),
        "C0603": b.add_footprint("C0603", [("1", -0.8, 0.0, 0.9, 0.95, 0.0, 1), ("2", 0.8, 0.0, 0.9, 0.95, 0.0, 1)]),
        "F1206": b.add_footprint("F1206", [("1", -1.5, 0.0, 1.3, 1.7, 0.0, 1), ("2", 1.5, 0.0, 1.3, 1.7, 0.0, 1)]),
        "SOT223": b.add_footprint("SOT-223", [
            ("1", -2.3, -2.5, 1.1, 1.8, 0.0, 1),
            ("2", 0.0, -2.5, 1.1, 1.8, 0.0, 1),
            ("3", 2.3, -2.5, 1.1, 1.8, 0.0, 1),
            ("4", 0.0, 2.5, 3.2, 1.8, 0.0, 1),
        ]),
        "TYPEC6": b.add_footprint("TYPE-C-6P", [
            ("1", -2.5, 0.0, 0.9, 1.6, 0.0, 1),
            ("2", -1.0, 0.0, 0.9, 1.6, 0.0, 1),
            ("3", 0.5, 0.0, 0.9, 1.6, 0.0, 1),
            ("4", 2.0, 0.0, 0.9, 1.6, 0.0, 1),
            ("5", 3.5, 0.0, 0.9, 1.6, 0.0, 1),
            ("6", 5.0, 0.0, 0.9, 1.6, 0.0, 1),
        ]),
        "HDR4": b.add_footprint("HDR-1x4-2.54", [
            ("1", 0.0, 0.0, 1.7, 1.7, 1.0, 12),
            ("2", 2.54, 0.0, 1.7, 1.7, 1.0, 12),
            ("3", 5.08, 0.0, 1.7, 1.7, 1.0, 12),
            ("4", 7.62, 0.0, 1.7, 1.7, 1.0, 12),
        ]),
        "TP15": b.add_footprint("TP-1.5MM", [("1", 0.0, 0.0, 1.6, 1.6, 0.9, 12)]),
        "XTAL2": b.add_footprint("HC49S", [("1", -2.4, 0.0, 1.6, 1.6, 0.8, 12), ("2", 2.4, 0.0, 1.6, 1.6, 0.8, 12)]),
        "MCU8": b.add_footprint("QFP-DEMO-12P", [
            ("1", -5.0, 5.0, 0.7, 1.4, 0.0, 1), ("2", -5.0, 2.5, 0.7, 1.4, 0.0, 1),
            ("3", -5.0, 0.0, 0.7, 1.4, 0.0, 1), ("4", -5.0, -2.5, 0.7, 1.4, 0.0, 1),
            ("5", -5.0, -5.0, 0.7, 1.4, 0.0, 1), ("6", 5.0, -5.0, 0.7, 1.4, 0.0, 1),
            ("7", 5.0, -2.5, 0.7, 1.4, 0.0, 1), ("8", 5.0, 0.0, 0.7, 1.4, 0.0, 1),
            ("9", 5.0, 2.5, 0.7, 1.4, 0.0, 1), ("10", 5.0, 5.0, 0.7, 1.4, 0.0, 1),
        ]),
    }


def build_case_01(cases_root: Path) -> Path:
    """案例 1：健康标杆 STM32 传感器控制板（0 P0 / 0 P1，完整两级电源树与测试点覆盖）。"""
    b = Eprj3Builder(
        "stm32_sensor_node",
        "LCEDA-Bringup 公开演示案例 01：健康标杆 STM32 传感器控制板（完整两级电源树、独立 5.1kΩ CC、4.7kΩ I2C 上拉与专用测试点）",
        width_mm=70.0,
        height_mm=50.0,
    )
    fps = _add_common_footprints(b)
    d_typec = b.add_device("TYPE-C-6P-SMD", ["连接器", "USB Type-C"], fps["TYPEC6"])
    d_fuse = b.add_device("SMD1206P100TF", ["TVS/保险丝/板级保护", "自恢复保险丝"], fps["F1206"])
    d_ldo = b.add_device("AMS1117-3.3", ["电源管理", "线性稳压器(LDO)"], fps["SOT223"])
    d_c100n = b.add_device("CC0603KRX7R9BB104", ["电容", "贴片电容(MLCC)"], fps["C0603"])
    d_c22p = b.add_device("CL10C220JB8NNNC", ["电容", "贴片电容(MLCC)"], fps["C0603"])
    d_r51k = b.add_device("0603WAF5101T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_r47k = b.add_device("0603WAF4701T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_r10k = b.add_device("0603WAF1002T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_mcu = b.add_device("STM32F103C8T6", ["微控制器", "MCU"], fps["MCU8"])
    d_xtal = b.add_device("8MHz_XTAL", ["晶振", "无源晶振"], fps["XTAL2"])
    d_hdr = b.add_device("HDR-2.54-1x4P", ["连接器", "排针"], fps["HDR4"])
    d_tp = b.add_device("TP-1.5MM", ["测试点"], fps["TP15"])

    # 4 颗合规非金属化安装孔
    for idx, (mx, my) in enumerate(((4.0, 4.0), (66.0, 4.0), (66.0, 46.0), (4.0, 46.0)), 1):
        b.add_mounting_hole(f"MH{idx}", mx, my, 3.2, plated=False, net="")

    # 电源树：J1(VBUS) -> F1 -> +5V -> U1(AMS1117-3.3) -> +3V3
    b.place_component("J1", d_typec, "TYPE-C-6P-SMD", fps["TYPEC6"], 8.0, 26.0, {"1": "GND", "2": "VBUS", "3": "USB_CC1", "4": "USB_CC2", "5": "VBUS", "6": "GND"})
    b.place_component("F1", d_fuse, "SMD1206P100TF", fps["F1206"], 16.0, 34.0, {"1": "VBUS", "2": "+5V"})
    b.place_component("U1", d_ldo, "AMS1117-3.3", fps["SOT223"], 26.0, 34.0, {"1": "GND", "2": "+3V3", "3": "+5V", "4": "+3V3"})
    b.place_component("C1", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 22.0, 28.0, {"1": "+5V", "2": "GND"})
    b.place_component("C2", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 34.0, 33.0, {"1": "+3V3", "2": "GND"})
    b.place_component("C3", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 52.5, 33.5, {"1": "+3V3", "2": "GND"})

    # 独立 5.1kΩ CC1/CC2 下拉
    b.place_component("R1", d_r51k, "0603WAF5101T5E", fps["R0603"], 12.0, 18.0, {"1": "USB_CC1", "2": "GND"})
    b.place_component("R2", d_r51k, "0603WAF5101T5E", fps["R0603"], 12.0, 13.0, {"1": "USB_CC2", "2": "GND"})

    # STM32 + 晶振 + 4.7kΩ I2C 上拉 + 10kΩ BOOT0 下拉 + 对外排针
    b.place_component("U2", d_mcu, "STM32F103C8T6", fps["MCU8"], 46.0, 25.0, {
        "1": "+3V3", "2": "GND", "3": "OSC_IN", "4": "BOOT0", "5": "NRST",
        "6": "UART1_RX", "7": "UART1_TX", "8": "I2C1_SCL", "9": "I2C1_SDA", "10": "+3V3",
    })
    b.place_component("Y1", d_xtal, "8MHz_XTAL", fps["XTAL2"], 40.0, 24.5, {"1": "OSC_IN", "2": "GND"})
    b.place_component("C4", d_c22p, "CL10C220JB8NNNC", fps["C0603"], 38.0, 27.5, {"1": "OSC_IN", "2": "GND"})
    b.place_component("R3", d_r47k, "0603WAF4701T5E", fps["R0603"], 56.0, 34.0, {"1": "+3V3", "2": "I2C1_SDA"})
    b.place_component("R4", d_r47k, "0603WAF4701T5E", fps["R0603"], 56.0, 30.0, {"1": "+3V3", "2": "I2C1_SCL"})
    b.place_component("R5", d_r10k, "0603WAF1002T5E", fps["R0603"], 36.0, 22.0, {"1": "BOOT0", "2": "GND"})
    b.place_component("C5", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 36.0, 18.0, {"1": "NRST", "2": "GND"})
    b.place_component("J2", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 56.0, 10.0, {"1": "+3V3", "2": "GND", "3": "I2C1_SCL", "4": "I2C1_SDA"})
    b.place_component("J3", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 22.0, 10.0, {"1": "+5V", "2": "GND", "3": "UART1_TX", "4": "UART1_RX"})

    # 专用测试点全覆盖所有电源轨 + GND
    b.place_component("TP1", d_tp, "TP-1.5MM", fps["TP15"], 16.0, 42.0, {"1": "VBUS"})
    b.place_component("TP2", d_tp, "TP-1.5MM", fps["TP15"], 24.0, 42.0, {"1": "+5V"})
    b.place_component("TP3", d_tp, "TP-1.5MM", fps["TP15"], 32.0, 42.0, {"1": "+3V3"})
    b.place_component("TP4", d_tp, "TP-1.5MM", fps["TP15"], 40.0, 42.0, {"1": "GND"})

    # 关键供电与总线走线（让 2D 看板视觉清晰）
    b.add_trace("VBUS", 7.0, 26.0, 14.5, 34.0, 0.5, 1)
    b.add_trace("+5V", 17.5, 34.0, 28.3, 31.5, 0.5, 1)
    b.add_trace("+3V3", 26.0, 31.5, 31.2, 34.0, 0.45, 1)
    b.add_trace("+3V3", 31.2, 34.0, 41.0, 30.0, 0.45, 1)
    b.add_trace("+3V3", 31.2, 34.0, 32.0, 42.0, 0.4, 1)
    b.add_trace("I2C1_SDA", 51.0, 27.5, 56.8, 34.0, 0.25, 1)
    b.add_trace("I2C1_SCL", 51.0, 25.0, 56.8, 30.0, 0.25, 1)
    b.add_trace("I2C1_SDA", 56.8, 34.0, 63.62, 10.0, 0.25, 2)
    b.add_via("I2C1_SDA", 56.8, 34.0)

    return b.write(cases_root / "01_stm32_sensor_node")


def build_case_02(cases_root: Path) -> Path:
    """案例 2：典型翻车排错板（故意埋入 4 类传统 DRC 漏检的硬件上电隐患）。"""
    b = Eprj3Builder(
        "esp32_typec_pitfalls",
        "LCEDA-Bringup 公开演示案例 02：典型硬件上电翻车板（CC 共用单颗下拉 P0 / I2C 缺上拉 / BOOT0 悬空 / 非金属孔绑地）",
        width_mm=65.0,
        height_mm=45.0,
    )
    fps = _add_common_footprints(b)
    d_typec = b.add_device("TYPE-C-6P-SMD", ["连接器", "USB Type-C"], fps["TYPEC6"])
    d_ldo = b.add_device("AMS1117-3.3", ["电源管理", "线性稳压器(LDO)"], fps["SOT223"])
    d_r51k = b.add_device("0603WAF5101T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_c100n = b.add_device("CC0603KRX7R9BB104", ["电容", "贴片电容(MLCC)"], fps["C0603"])
    d_mcu = b.add_device("ESP32-S3-WROOM", ["微控制器", "WiFi/BLE"], fps["MCU8"])
    d_hdr = b.add_device("HDR-2.54-1x4P", ["连接器", "排针"], fps["HDR4"])

    # 隐患 1 (MECH-01): 非金属化安装孔误绑 GND
    b.add_mounting_hole("MH1", 4.0, 4.0, 3.2, plated=False, net="GND")
    for idx, (mx, my) in enumerate(((61.0, 4.0), (61.0, 41.0), (4.0, 41.0)), 2):
        b.add_mounting_hole(f"MH{idx}", mx, my, 3.2, plated=False, net="")

    # 隐患 2 (IF-04 P0): USB_CC1 与 USB_CC2 误共用单颗 5.1kΩ 下拉 R1（插双头 C 线出 0V）
    # 用特殊 3 焊盘模型或两个引脚接入同一 R1 验证共用检测
    fp_r_shared = b.add_footprint("R0603_SHARED_CC_BUG", [
        ("1A", -0.8, 0.3, 0.7, 0.5, 0.0, 1),
        ("1B", -0.8, -0.3, 0.7, 0.5, 0.0, 1),
        ("2", 0.8, 0.0, 0.9, 0.95, 0.0, 1),
    ])
    d_r_shared = b.add_device("0603WAF5101T5E", ["电阻", "贴片电阻"], fp_r_shared)

    b.place_component("J1", d_typec, "TYPE-C-6P-SMD", fps["TYPEC6"], 8.0, 22.0, {"1": "GND", "2": "VBUS", "3": "USB_CC1", "4": "USB_CC2", "5": "USB_DP", "6": "USB_DM"})
    b.place_component("R1", d_r_shared, "0603WAF5101T5E", fp_r_shared, 14.0, 14.0, {"1A": "USB_CC1", "1B": "USB_CC2", "2": "GND"})
    b.place_component("U1", d_ldo, "AMS1117-3.3", fps["SOT223"], 24.0, 32.0, {"1": "GND", "2": "+3V3", "3": "VBUS", "4": "+3V3"})
    b.place_component("C1", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 30.0, 32.0, {"1": "+3V3", "2": "GND"})

    # 隐患 3 (IF-02): I2C_SDA / I2C_SCL 无上拉电阻；隐患 4 (MCU-01): BOOT0 悬空无偏置电阻
    b.place_component("U2", d_mcu, "ESP32-S3-WROOM", fps["MCU8"], 46.0, 22.0, {
        "1": "+3V3", "2": "GND", "3": "BOOT0", "4": "USB_DP", "5": "USB_DM",
        "6": "UART0_RX", "7": "UART0_TX", "8": "I2C_SCL", "9": "I2C_SDA", "10": "+3V3",
    })
    b.place_component("J2", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 46.0, 8.0, {"1": "+3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA"})

    b.add_trace("VBUS", 7.0, 22.0, 26.3, 29.5, 0.5, 1)
    b.add_trace("+3V3", 24.0, 29.5, 41.0, 27.0, 0.45, 1)
    b.add_trace("I2C_SDA", 51.0, 24.5, 53.62, 8.0, 0.25, 1)
    b.add_trace("I2C_SCL", 51.0, 22.0, 51.08, 8.0, 0.25, 2)

    return b.write(cases_root / "02_esp32_typec_pitfalls")


def build_case_03(cases_root: Path) -> Path:
    """案例 3：工业 CAN/RS485/USB 控制板（120Ω 端接对比、USB 差分偏斜+过孔不对称 + 针床治具演示）。"""
    b = Eprj3Builder(
        "industrial_can_rs485",
        "LCEDA-Bringup 公开演示案例 03：工业 CAN/RS485/USB 控制板（12V→5V→3.3V 三级电源树、CAN 120Ω 正常端接 vs RS485 缺端接 + USB 差分告警 + 1:1 针床演示）",
        width_mm=85.0,
        height_mm=55.0,
    )
    fps = _add_common_footprints(b)
    d_buck = b.add_device("MP1584EN", ["电源管理", "DC-DC降压"], fps["SOT223"])
    d_ldo = b.add_device("AMS1117-3.3", ["电源管理", "线性稳压器(LDO)"], fps["SOT223"])
    d_c100n = b.add_device("CC0603KRX7R9BB104", ["电容", "贴片电容(MLCC)"], fps["C0603"])
    d_r120 = b.add_device("0603WAF1200T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_mcu = b.add_device("STM32F407VET6", ["微控制器", "MCU"], fps["MCU8"])
    d_hdr = b.add_device("HDR-2.54-1x4P", ["连接器", "端子"], fps["HDR4"])
    d_tp = b.add_device("TP-1.5MM", ["测试点"], fps["TP15"])

    for idx, (mx, my) in enumerate(((4.0, 4.0), (81.0, 4.0), (81.0, 51.0), (4.0, 51.0)), 1):
        b.add_mounting_hole(f"MH{idx}", mx, my, 3.2, plated=False, net="")

    # 三级工业电源树：+12V -> U1(MP1584EN) -> +5V -> U2(AMS1117-3.3) -> +3V3
    b.place_component("J1", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 10.0, 44.0, {"1": "+12V", "2": "GND", "3": "CAN_H", "4": "CAN_L"})
    b.place_component("U1", d_buck, "MP1584EN", fps["SOT223"], 18.0, 32.0, {"1": "GND", "2": "+5V", "3": "+12V", "4": "+5V"})
    b.place_component("U2", d_ldo, "AMS1117-3.3", fps["SOT223"], 32.0, 32.0, {"1": "GND", "2": "+3V3", "3": "+5V", "4": "+3V3"})
    b.place_component("C1", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 12.0, 32.0, {"1": "+12V", "2": "GND"})
    b.place_component("C2", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 25.0, 32.0, {"1": "+5V", "2": "GND"})
    b.place_component("C3", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 38.0, 32.0, {"1": "+3V3", "2": "GND"})

    # CAN 总线配有合规 120 Ω 终端电阻 R1（0 误报）；RS485 总线故意缺 120 Ω 端接（触发 IF-03）
    b.place_component("R1", d_r120, "0603WAF1200T5E", fps["R0603"], 26.0, 44.0, {"1": "CAN_H", "2": "CAN_L"})
    b.place_component("J2", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 66.0, 44.0, {"1": "+5V", "2": "GND", "3": "RS485_A", "4": "RS485_B"})
    b.place_component("J3", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 66.0, 10.0, {"1": "+3V3", "2": "GND", "3": "USB_DP", "4": "USB_DM"})
    b.place_component("U3", d_mcu, "STM32F407VET6", fps["MCU8"], 52.0, 26.0, {
        "1": "+3V3", "2": "GND", "3": "CAN_H", "4": "CAN_L", "5": "SPI1_SCLK",
        "6": "SPI1_MOSI", "7": "RS485_A", "8": "RS485_B", "9": "USB_DP", "10": "USB_DM",
    })
    b.place_component("TP1", d_tp, "TP-1.5MM", fps["TP15"], 14.0, 14.0, {"1": "+12V"})
    b.place_component("TP2", d_tp, "TP-1.5MM", fps["TP15"], 22.0, 14.0, {"1": "+5V"})
    b.place_component("TP3", d_tp, "TP-1.5MM", fps["TP15"], 30.0, 14.0, {"1": "+3V3"})
    b.place_component("TP4", d_tp, "TP-1.5MM", fps["TP15"], 38.0, 14.0, {"1": "GND"})

    # 电源走线 + USB 差分故意拉出 4.5 mm 长度偏差与 1 vs 0 不对称过孔（精准触发 IF-01）
    b.add_trace("+12V", 10.0, 44.0, 20.3, 29.5, 0.6, 1)
    b.add_trace("+5V", 18.0, 29.5, 34.3, 29.5, 0.5, 1)
    b.add_trace("+3V3", 32.0, 29.5, 47.0, 31.0, 0.45, 1)
    b.add_trace("USB_DP", 57.0, 28.5, 71.08, 28.5, 0.2, 1)
    b.add_trace("USB_DP", 71.08, 28.5, 71.08, 10.0, 0.2, 2)
    b.add_via("USB_DP", 71.08, 28.5)
    b.add_trace("USB_DM", 57.0, 31.0, 73.62, 10.0, 0.2, 1)
    b.add_trace("CAN_H", 15.08, 44.0, 25.2, 44.0, 0.25, 1)
    b.add_trace("CAN_L", 17.62, 44.0, 26.8, 44.0, 0.25, 2)

    return b.write(cases_root / "03_industrial_can_rs485")


def build_case_04(cases_root: Path) -> Path:
    """案例 4：AI 高速布线翻车演示板（埋入 HS-01 ~ HS-08 全部 8 类 DRC 漏检的高速 SI/EMI/PI 隐患）。"""
    b = Eprj3Builder(
        "ai_highspeed_pitfalls",
        "LCEDA-Bringup 公开演示案例 04：模拟“传统 DRC 全过但高速/AI 布局全面翻车”（跨分割/缺回流地孔/远端去耦/3W串扰/直角/线宽突变/Stub/板边过近与细电源线）",
        width_mm=80.0,
        height_mm=56.0,
    )
    b.extra_layers = [(15, "SIGNAL", "GND2"), (16, "SIGNAL", "PWR3")]
    b.use_4layer_stackup = True

    fps = _add_common_footprints(b)
    d_ldo = b.add_device("AMS1117-3.3", ["电源管理", "线性稳压器(LDO)"], fps["SOT223"])
    d_c100n = b.add_device("CC0603KRX7R9BB104", ["电容", "贴片电容(MLCC)"], fps["C0603"])
    d_r51k = b.add_device("0603WAF5101T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_r10k = b.add_device("0603WAF1002T5E", ["电阻", "贴片电阻"], fps["R0603"])
    d_mcu = b.add_device("STM32H743VIT6", ["微控制器", "MCU"], fps["MCU8"])
    d_hdr = b.add_device("HDR-2.54-1x4P", ["连接器", "排针"], fps["HDR4"])
    d_tp = b.add_device("TP-1.5MM", ["测试点"], fps["TP15"])

    # L2(GND2) 故意切成左右两块地平面，在 x=38~42 mm 处形成 4 mm 跨分割缝隙（触发 HS-07）
    b.add_pour_rect("GND", 15, 2.0, 2.0, 38.0, 54.0)
    b.add_pour_rect("GND", 15, 42.0, 2.0, 78.0, 54.0)

    b.place_component("J1", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 8.0, 10.0, {"1": "VBUS", "2": "GND", "3": "USB_CC1", "4": "USB_CC2"})
    b.place_component("R1", d_r51k, "0603WAF5101T5E", fps["R0603"], 12.0, 18.0, {"1": "USB_CC1", "2": "GND"})
    b.place_component("R2", d_r51k, "0603WAF5101T5E", fps["R0603"], 18.0, 18.0, {"1": "USB_CC2", "2": "GND"})
    b.place_component("U1", d_ldo, "AMS1117-3.3", fps["SOT223"], 14.0, 36.0, {"1": "GND", "2": "+3V3", "3": "VBUS", "4": "+3V3"})
    b.place_component("C1", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 14.0, 44.0, {"1": "VBUS", "2": "GND"})
    b.place_component("C2", d_c100n, "CC0603KRX7R9BB104", fps["C0603"], 70.0, 46.0, {"1": "+3V3", "2": "GND"})
    b.place_component("U2", d_mcu, "STM32H743VIT6", fps["MCU8"], 26.0, 28.0, {
        "1": "+3V3", "2": "GND", "3": "BOOT0", "4": "CLK_100M", "5": "SPI1_MOSI",
        "6": "PCIE_TX0_P", "7": "PCIE_TX0_N", "8": "SPI1_SCLK", "9": "DDR_DQS0_P", "10": "+3V3",
    })
    b.place_component("R3", d_r10k, "0603WAF1002T5E", fps["R0603"], 20.0, 28.0, {"1": "BOOT0", "2": "GND"})
    b.place_component("J2", d_hdr, "HDR-2.54-1x4P", fps["HDR4"], 58.0, 26.0, {"1": "PCIE_TX0_P", "2": "PCIE_TX0_N", "3": "CLK_100M", "4": "GND"})
    b.place_component("TP1", d_tp, "TP-1.5MM", fps["TP15"], 12.0, 49.0, {"1": "VBUS"})
    b.place_component("TP2", d_tp, "TP-1.5MM", fps["TP15"], 20.0, 49.0, {"1": "+3V3"})
    b.add_via("GND", 8.0, 10.0)

    # HS-01 + HS-02 + HS-07
    b.add_trace("PCIE_TX0_P", 31.0, 23.0, 50.0, 23.0, 0.15, 1)
    b.add_via("PCIE_TX0_P", 50.0, 23.0)
    b.add_trace("PCIE_TX0_P", 50.0, 23.0, 58.0, 26.0, 0.15, 2)
    b.add_trace("PCIE_TX0_N", 31.0, 25.5, 60.54, 26.0, 0.15, 1)

    # HS-04: CLK_100M 与 SPI1_MOSI 平行贴近 0.25mm (< 3W=0.45mm)
    b.add_trace("CLK_100M", 21.0, 14.0, 44.0, 14.0, 0.15, 1)
    b.add_trace("SPI1_MOSI", 21.0, 14.25, 44.0, 14.25, 0.15, 1)

    # HS-05: SPI1_SCLK 90° 直角 + 线宽突变 (0.15 → 0.40 mm)
    b.add_trace("SPI1_SCLK", 31.0, 32.0, 44.0, 32.0, 0.15, 1)
    b.add_trace("SPI1_SCLK", 44.0, 32.0, 44.0, 42.0, 0.40, 1)

    # HS-06: DDR_DQS0_P 悬挂残桩 Stub
    b.add_trace("DDR_DQS0_P", 31.0, 35.0, 36.0, 35.0, 0.15, 1)
    b.add_trace("DDR_DQS0_P", 36.0, 35.0, 36.0, 38.5, 0.15, 1)

    # HS-08: 板边过近 (0.12 mm) + VBUS 主电源细线 (0.15 mm)
    b.add_trace("VBUS", 8.0, 10.0, 16.3, 33.5, 0.15, 1)
    b.add_trace("CLK_100M", 44.0, 0.20, 62.0, 0.20, 0.15, 1)

    return b.write(cases_root / "04_ai_highspeed_pitfalls")


def main() -> None:
    cases_root = ROOT / "cases"
    for fn in (build_case_01, build_case_02, build_case_03, build_case_04):
        p = fn(cases_root)
        print(f"[OK] 生成公开演示工程: {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
