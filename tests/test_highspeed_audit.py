"""高速 SI/EMI/PI 与 AI 画板盲区审计引擎（HS-01 ~ HS-08）单元测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup import load_project, run_circuit_audit
from lceda_bringup.models import BoardOutline, BoardProject, Component, CopperRegion, Pad, TraceSegment, Via


class TestHighSpeedAudit(unittest.TestCase):
    def test_synthetic_all_eight_hs_rules(self):
        proj = BoardProject(
            source_path="hs_faults.eprj3",
            pcb_name="hs.epcb2",
            layers={1: "Top Layer", 15: "GND2", 2: "Bottom Layer"},
            outline=BoardOutline(0.0, 0.0, 80.0, 50.0),
            stackup_order=[1, 15, 2],
            components=[
                Component(id="u1", designator="U1", role="ic", x_mm=10, y_mm=20),
                Component(id="c1", designator="C1", role="capacitor", x_mm=40, y_mm=20),
            ],
            pads=[
                Pad("U1", "1", "+3V3", 1, 10.0, 20.0),
                Pad("C1", "1", "+3V3", 1, 40.0, 20.0),
                Pad("C1", "2", "GND", 1, 41.0, 20.0),
            ],
            traces=[
                # HS-01 + HS-07: PCIe skew + split plane crossing (split at x=30..34)
                TraceSegment("p1", "PCIE_TX0_P", 1, (10, 10), (50, 10), 0.15),
                TraceSegment("n1", "PCIE_TX0_N", 1, (10, 12), (46, 12), 0.15),
                # HS-04: 3W crosstalk
                TraceSegment("c1", "CLK_100M", 1, (10, 30), (30, 30), 0.15),
                TraceSegment("c2", "SPI1_MOSI", 1, (10, 30.25), (30, 30.25), 0.15),
                # HS-05: 90° bend + width jump
                TraceSegment("w1", "SPI1_SCLK", 1, (10, 38), (22, 38), 0.15),
                TraceSegment("w2", "SPI1_SCLK", 1, (22, 38), (22, 46), 0.40),
                # HS-06: dangling stub
                TraceSegment("s1", "DDR_DQS0_P", 1, (5, 42), (10, 42), 0.15),
                # HS-08: near board edge + thin VBUS trunk
                TraceSegment("e1", "UART_TX", 1, (5, 0.15), (20, 0.15), 0.15),
                TraceSegment("pw", "VBUS", 1, (5, 5), (25, 5), 0.15),
            ],
            vias=[
                Via("v1", "PCIE_TX0_P", 50.0, 10.0),  # HS-02: no GND via nearby
                Via("vg", "GND", 5.0, 5.0),
            ],
            copper_regions=[
                CopperRegion("g1", "GND", 15, "poured", [[(0, 0), (30, 0), (30, 50), (0, 50)]], (0, 0, 30, 50)),
                CopperRegion("g2", "GND", 15, "poured", [[(34, 0), (80, 0), (80, 50), (34, 50)]], (34, 0, 80, 50)),
            ],
        )
        audit = run_circuit_audit(proj)
        ids = {f["rule_id"] for f in audit["findings"]}
        for expected in ("HS-01", "HS-02", "HS-03", "HS-04", "HS-05", "HS-06", "HS-07", "HS-08"):
            self.assertIn(expected, ids, f"缺少预期规则 {expected}，实际={sorted(ids)}")
        self.assertTrue(audit["highspeed"]["plane_check_available"])
        self.assertEqual(audit["highspeed"]["impedance_mode"], "geometry_continuity_only")

    def test_case_04_ai_highspeed_pitfalls(self):
        eprj = ROOT / "cases" / "04_ai_highspeed_pitfalls" / "ai_highspeed_pitfalls.eprj3"
        if not eprj.exists():
            self.skipTest("请先运行 scripts/build_public_cases.py 生成公开案例")
        proj = load_project(eprj)
        self.assertEqual(proj.parse_errors, 0)
        self.assertEqual(proj.stackup_order, [1, 15, 16, 2])
        audit = run_circuit_audit(proj)
        ids = {f["rule_id"] for f in audit["findings"]}
        for expected in ("HS-01", "HS-02", "HS-03", "HS-04", "HS-05", "HS-06", "HS-07", "HS-08"):
            self.assertIn(expected, ids, f"Case 04 未触发 {expected}，实际={sorted(ids)}")

    def test_clean_board_zero_hs_false_positives_without_planes(self):
        proj = BoardProject(
            source_path="clean_hs.eprj3",
            pcb_name="clean.epcb2",
            layers={1: "Top Layer", 2: "Bottom Layer"},
            outline=BoardOutline(0.0, 0.0, 60.0, 40.0),
            components=[
                Component(id="u1", designator="U1", role="ic", x_mm=20, y_mm=20),
                Component(id="c1", designator="C1", role="capacitor", x_mm=22, y_mm=20),
            ],
            pads=[
                Pad("U1", "1", "+3V3", 1, 20.0, 20.0),
                Pad("C1", "1", "+3V3", 1, 22.0, 20.0),
                Pad("C1", "2", "GND", 1, 23.0, 20.0),
                Pad("U1", "2", "CLK_25M", 1, 20.0, 25.0),
                Pad("U1", "3", "CLK_25M", 1, 35.0, 30.0),
            ],
            traces=[
                TraceSegment("t1", "CLK_25M", 1, (20, 25), (30, 25), 0.2),
                TraceSegment("t2", "CLK_25M", 1, (30, 25), (35, 30), 0.2),  # 135° 斜角
                TraceSegment("tp", "VBUS", 1, (5, 5), (20, 5), 0.5),
            ],
        )
        audit = run_circuit_audit(proj)
        hs_ids = [f["rule_id"] for f in audit["findings"] if f["rule_id"].startswith("HS-")]
        self.assertEqual(hs_ids, [])
        self.assertFalse(audit["highspeed"]["plane_check_available"])

    def test_v26_python_parity_rules_led_net_mcu_thm_hs09(self):
        """Python 引擎补齐 LED-01 / NET-01 / MCU-02 / THM-01 / HS-09 五条规则回归验证。"""
        proj = BoardProject(
            source_path="parity_v26.eprj3",
            pcb_name="parity.epcb2",
            layers={1: "Top Layer", 2: "Bottom Layer"},
            outline=BoardOutline(0.0, 0.0, 50.0, 40.0),
            stackup_order=[1, 2],
            components=[
                Component(id="ld1", designator="LED1", part_number="RED_0603", role="led", x_mm=5.0, y_mm=5.0, layer_id=1),
                Component(id="u1", designator="U1", part_number="STM32F103C8T6", role="ic", x_mm=20.0, y_mm=20.0, layer_id=1),
                Component(id="y1", designator="Y1", part_number="8MHz", role="crystal", x_mm=32.0, y_mm=20.0, layer_id=1),
                Component(id="j1", designator="J1", part_number="USB-C", role="connector", x_mm=5.0, y_mm=20.0, layer_id=1),
            ],
            pads=[
                Pad("LED1", "1", "+3V3", 1, 4.5, 5.0, 0.8, 0.8),
                Pad("LED1", "2", "GND", 1, 5.5, 5.0, 0.8, 0.8),
                Pad("U1", "29", "GND", 1, 20.0, 20.0, 3.2, 3.2, hole_mm=0.0),
                Pad("U1", "7", "NRST", 1, 18.0, 20.0, 0.5, 0.5),
                Pad("U1", "11", "USB_D_P", 1, 18.0, 21.0, 0.5, 0.5),
                Pad("J1", "1", "USB_DP", 1, 5.0, 20.0, 0.8, 0.8),
                Pad("J1", "2", "USB_DP", 1, 5.0, 21.0, 0.8, 0.8),
                Pad("U1", "15", "I2C1_SDA", 1, 18.0, 22.0, 0.5, 0.5),
                Pad("J1", "3", "I2C1_SDA", 1, 5.0, 22.0, 0.8, 0.8),
                Pad("U1", "16", "I2C3_SDA", 1, 18.0, 23.0, 0.5, 0.5),
                Pad("Y1", "1", "OSC_IN", 1, 31.5, 20.0, 0.6, 0.6),
                Pad("Y1", "2", "OSC_OUT", 1, 32.5, 20.0, 0.6, 0.6),
            ],
            traces=[
                TraceSegment("tbad", "PWM_OUT", 2, (28.0, 20.0), (36.0, 20.0), 0.2),
            ],
        )
        audit = run_circuit_audit(proj)
        by_rule = {f["rule_id"]: f for f in audit["findings"]}
        self.assertIn("LED-01", by_rule)
        self.assertEqual(by_rule["LED-01"]["severity"], "P0")
        self.assertIn("NET-01", by_rule)
        self.assertEqual(by_rule["NET-01"]["net"], "USB_D_P")
        # I2C3_SDA vs I2C1_SDA 仅数字编号不同，不能误报为 NET-01 拼写错
        self.assertFalse(any(f["rule_id"] == "NET-01" and f["net"] == "I2C3_SDA" for f in audit["findings"]))
        self.assertIn("MCU-02", by_rule)
        self.assertIn("THM-01", by_rule)
        self.assertIn("HS-09", by_rule)
        self.assertEqual(audit["highspeed"]["counts_total"]["HS-09"], 1)

    def test_v28_power_safety_mlcc_edge_and_jlc_economy_rules(self):
        """v0.28.0: PWR-02 / PWR-03 / DFM-03 / JLC-01 / JLC-02 / JLC-03 规则与负压轨防误报验证。"""
        proj = BoardProject(
            source_path="jlc_v28.eprj3",
            pcb_name="jlc_v28.epcb2",
            layers={1: "Top Layer", 2: "Bottom Layer"},
            outline=BoardOutline(0.0, 0.0, 102.5, 80.0),
            stackup_order=[1, 2],
            components=[
                Component(id="u1", designator="U1", part_number="AMS1117-3.3", role="regulator", x_mm=30.0, y_mm=30.0, layer_id=1),
                Component(id="c_in", designator="C1", part_number="10uF", footprint_name="C0805", role="capacitor", x_mm=25.0, y_mm=30.0, layer_id=1),
                Component(id="c_pol", designator="C2", part_number="100uF", footprint_name="CAP-SMD_D6.3X5.4", role="capacitor", x_mm=40.0, y_mm=30.0, layer_id=1),
                Component(id="c_neg", designator="C3", part_number="47uF", footprint_name="CAP-SMD_D6.3X5.4", role="capacitor", x_mm=50.0, y_mm=30.0, layer_id=1),
                Component(id="c_edge", designator="C4", part_number="100nF", footprint_name="C0805", role="capacitor", x_mm=0.6, y_mm=40.0, layer_id=1),
            ],
            pads=[
                Pad("U1", "3", "5V", 1, 29.0, 30.0, 1.0, 1.0),
                Pad("U1", "2", "3V3", 1, 31.0, 30.0, 1.0, 1.0),
                Pad("U1", "1", "GND", 1, 30.0, 29.0, 1.0, 1.0),
                Pad("C1", "1", "5V", 1, 25.0, 30.0, 0.8, 0.8),
                Pad("C1", "2", "GND", 1, 26.0, 30.0, 0.8, 0.8),
                # C2 正极(1)误接 GND，负极(2)接 5V -> 触发 PWR-03
                Pad("C2", "1", "GND", 1, 39.0, 30.0, 1.2, 1.2),
                Pad("C2", "2", "5V", 1, 41.0, 30.0, 1.2, 1.2),
                # C3 负压轨 -12V 正极(1)接 GND 属于正常接法 -> 不得误报 PWR-03
                Pad("C3", "1", "GND", 1, 49.0, 30.0, 1.2, 1.2),
                Pad("C3", "2", "-12V", 1, 51.0, 30.0, 1.2, 1.2),
                # C4 0805 MLCC 距左板边仅 0.1 mm -> 触发 DFM-03
                Pad("C4", "1", "5V", 1, 0.6, 40.0, 1.0, 1.0),
                Pad("C4", "2", "GND", 1, 2.0, 40.0, 1.0, 1.0),
            ],
            traces=[
                TraceSegment("t_thin", "SIG_A", 1, (20.0, 10.0), (30.0, 10.0), 0.10),
            ],
            vias=[
                Via("v_tiny", "SIG_A", 20.0, 10.0, hole_mm=0.20, diameter_mm=0.35),
            ],
        )
        audit = run_circuit_audit(proj)
        by_rule = {f["rule_id"]: f for f in audit["findings"]}
        self.assertIn("PWR-02", by_rule)
        self.assertEqual(by_rule["PWR-02"]["severity"], "P0")
        self.assertEqual(by_rule["PWR-02"]["net"], "3V3")
        self.assertIn("PWR-03", by_rule)
        self.assertEqual(by_rule["PWR-03"]["severity"], "P0")
        self.assertIn("C2", by_rule["PWR-03"]["target"])
        self.assertFalse(any(f["rule_id"] == "PWR-03" and "C3" in f["target"] for f in audit["findings"]))
        self.assertIn("DFM-03", by_rule)
        self.assertIn("C4", by_rule["DFM-03"]["target"])
        self.assertIn("JLC-01", by_rule)
        self.assertEqual(by_rule["JLC-01"]["severity"], "INFO")
        self.assertIn("JLC-02", by_rule)
        self.assertIn("JLC-03", by_rule)


if __name__ == "__main__":
    unittest.main()
