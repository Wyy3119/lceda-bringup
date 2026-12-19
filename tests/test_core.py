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
from lceda_bringup.circuit_audit import discover_power_tree, run_circuit_audit
from lceda_bringup.models import BoardOutline, BoardProject, Component, Pad, TraceSegment, Via
from lceda_bringup.project_loader import decode_resistance_ohm, load_project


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


if __name__ == "__main__":
    unittest.main()
