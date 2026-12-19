"""M2 单元测试：覆盖故障现象反向追踪（fault_tracer）、2D 交互式看板（board_viewer）与 CLI 闭环。"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup.board_viewer import render_board_viewer_html
from lceda_bringup.cli import main as cli_main
from lceda_bringup.fault_tracer import render_trace_markdown, trace_fault
from lceda_bringup.models import BoardOutline, BoardProject, Component, Pad, TraceSegment, Via
from test_core import _make_sample_eprj3_dir


def _build_rich_board() -> BoardProject:
    """构造含两级电源树、I2C、Type-C CC、晶振与测试点的完整虚拟测试板。"""
    return BoardProject(
        source_path="virtual_bringup_board.eprj3",
        pcb_name="MainBoard.epcb2",
        layers={1: "Top Layer", 2: "Bottom Layer", 11: "Board Outline Layer"},
        outline=BoardOutline(0.0, 0.0, 80.0, 50.0),
        components=[
            Component("f1", "F1", part_number="SMD1206P050TF", role="protection", x_mm=10.0, y_mm=25.0),
            Component("u1", "U1", part_number="AMS1117-3.3", role="regulator", x_mm=24.0, y_mm=25.0),
            Component("c1", "C1", part_number="CC0603KRX7R9BB104", role="capacitor", x_mm=30.0, y_mm=26.0),
            Component("d1", "D1", part_number="SMBJ3.3A", role="protection", x_mm=33.0, y_mm=24.0),
            Component("u2", "U2", part_number="STM32F103C8T6", role="ic", x_mm=50.0, y_mm=25.0),
            Component("y1", "Y1", part_number="8MHz", role="crystal", x_mm=56.0, y_mm=16.0),
            Component("j1", "J1", part_number="TYPE-C-16P", role="connector", x_mm=4.0, y_mm=25.0),
            Component("r_cc", "R1", part_number="0603WAF5101T5E", role="resistor", ohm=5100.0, x_mm=12.0, y_mm=18.0),
            Component("tp1", "TP1", part_number="TP_1.5MM", role="testpoint", x_mm=36.0, y_mm=35.0),
            Component("tp_gnd", "TP2", part_number="TP_1.5MM", role="testpoint", x_mm=36.0, y_mm=40.0),
        ],
        pads=[
            # Type-C VBUS + CC1/CC2 误共用单颗 R1 到 GND（故意埋入 P0 缺陷供故障反查联查）
            Pad("J1", "A4", "VBUS", 1, 4.0, 26.0, 1.0, 1.8),
            Pad("J1", "A5", "USB_CC1", 1, 4.0, 24.0, 0.5, 1.2),
            Pad("J1", "B5", "USB_CC2", 1, 4.0, 22.0, 0.5, 1.2),
            Pad("J1", "A6", "USB_DP", 1, 4.0, 20.0, 0.5, 1.2),
            Pad("J1", "A7", "USB_DM", 1, 4.0, 19.0, 0.5, 1.2),
            Pad("J1", "A1", "GND", 1, 4.0, 28.0, 1.0, 1.8),
            Pad("R1", "1", "USB_CC1", 1, 11.2, 18.0, 0.8, 0.9),
            Pad("R1", "1B", "USB_CC2", 1, 11.2, 18.0, 0.8, 0.9),
            Pad("R1", "2", "GND", 1, 12.8, 18.0, 0.8, 0.9),
            # 保险丝 F1: VBUS -> +5V
            Pad("F1", "1", "VBUS", 1, 8.8, 25.0, 1.2, 1.6),
            Pad("F1", "2", "+5V", 1, 11.2, 25.0, 1.2, 1.6),
            # LDO U1: +5V -> +3V3
            Pad("U1", "1", "GND", 1, 21.7, 22.5, 1.1, 1.8),
            Pad("U1", "2", "+3V3", 1, 24.0, 22.5, 1.1, 1.8),
            Pad("U1", "3", "+5V", 1, 26.3, 22.5, 1.1, 1.8),
            # 跨地去耦电容 C1 与保护管 D1
            Pad("C1", "1", "+3V3", 1, 29.2, 26.0, 0.8, 0.9),
            Pad("C1", "2", "GND", 1, 30.8, 26.0, 0.8, 0.9),
            Pad("D1", "1", "+3V3", 1, 32.2, 24.0, 1.2, 1.4),
            Pad("D1", "2", "GND", 1, 33.8, 24.0, 1.2, 1.4),
            # 主控 U2 + I2C（故意不加上拉电阻） + UART + USB + 晶振
            Pad("U2", "1", "+3V3", 1, 46.0, 27.0, 0.5, 1.2),
            Pad("U2", "2", "GND", 1, 46.0, 25.0, 0.5, 1.2),
            Pad("U2", "3", "I2C1_SDA", 1, 54.0, 27.0, 0.5, 1.2),
            Pad("U2", "4", "I2C1_SCL", 1, 54.0, 25.0, 0.5, 1.2),
            Pad("U2", "5", "UART1_TX", 1, 54.0, 23.0, 0.5, 1.2),
            Pad("U2", "6", "UART1_RX", 1, 54.0, 21.0, 0.5, 1.2),
            Pad("U2", "7", "USB_DP", 1, 46.0, 21.0, 0.5, 1.2),
            Pad("U2", "8", "USB_DM", 1, 46.0, 19.0, 0.5, 1.2),
            Pad("U2", "9", "OSC_IN", 1, 50.0, 19.0, 0.5, 1.2),
            Pad("Y1", "1", "OSC_IN", 1, 55.0, 16.0, 1.0, 1.0),
            Pad("Y1", "2", "GND", 1, 57.0, 16.0, 1.0, 1.0),
            # 测试点 TP1 (+3V3) / TP2 (GND)
            Pad("TP1", "1", "+3V3", 1, 36.0, 35.0, 1.5, 1.5),
            Pad("TP2", "1", "GND", 1, 36.0, 40.0, 1.5, 1.5),
        ],
        traces=[
            TraceSegment("t1", "VBUS", 1, (4.0, 26.0), (8.8, 25.0), 0.5),
            TraceSegment("t2", "+5V", 1, (11.2, 25.0), (26.3, 22.5), 0.5),
            TraceSegment("t3", "+3V3", 1, (24.0, 22.5), (36.0, 35.0), 0.4),
            TraceSegment("t4", "I2C1_SDA", 2, (54.0, 27.0), (62.0, 27.0), 0.2),
        ],
        vias=[Via("v1", "+3V3", 30.0, 29.0, 0.3, 0.6)],
    )


class TestM2FaultTracerAndViewer(unittest.TestCase):
    def test_trace_power_short_ranks_mlcc_and_protection_first(self):
        proj = _build_rich_board()
        res = trace_fault(proj, "3V3 短路")
        self.assertEqual(res["primary_mode"], "power_short")
        self.assertIn("+3V3", res["target_nets"])
        suspect_order = [s["designator"] for s in res["ranked_suspects"]]
        self.assertEqual(suspect_order[0], "C1")
        self.assertLess(suspect_order.index("D1"), suspect_order.index("U2"))
        self.assertLess(suspect_order.index("U1"), suspect_order.index("U2"))
        # 应优先推荐专用测试点 TP1
        self.assertEqual(res["probe_pads"][0]["designator"], "TP1")
        md = render_trace_markdown(res)
        self.assertIn("C1", md)
        self.assertIn("蜂鸣档", md)

    def test_trace_power_missing_walks_upstream_power_chain(self):
        proj = _build_rich_board()
        res = trace_fault(proj, "3.3V 没电压")
        self.assertEqual(res["primary_mode"], "power_missing")
        # 必须从最上游 VBUS -> F1 -> +5V -> U1 -> +3V3 完整反溯
        self.assertEqual([lk["designator"] for lk in res["power_chain"]], ["F1", "U1"])
        self.assertIn("VBUS", res["target_nets"])
        self.assertIn("+5V", res["target_nets"])
        self.assertIn("+3V3", res["target_nets"])

    def test_trace_i2c_and_usb_surface_audit_findings(self):
        proj = _build_rich_board()
        res_i2c = trace_fault(proj, "I2C 无响应")
        self.assertEqual(res_i2c["primary_mode"], "i2c_fault")
        self.assertTrue(any(f["rule_id"] == "IF-02" for f in res_i2c["related_audit_findings"]))

        res_usb = trace_fault(proj, "USB 无法识别")
        self.assertEqual(res_usb["primary_mode"], "usb_fault")
        self.assertIn("USB_CC1", res_usb["target_nets"])
        self.assertIn("USB_DP", res_usb["target_nets"])
        self.assertTrue(any(f["rule_id"] == "IF-04" for f in res_usb["related_audit_findings"]))

    def test_trace_component_and_empty_query(self):
        proj = _build_rich_board()
        res_u1 = trace_fault(proj, "U1")
        self.assertEqual(res_u1["primary_mode"], "component_lookup")
        self.assertIn("U1", res_u1["highlight_designators"])
        self.assertIn("+3V3", res_u1["target_nets"])
        self.assertIn("+5V", res_u1["target_nets"])

        with self.assertRaises(ValueError):
            trace_fault(proj, "   ")

    def test_board_viewer_html_self_contained_and_script_safe(self):
        proj = _build_rich_board()
        # 注入含 </script> 的恶意网络名，验证 HTML 输出安全转义不破坏脚本块
        proj.pads.append(Pad("U2", "10", "NET</script><img src=x>", 1, 50.0, 28.0, 0.5, 0.5))
        html_doc = render_board_viewer_html(proj, initial_symptom="3V3 短路")

        self.assertIn("<!DOCTYPE html>", html_doc)
        self.assertIn("LCEDA-Bringup", html_doc)
        self.assertNotIn("https://", html_doc)
        self.assertNotRegex(html_doc, r"<script[^>]+src=")
        self.assertNotRegex(html_doc, r"<link[^>]+href=")
        # 仅允许标准 SVG 命名空间常量，不含任何外部网络资源 URL
        urls = re.findall(r"http://[^\s\"'<>]+", html_doc)
        self.assertTrue(all(u == "http://www.w3.org/2000/svg" for u in urls))
        # 确认只有一个闭合 </script>（页面自身脚本结尾），未被注入文本截断
        self.assertEqual(len(re.findall(r"</script>", html_doc, re.IGNORECASE)), 1)
        self.assertIn(r"<\/script>", html_doc)
        self.assertIn("3V3 短路", html_doc)
        # v0.6.0 交互式实测录数、自动判 PASS/FAIL 与导出报告钩子
        self.assertIn("btn-export-md", html_doc)
        self.assertIn("btn-export-json", html_doc)
        self.assertIn("evaluateMeasurement", html_doc)
        self.assertIn("buildBringupReportMarkdown", html_doc)
        self.assertIn("parseOhmValue", html_doc)
        self.assertIn("jump-trace", html_doc)

    def test_cli_trace_and_view_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            eprj = _make_sample_eprj3_dir(td_path)
            trace_json_path = td_path / "trace.json"
            viewer_html_path = td_path / "viewer.html"

            rc1 = cli_main(["trace", str(eprj), "3V3 短路", "--format", "json", "-o", str(trace_json_path)])
            self.assertEqual(rc1, 0)
            parsed = json.loads(trace_json_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["primary_mode"], "power_short")
            self.assertEqual(parsed["ranked_suspects"][0]["designator"], "C1")

            rc2 = cli_main(["view", str(eprj), "--symptom", "3V3 短路", "-o", str(viewer_html_path)])
            self.assertEqual(rc2, 0)
            html_out = viewer_html_path.read_text(encoding="utf-8")
            self.assertIn("AMS1117-3.3", html_out)
            self.assertIn("demo_sensor_board", html_out)


if __name__ == "__main__":
    unittest.main()
