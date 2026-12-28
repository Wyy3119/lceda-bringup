"""M4 验收测试与真实盲测回归用例：覆盖 3 套公开 .eprj3 案例、Device→Footprint 二级解析与无源板 DFT 回退。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup import (
    analyze_dft_accessibility,
    generate_bringup_plan,
    generate_pogo_fixture_eprj3,
    load_project,
    render_board_viewer_html,
    run_circuit_audit,
    trace_fault,
)
from lceda_bringup.drc_runner import run_native_drc
from lceda_bringup.models import BoardOutline, BoardProject, Component, Pad


class TestM4PublicCasesAndBlindRegressions(unittest.TestCase):
    def test_case_01_stm32_sensor_node_clean_reference(self):
        eprj = ROOT / "cases" / "01_stm32_sensor_node" / "stm32_sensor_node.eprj3"
        proj = load_project(eprj)
        self.assertEqual(proj.parse_errors, 0)
        self.assertEqual(len(proj.components), 21)
        self.assertEqual(len(proj.pads), 60)

        audit = run_circuit_audit(proj)
        self.assertTrue(audit["summary"]["passed_no_p0"])
        self.assertEqual(audit["summary"]["total_findings"], 0)
        self.assertEqual(len(audit["power_tree"]["power_links"]), 2)

        tr_short = trace_fault(proj, "3V3 短路")
        self.assertEqual(tr_short["probe_pads"][0]["designator"], "TP3")
        self.assertEqual(tr_short["ranked_suspects"][0]["designator"], "C2")

        tr_miss = trace_fault(proj, "3.3V 没电压")
        self.assertEqual([lk["designator"] for lk in tr_miss["power_chain"]], ["F1", "U1"])

        dft = analyze_dft_accessibility(proj)
        self.assertGreaterEqual(dft["summary"]["dft_score_100"], 90.0)
        with tempfile.TemporaryDirectory() as td:
            fix = generate_pogo_fixture_eprj3(proj, Path(td))
            self.assertEqual(fix["probe_count"], 12)
            self.assertTrue(fix["roundtrip_verification"]["zero_offset_verified"])

    def test_case_02_esp32_typec_pitfalls_catches_p0_and_p1(self):
        eprj = ROOT / "cases" / "02_esp32_typec_pitfalls" / "esp32_typec_pitfalls.eprj3"
        proj = load_project(eprj)
        self.assertEqual(proj.parse_errors, 0)

        audit = run_circuit_audit(proj)
        self.assertFalse(audit["summary"]["passed_no_p0"])
        self.assertEqual(audit["summary"]["p0_blocking"], 1)
        rules = {f["rule_id"] for f in audit["findings"]}
        self.assertTrue({"IF-04", "IF-02", "MCU-01", "MECH-01"} <= rules)

        tr_usb = trace_fault(proj, "USB 无法识别")
        self.assertTrue(any(f["rule_id"] == "IF-04" and f["severity"] == "P0" for f in tr_usb["related_audit_findings"]))
        html_doc = render_board_viewer_html(proj, initial_symptom="USB 无法识别")
        self.assertIn("esp32_typec_pitfalls", html_doc)

    def test_case_03_industrial_can_rs485_selective_recall_and_fixture(self):
        eprj = ROOT / "cases" / "03_industrial_can_rs485" / "industrial_can_rs485.eprj3"
        proj = load_project(eprj)
        self.assertEqual(proj.parse_errors, 0)

        audit = run_circuit_audit(proj)
        self.assertEqual(len(audit["power_tree"]["power_links"]), 2)
        finding_pairs = {(f["rule_id"], f["net"]) for f in audit["findings"]}
        self.assertIn(("IF-01", "USB_DP/USB_DM"), finding_pairs)
        self.assertIn(("IF-03", "RS485_A/RS485_B"), finding_pairs)
        # 合规 120 Ω CAN 总线必须 0 误报
        self.assertNotIn(("IF-03", "CAN_H/CAN_L"), finding_pairs)

        plan = generate_bringup_plan(proj)
        self.assertEqual(len(plan["stages"]["stage1_power_on_voltage_check"]), 3)
        with tempfile.TemporaryDirectory() as td:
            fix = generate_pogo_fixture_eprj3(proj, Path(td))
            self.assertEqual(fix["probe_count"], 12)
            self.assertTrue(fix["roundtrip_verification"]["zero_offset_verified"])

    def test_device_to_footprint_indirect_resolution_regression(self):
        """盲测回归：当 COMPONENT 仅有 ATTR.Device、缺少 ATTR.Footprint 时，应经 DEVICE.META.attributes.Footprint 还原全部焊盘。"""
        with tempfile.TemporaryDirectory() as td:
            epcb = Path(td) / "indirect_fp.epcb2"
            records = [
                ({"type": "DOCHEAD", "ticket": 1}, {"docType": "DEVICE", "uuid": "dev_dc005"}),
                ({"type": "META", "ticket": 2, "id": "META"}, {
                    "title": "DC005-T20", "tags": [],
                    "attributes": {"Manufacturer Part": "DC005-T20", "Footprint": "fp_dc005", "Description": "DC电源插座"},
                }),
                ({"type": "DOCHEAD", "ticket": 3}, {"docType": "FOOTPRINT", "uuid": "fp_dc005"}),
                ({"type": "META", "ticket": 4, "id": "META"}, {"title": "DC-IN-TH"}),
                ({"type": "PAD", "ticket": 5, "id": "e1"}, {"num": "1", "layerId": 12, "centerX": 0, "centerY": 0, "hole": {"holeType": "ROUND", "width": 50}, "defaultPad": {"padType": "ELLIPSE", "width": 80, "height": 80}}),
                ({"type": "PAD", "ticket": 6, "id": "e2"}, {"num": "2", "layerId": 12, "centerX": 200, "centerY": 0, "hole": {"holeType": "ROUND", "width": 50}, "defaultPad": {"padType": "ELLIPSE", "width": 80, "height": 80}}),
                ({"type": "DOCHEAD", "ticket": 7}, {"docType": "PCB", "uuid": "pcb_ind"}),
                ({"type": "COMPONENT", "ticket": 8, "id": "c_dc1"}, {"layerId": 1, "x": 500, "y": 500, "angle": 0, "attrs": {}}),
                ({"type": "ATTR", "ticket": 9, "id": "a1"}, {"parentId": "c_dc1", "key": "Designator", "value": "DC1"}),
                ({"type": "ATTR", "ticket": 10, "id": "a2"}, {"parentId": "c_dc1", "key": "Device", "value": "dev_dc005"}),
                ({"type": "PAD_NET", "ticket": 11, "id": '["PAD_NET","c_dc1","1","e1"]'}, {"padNet": "VCC_IN"}),
                ({"type": "PAD_NET", "ticket": 12, "id": '["PAD_NET","c_dc1","2","e2"]'}, {"padNet": "GND"}),
            ]
            epcb.write_text(
                "\n".join(f"{json.dumps(h)}||{json.dumps(b, ensure_ascii=False)}|" for h, b in records) + "\n",
                encoding="utf-8",
            )
            proj = load_project(epcb)
            self.assertEqual(proj.parse_errors, 0)
            self.assertEqual(len(proj.pads), 2)
            self.assertEqual(proj.component_by_designator()["DC1"].part_number, "DC005-T20")
            self.assertEqual(proj.all_nets(), {"VCC_IN", "GND"})

    def test_v4140_mixed_case_net_normalization_regression(self):
        """V4.1.140 .epru 回归：PAD_NET 保留混合大小写（power_VCC/Uo1）而 LINE/VIA 存全大写（POWER_VCC/UO1）时必须归一化对齐。"""
        with tempfile.TemporaryDirectory() as td:
            epru = Path(td) / "v4140_case.epru"
            records = [
                ({"type": "DOCHEAD", "ticket": 1}, {"docType": "DEVICE", "uuid": "dev_r"}),
                ({"type": "META", "ticket": 2, "id": "META"}, {"title": "IMP_R", "tags": ["电阻"], "attributes": {"Footprint": "fp_r"}}),
                ({"type": "DOCHEAD", "ticket": 3}, {"docType": "FOOTPRINT", "uuid": "fp_r"}),
                ({"type": "META", "ticket": 4, "id": "META"}, {"title": "R0805"}),
                ({"type": "PAD", "ticket": 5, "id": "p1"}, {"num": "1", "layerId": 1, "centerX": -40, "centerY": 0, "defaultPad": {"width": 40, "height": 50}}),
                ({"type": "PAD", "ticket": 6, "id": "p2"}, {"num": "2", "layerId": 1, "centerX": 40, "centerY": 0, "defaultPad": {"width": 40, "height": 50}}),
                ({"type": "DOCHEAD", "ticket": 7}, {"docType": "PCB", "uuid": "pcb_case"}),
                ({"type": "COMPONENT", "ticket": 8, "id": "c1"}, {"layerId": 1, "x": 500, "y": 500, "angle": 0, "attrs": {}}),
                ({"type": "ATTR", "ticket": 9, "id": "a1"}, {"parentId": "c1", "key": "Designator", "value": "R1"}),
                ({"type": "ATTR", "ticket": 10, "id": "a2"}, {"parentId": "c1", "key": "Device", "value": "dev_r"}),
                ({"type": "PAD_NET", "ticket": 11, "id": '["PAD_NET","c1","1","p1"]'}, {"padNet": "power_VCC"}),
                ({"type": "PAD_NET", "ticket": 12, "id": '["PAD_NET","c1","2","p2"]'}, {"padNet": "Uo1"}),
                ({"type": "LINE", "ticket": 13, "id": "l1"}, {"netName": "POWER_VCC", "layerId": 1, "startX": 460, "startY": 500, "endX": 200, "endY": 500, "width": 10}),
                ({"type": "LINE", "ticket": 14, "id": "l2"}, {"netName": "UO1", "layerId": 1, "startX": 540, "startY": 500, "endX": 800, "endY": 500, "width": 10}),
                ({"type": "VIA", "ticket": 15, "id": "v1"}, {"netName": "POWER_VCC", "centerX": 200, "centerY": 500, "holeDiameter": 12, "viaDiameter": 24}),
            ]
            epru.write_text(
                "\n".join(f"{json.dumps(h)}||{json.dumps(b, ensure_ascii=False)}|" for h, b in records) + "\n",
                encoding="utf-8",
            )
            proj = load_project(epru)
            self.assertEqual(proj.parse_errors, 0)
            self.assertEqual(proj.all_nets(), {"power_VCC", "Uo1"})
            self.assertEqual({t.net for t in proj.traces}, {"power_VCC", "Uo1"})
            self.assertEqual(proj.vias[0].net, "power_VCC")

    def test_passive_fpc_board_dft_fallback_and_grouped_drc_count(self):
        """盲测回归：纯无源排线板（无电源/总线命名）自动纳入普通信号网；DRC 分组违规按 count 精确汇总。"""
        proj = BoardProject(
            source_path="passive_fpc.eprj3",
            pcb_name="FPC1.epcb2",
            outline=BoardOutline(0.0, 0.0, 30.0, 10.0),
            components=[Component("j1", "J1", role="connector", x_mm=5.0, y_mm=5.0)],
            pads=[
                Pad("J1", "1", "SIG_1", 1, 5.0, 5.0, 0.8, 1.2),
                Pad("J1", "2", "SIG_2", 1, 8.0, 5.0, 0.8, 1.2),
            ],
        )
        dft = analyze_dft_accessibility(proj)
        self.assertEqual(dft["summary"]["critical_net_count"], 2)
        self.assertEqual(dft["summary"]["reachable_count"], 2)

        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "lceda-pro.exe"
            fake_bin.write_text("", encoding="utf-8")
            eprj = ROOT / "cases" / "01_stm32_sensor_node" / "stm32_sensor_node.eprj3"

            def exec_grouped(cmd, timeout):
                if "open" in cmd:
                    return 0, json.dumps({"ok": True, "value": {"sessionId": "s-grp"}}), ""
                if "invoke" in cmd:
                    return 0, json.dumps({
                        "ok": True,
                        "value": {
                            "openedPcb": "PCB1", "strict": True, "passed": False,
                            "violationCount": 2,
                            "violations": [{"name": "Clearance", "count": 3}, {"name": "Netlist Error", "count": 2}],
                            "netCount": 13,
                        },
                    }), ""
                return 0, json.dumps({"ok": True}), ""

            res = run_native_drc(eprj, lceda_bin=fake_bin, executor=exec_grouped)
            self.assertEqual(res["violation_count"], 5)
            self.assertEqual(res["violation_summaries"], ["Clearance (3)", "Netlist Error (2)"])

    def test_multi_vendor_benchmark_script_gemini_zhipu_qwen_deepseek(self):
        """验证一键多模型评测脚本可对 Gemini/智谱/通义千问/DeepSeek 同任务生成 Markdown 对比表且零密钥泄露。"""
        sys.path.insert(0, str(ROOT / "scripts"))
        import benchmark_models  # type: ignore

        eprj = ROOT / "cases" / "02_esp32_typec_pitfalls" / "esp32_typec_pitfalls.eprj3"

        def mock_post(url, headers, payload, timeout):
            if "generativelanguage" in url:
                return {"candidates": [{"content": {"parts": [{"text": "断电查 J1 与 R1，R1 共用 CC1/CC2 下拉导致无 5V。"}]}}]}
            return {"choices": [{"message": {"content": "优先核查 R1(5.1kΩ) 与 J1 Type-C 引脚及 U2 供电。"}}]}

        report = benchmark_models.run_benchmark(
            eprj,
            "USB 无法识别",
            ["gemini", "zhipu", "qwen", "deepseek"],
            http_post=mock_post,
        )
        self.assertEqual(report["passed_providers"], ["gemini", "zhipu", "qwen", "deepseek"])
        self.assertIn("Google (Gemini)", report["markdown"])
        self.assertIn("智谱 AI (GLM)", report["markdown"])
        self.assertIn("阿里通义千问 (Qwen)", report["markdown"])
        self.assertIn("DeepSeek", report["markdown"])
        self.assertNotIn("mock-key", report["markdown"])


if __name__ == "__main__":
    unittest.main()
