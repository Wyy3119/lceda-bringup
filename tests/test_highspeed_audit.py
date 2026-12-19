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


if __name__ == "__main__":
    unittest.main()
