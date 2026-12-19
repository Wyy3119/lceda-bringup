"""LCEDA-Bringup 核心单元测试：覆盖加载器、阻值料号解码、电源树、电路防呆体检与点测工单。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup.bringup_plan import generate_bringup_plan, render_plan_markdown
from lceda_bringup.circuit_audit import (
    _DIFF_OR_HS_RE,
    _UART_RE,
    discover_power_tree,
    is_power_net,
    run_circuit_audit,
)
from lceda_bringup.dft_fixture import _PadSpatialIndex, _layers_conflict, _pad_radius_mm
from lceda_bringup.models import BoardOutline, BoardProject, Component, Pad, TraceSegment, Via
from lceda_bringup.project_loader import (
    _extract_poly_bounds_mm,
    classify_component_role,
    decode_resistance_ohm,
    load_project,
)


def _make_sample_eprj3_dir(tmp_dir: Path) -> Path:
    """构造标准 .eprj3 目录结构，验证原生 .eprj3 加载、DEVICE 角色识别与 EIA 电阻料号解码。"""
    proj_dir = tmp_dir / "demo_sensor_board"
    (proj_dir / "pcb").mkdir(parents=True)
    (proj_dir / "demo_sensor_board.eprj3").write_text(
        json.dumps({"title": "demo_sensor_board", "version": "3.0"}), encoding="utf-8"
    )

    records = [
        # DEVICE 目录
        {"h": {"type": "DOCHEAD", "ticket": 1}, "b": {"docType": "DEVICE", "uuid": "dev_ldo"}},
        {"h": {"type": "META", "ticket": 2, "id": "META"}, "b": {"title": "AMS1117-3.3", "tags": ["电源管理", "线性稳压器(LDO)"]}},
        {"h": {"type": "DOCHEAD", "ticket": 3}, "b": {"docType": "DEVICE", "uuid": "dev_r51k"}},
        {"h": {"type": "META", "ticket": 4, "id": "META"}, "b": {"title": "0603WAF5101T5E", "tags": ["电阻", "贴片电阻"]}},
        {"h": {"type": "DOCHEAD", "ticket": 5}, "b": {"docType": "DEVICE", "uuid": "dev_c100n"}},
        {"h": {"type": "META", "ticket": 6, "id": "META"}, "b": {"title": "CC0603KRX7R9BB104", "tags": ["电容", "贴片电容(MLCC)"]}},
        # FOOTPRINT 定义
        {"h": {"type": "DOCHEAD", "ticket": 7}, "b": {"docType": "FOOTPRINT", "uuid": "fp_2p"}},
        {"h": {"type": "META", "ticket": 8, "id": "META"}, "b": {"title": "R0603"}},
        {"h": {"type": "PAD", "ticket": 9, "id": "p1"}, "b": {"num": "1", "layerId": 1, "centerX": -30, "centerY": 0, "defaultPad": {"width": 32, "height": 36}}},
        {"h": {"type": "PAD", "ticket": 10, "id": "p2"}, "b": {"num": "2", "layerId": 1, "centerX": 30, "centerY": 0, "defaultPad": {"width": 32, "height": 36}}},
        {"h": {"type": "DOCHEAD", "ticket": 11}, "b": {"docType": "FOOTPRINT", "uuid": "fp_ldo"}},
        {"h": {"type": "META", "ticket": 12, "id": "META"}, "b": {"title": "SOT-223"}},
        {"h": {"type": "PAD", "ticket": 13, "id": "lp1"}, "b": {"num": "1", "layerId": 1, "centerX": -90, "centerY": -100, "defaultPad": {"width": 45, "height": 70}}},
        {"h": {"type": "PAD", "ticket": 14, "id": "lp2"}, "b": {"num": "2", "layerId": 1, "centerX": 0, "centerY": -100, "defaultPad": {"width": 45, "height": 70}}},
        {"h": {"type": "PAD", "ticket": 15, "id": "lp3"}, "b": {"num": "3", "layerId": 1, "centerX": 90, "centerY": -100, "defaultPad": {"width": 45, "height": 70}}},
        # 主 PCB 文档
        {"h": {"type": "DOCHEAD", "ticket": 16}, "b": {"docType": "PCB", "uuid": "pcb_1"}},
        {"h": {"type": "LAYER", "ticket": 17, "id": '["LAYER",1]'}, "b": {"layerId": 1, "layerName": "Top Layer"}},
        {"h": {"type": "POLY", "ticket": 18, "id": "outline"}, "b": {"layerId": 11, "path": [0, 0, "L", 0, 2000, 3000, 2000, 3000, 0, 0, 0]}},
        # LDO U1 (+5V -> +3V3)
        {"h": {"type": "COMPONENT", "ticket": 19, "id": "c_u1"}, "b": {"layerId": 1, "x": 1000, "y": 1000, "angle": 0, "attrs": {"DeviceName": '{"name":"AMS1117-3.3"}'}}},
        {"h": {"type": "ATTR", "ticket": 20, "id": "a_u1_d"}, "b": {"parentId": "c_u1", "key": "Designator", "value": "U1"}},
        {"h": {"type": "ATTR", "ticket": 21, "id": "a_u1_f"}, "b": {"parentId": "c_u1", "key": "Footprint", "value": "fp_ldo"}},
        {"h": {"type": "PAD_NET", "ticket": 22, "id": '["PAD_NET","c_u1","1","lp1"]'}, "b": {"padNet": "GND"}},
        {"h": {"type": "PAD_NET", "ticket": 23, "id": '["PAD_NET","c_u1","2","lp2"]'}, "b": {"padNet": "+3V3"}},
        {"h": {"type": "PAD_NET", "ticket": 24, "id": '["PAD_NET","c_u1","3","lp3"]'}, "b": {"padNet": "+5V"}},
        # 去耦电容 C1 (+3V3 <-> GND)
        {"h": {"type": "COMPONENT", "ticket": 25, "id": "c_c1"}, "b": {"layerId": 1, "x": 1200, "y": 1000, "angle": 0, "attrs": {"DeviceName": '{"name":"CC0603KRX7R9BB104"}'}}},
        {"h": {"type": "ATTR", "ticket": 26, "id": "a_c1_d"}, "b": {"parentId": "c_c1", "key": "Designator", "value": "C1"}},
        {"h": {"type": "ATTR", "ticket": 27, "id": "a_c1_f"}, "b": {"parentId": "c_c1", "key": "Footprint", "value": "fp_2p"}},
        {"h": {"type": "PAD_NET", "ticket": 28, "id": '["PAD_NET","c_c1","1","p1"]'}, "b": {"padNet": "+3V3"}},
        {"h": {"type": "PAD_NET", "ticket": 29, "id": '["PAD_NET","c_c1","2","p2"]'}, "b": {"padNet": "GND"}},
        # Type-C CC1/CC2 独立 5.1K 下拉 R1/R2
        {"h": {"type": "COMPONENT", "ticket": 30, "id": "c_r1"}, "b": {"layerId": 1, "x": 400, "y": 800, "angle": 0, "attrs": {"DeviceName": '{"name":"0603WAF5101T5E"}'}}},
        {"h": {"type": "ATTR", "ticket": 31, "id": "a_r1_d"}, "b": {"parentId": "c_r1", "key": "Designator", "value": "R1"}},
        {"h": {"type": "ATTR", "ticket": 32, "id": "a_r1_f"}, "b": {"parentId": "c_r1", "key": "Footprint", "value": "fp_2p"}},
        {"h": {"type": "PAD_NET", "ticket": 33, "id": '["PAD_NET","c_r1","1","p1"]'}, "b": {"padNet": "USB_CC1"}},
        {"h": {"type": "PAD_NET", "ticket": 34, "id": '["PAD_NET","c_r1","2","p2"]'}, "b": {"padNet": "GND"}},
        {"h": {"type": "COMPONENT", "ticket": 35, "id": "c_r2"}, "b": {"layerId": 1, "x": 400, "y": 700, "angle": 0, "attrs": {"DeviceName": '{"name":"0603WAF5101T5E"}'}}},
        {"h": {"type": "ATTR", "ticket": 36, "id": "a_r2_d"}, "b": {"parentId": "c_r2", "key": "Designator", "value": "R2"}},
        {"h": {"type": "ATTR", "ticket": 37, "id": "a_r2_f"}, "b": {"parentId": "c_r2", "key": "Footprint", "value": "fp_2p"}},
        {"h": {"type": "PAD_NET", "ticket": 38, "id": '["PAD_NET","c_r2","1","p1"]'}, "b": {"padNet": "USB_CC2"}},
        {"h": {"type": "PAD_NET", "ticket": 39, "id": '["PAD_NET","c_r2","2","p2"]'}, "b": {"padNet": "GND"}},
    ]

    lines = [f"{json.dumps(r['h'], ensure_ascii=False)}||{json.dumps(r['b'], ensure_ascii=False)}|" for r in records]
    (proj_dir / "pcb" / "PCB1.epcb2").write_text("\n".join(lines), encoding="utf-8")
    return proj_dir / "demo_sensor_board.eprj3"


class TestLcedaBringupCore(unittest.TestCase):
    def test_eia_and_human_resistance_decoding(self):
        self.assertAlmostEqual(decode_resistance_ohm("4.7K"), 4700.0)
        self.assertAlmostEqual(decode_resistance_ohm("4K7"), 4700.0)
        self.assertAlmostEqual(decode_resistance_ohm("120R"), 120.0)
        self.assertAlmostEqual(decode_resistance_ohm("0603WAF5101T5E"), 5100.0)
        self.assertAlmostEqual(decode_resistance_ohm("0603WAF4701T5E"), 4700.0)
        self.assertAlmostEqual(decode_resistance_ohm("0603WAF1200T5E"), 120.0)
        self.assertIsNone(decode_resistance_ohm("STM32F103C8T6"))

    def test_native_eprj3_loader_and_power_tree(self):
        with tempfile.TemporaryDirectory() as td:
            eprj = _make_sample_eprj3_dir(Path(td))
            proj = load_project(eprj)
            self.assertEqual(proj.parse_errors, 0)
            self.assertEqual(len(proj.components), 4)
            self.assertAlmostEqual(proj.outline.width_mm, 76.2, places=2)
            cmap = proj.component_by_designator()
            self.assertEqual(cmap["U1"].role, "regulator")
            self.assertEqual(cmap["C1"].role, "capacitor")
            self.assertAlmostEqual(cmap["R1"].ohm, 5100.0)

            pt = discover_power_tree(proj)
            self.assertEqual(len(pt["power_links"]), 1)
            self.assertEqual(pt["power_links"][0]["from_net"], "+5V")
            self.assertEqual(pt["power_links"][0]["to_net"], "+3V3")

            audit = run_circuit_audit(proj)
            self.assertTrue(audit["summary"]["passed_no_p0"])
            self.assertEqual(audit["summary"]["p0_blocking"], 0)

    def test_audit_catches_all_critical_hardware_pitfalls(self):
        """合成典型缺陷板：同时验证 IF-01/IF-02/IF-03/IF-04/MCU-01/MECH-01 全部精确触发。"""
        proj = BoardProject(
            source_path="synthetic_faults.eprj3",
            pcb_name="PCB1.epcb2",
            outline=BoardOutline(0, 0, 60, 40),
            components=[
                Component(id="u1", designator="U1", part_number="STM32F103", role="ic", x_mm=30, y_mm=20),
                Component(id="r_shared", designator="R1", part_number="0603WAF5101T5E", role="resistor", ohm=5100.0, x_mm=10, y_mm=10),
                Component(id="j1", designator="J1", part_number="CAN_CONN", role="connector", x_mm=50, y_mm=10),
            ],
            pads=[
                # 缺上拉的 I2C1_SDA
                Pad("U1", "1", "I2C1_SDA", 1, 30, 20),
                # 悬空未接偏置电阻的 BOOT0
                Pad("U1", "2", "BOOT0", 1, 30, 22),
                # CC1 与 CC2 误共用单颗 R1 到 GND -> P0
                Pad("R1", "1", "USB_CC1", 1, 10, 10),
                Pad("R1", "1B", "USB_CC2", 1, 10, 10),
                Pad("R1", "2", "GND", 1, 11, 10),
                # 缺 120R 终端电阻的 CAN_H / CAN_L
                Pad("J1", "1", "CAN_H", 1, 50, 10),
                Pad("J1", "2", "CAN_L", 1, 50, 12),
                # 非金属化安装孔误绑 GND -> MECH-01
                Pad("BOARD", "MH1", "GND", 12, 4, 4, width_mm=5.0, height_mm=5.0, hole_mm=3.2, plated=False),
            ],
            traces=[
                # USB 差分长度差 4.0mm > 2.0mm -> IF-01
                TraceSegment("t1", "USB_DP", 1, (0, 0), (24, 0), 0.2),
                TraceSegment("t2", "USB_DM", 1, (0, 1), (20, 1), 0.2),
            ],
            vias=[Via("v1", "USB_DP", 12, 0)],
        )
        audit = run_circuit_audit(proj)
        rule_ids = {f["rule_id"] for f in audit["findings"]}
        self.assertIn("IF-01", rule_ids)
        self.assertIn("IF-02", rule_ids)
        self.assertIn("IF-03", rule_ids)
        self.assertIn("IF-04", rule_ids)
        self.assertIn("MCU-01", rule_ids)
        self.assertIn("MECH-01", rule_ids)
        self.assertFalse(audit["summary"]["passed_no_p0"])

    def test_bringup_plan_generates_3_stages_and_markdown(self):
        with tempfile.TemporaryDirectory() as td:
            proj = load_project(_make_sample_eprj3_dir(Path(td)))
            plan = generate_bringup_plan(proj)
            self.assertGreaterEqual(len(plan["stages"]["stage0_power_off_short_check"]), 2)
            self.assertGreaterEqual(len(plan["stages"]["stage1_power_on_voltage_check"]), 2)
            # 验证短路嫌疑排序：MLCC 电容 C1 排在最前面
            s0_3v3 = next(s for s in plan["stages"]["stage0_power_off_short_check"] if s["net"] == "+3V3")
            self.assertEqual(s0_3v3["if_short_suspects"][0]["designator"], "C1")

            md = render_plan_markdown(plan)
            self.assertIn("Stage 0：断电防冒烟", md)
            self.assertIn("Stage 1：限流上电逐级测电压", md)
            self.assertIn("AMS1117-3.3", md)

    def test_zip_wrapped_epcb2_inside_eprj3(self):
        import zipfile
        with tempfile.TemporaryDirectory() as td:
            eprj = _make_sample_eprj3_dir(Path(td))
            root = eprj.parent if eprj.is_file() else eprj
            epcb = next(root.rglob("*.epcb2"))
            raw_jsonl = epcb.read_bytes()
            with zipfile.ZipFile(epcb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("ProDoc_inner.epru", raw_jsonl)
            proj = load_project(eprj)
            self.assertEqual(proj.parse_errors, 0)
            self.assertEqual(len(proj.components), 4)

    def test_boss_board_regressions_roles_outline_rails_and_uart(self):
        # 1. Yageo 贴片电阻料号解码
        self.assertAlmostEqual(decode_resistance_ohm("RC0201JR-074K7L"), 4700.0)
        self.assertAlmostEqual(decode_resistance_ohm("RC0201JR-072K2L"), 2200.0)
        self.assertAlmostEqual(decode_resistance_ohm("RC0201FR-07150RL"), 150.0)
        self.assertAlmostEqual(decode_resistance_ohm("RC0201FR-070RL"), 0.0)
        self.assertAlmostEqual(decode_resistance_ohm("RC0603FR-0710KL"), 10000.0)
        self.assertAlmostEqual(decode_resistance_ohm("RC0402FR-0710K5L"), 10500.0)

        # 2. U17 USB/PD 芯片必须判为 ic 而非 connector；标签仅含类别，不被描述词“导通电阻/直流电阻”劫持；兼容英文分类标签
        self.assertEqual(
            classify_component_role("U17", "FUSB303BTMX", "X2QFN-12", ["通信接口芯片", "USB转换芯片"]),
            "ic",
        )
        self.assertEqual(
            classify_component_role("Q6", "2N7002DW", "SC-70-6", ["三极管/MOS管/晶体管", "场效应管(MOSFET)"]),
            "other",
        )
        self.assertEqual(
            classify_component_role("U20", "TPS22917DBVR", "SOT-23-6", ["电源管理", "功率电子开关"]),
            "ic",
        )
        self.assertEqual(
            classify_component_role("L6", "BLM18KG601SN1D", "L0603", ["磁珠/滤波器/EMI优化", "磁珠"]),
            "inductor",
        )
        self.assertEqual(
            classify_component_role("PR61", "0603WAF220KT5E", "R0603", ["Resistors", "Chip Resistor - Surface Mount"]),
            "resistor",
        )
        self.assertEqual(
            classify_component_role("AC28", "CL05B104KO5NNNC", "C0402", ["Capacitors", "SMD"]),
            "capacitor",
        )
        self.assertEqual(
            classify_component_role("AFB12", "BLM18PG121SN1D", "L0603", ["Bead/Filter/EMI Optimization", "Ferrite Beads"]),
            "inductor",
        )
        self.assertEqual(
            classify_component_role("PU10", "RT9624FGQW", "TDFN-8", ["电源芯片", "栅极驱动IC"]),
            "ic",
        )

        # 3. 圆形板框（CIRCLE, cx, cy, r_mil）精确换算直径 mm
        bounds = _extract_poly_bounds_mm(["CIRCLE", 0, 0, 2874.01575])
        self.assertIsNotNone(bounds)
        min_x, min_y, max_x, max_y = bounds
        self.assertAlmostEqual(max_x - min_x, 146.0, places=2)
        self.assertAlmostEqual(max_y - min_y, 146.0, places=2)

        # 4. 电源轨误判剔除与负载开关电源轨保留
        for fake_rail in ("FB_VCCSM", "VDDQ_EN", "+VCC1P05_PROC_EN", "+VCC1P8_PROC_PGD", "VCCST_OVERRIDE"):
            self.assertFalse(is_power_net(fake_rail), f"{fake_rail} 不应被视为电源轨")
        for real_sw_rail in ("3V3_EXT_SW", "CAM_DOVDD_2V8_SW", "LCD_CTP_3V3_SW", "TF_VDD_3V3_SW"):
            self.assertTrue(is_power_net(real_sw_rail), f"{real_sw_rail} 应保留为电源轨")

        # 5. 高速差分线不得混入 UART，真实 TX1/RXD/TXD 保留
        for hs in ("DDI2_TX0_DN", "EXP_A_RX_0_DP", "LAN1_TX0-", "RX1_N", "TX2_P"):
            self.assertTrue(bool(_DIFF_OR_HS_RE.search(hs)), f"{hs} 应被识别为高速/差分")
        for uart in ("TX1", "RXD", "TXD", "ESP32S31_UART0_TXD", "CH343P_RXD"):
            self.assertTrue(bool(_UART_RE.search(uart)) and not bool(_DIFF_OR_HS_RE.search(uart)))

    def test_pad_spatial_index_matches_bruteforce(self):
        import math
        import random

        rng = random.Random(20261219)
        pads = [
            Pad(
                designator=f"U{i // 4}",
                pad_num=str(i % 4 + 1),
                net=f"NET_{rng.randint(0, 18)}",
                layer_id=rng.choice([1, 2, 12]),
                x_mm=rng.uniform(0.0, 25.0),
                y_mm=rng.uniform(0.0, 25.0),
                width_mm=rng.uniform(0.25, 1.8),
                height_mm=rng.uniform(0.25, 1.8),
            )
            for i in range(180)
        ]
        sidx = _PadSpatialIndex(pads, cell_mm=2.0)

        for pad in pads:
            best_edge = float("inf")
            best_center = float("inf")
            best_near = None
            r0 = _pad_radius_mm(pad)
            for other in pads:
                if other.net == pad.net or (other.designator == pad.designator and other.pad_num == pad.pad_num):
                    continue
                if not _layers_conflict(pad.layer_id, other.layer_id):
                    continue
                dist = math.hypot(pad.x_mm - other.x_mm, pad.y_mm - other.y_mm)
                edge = dist - r0 - _pad_radius_mm(other)
                if (edge, dist) < (best_edge, best_center):
                    best_edge = edge
                    best_center = dist
                    best_near = f"{other.designator}.{other.pad_num}({other.net})"
            got_edge, got_center, got_near = sidx.nearest_foreign_clearance(pad)
            self.assertAlmostEqual(got_edge, round(max(best_edge, 0.0), 3), places=3)
            self.assertAlmostEqual(got_center, round(best_center, 3), places=3)
            self.assertEqual(got_near, best_near)


if __name__ == "__main__":
    unittest.main()
