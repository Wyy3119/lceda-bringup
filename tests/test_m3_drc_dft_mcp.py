"""M3 单元测试：覆盖原生 lceda-pro DRC Fail-Closed 门禁、DFT 求解与 1:1 针床 .eprj3 生成、MCP Server 与多厂商模型适配。"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup.dft_fixture import analyze_dft_accessibility, generate_pogo_fixture_eprj3
from lceda_bringup.drc_runner import probe_lceda_cli, run_combined_gate, run_native_drc
from lceda_bringup.fault_tracer import trace_fault
from lceda_bringup.llm_client import explain_fault_with_llm
from lceda_bringup.mcp_server import handle_jsonrpc_message, serve_stdio
from lceda_bringup.models import BoardOutline, BoardProject, Component, Pad
from test_core import _make_sample_eprj3_dir
from test_m2_viewer_and_tracer import _build_rich_board


class TestM3DrcDftAndMcp(unittest.TestCase):
    def test_drc_runner_fail_closed_and_session_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            eprj = _make_sample_eprj3_dir(td_path)
            fake_bin = td_path / "lceda-pro.exe"
            fake_bin.write_text("", encoding="utf-8")

            calls: List[List[str]] = []

            def exec_pass(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
                calls.append(cmd)
                if "open" in cmd:
                    return 0, json.dumps({"ok": True, "value": {"sessionId": "sess-001"}}), ""
                if "invoke" in cmd:
                    return 0, json.dumps({
                        "ok": True,
                        "value": {"openedPcb": "PCB1", "strict": True, "passed": True, "violationCount": 0, "violations": [], "netCount": 5},
                    }), ""
                if "session" in cmd and "close" in cmd:
                    return 0, json.dumps({"ok": True}), ""
                return 1, "", "unknown"

            res_ok = run_native_drc(eprj, lceda_bin=fake_bin, executor=exec_pass)
            self.assertTrue(res_ok["passed"])
            self.assertEqual(res_ok["exit_code"], 0)
            self.assertEqual(res_ok["status"], "passed")
            # 确认 finally 一定会关闭 session
            self.assertTrue(any("close" in c and "--destroy" in c for c in calls))

            # DRC 存在违规时返回 exit_code=2, passed=False
            def exec_fail_drc(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
                if "open" in cmd:
                    return 0, json.dumps({"ok": True, "value": {"sessionId": "sess-002"}}), ""
                if "invoke" in cmd:
                    return 0, json.dumps({
                        "ok": True,
                        "value": {"openedPcb": "PCB1", "strict": True, "passed": False, "violationCount": 2, "violations": ["clearance", "unrouted"], "netCount": 5},
                    }), ""
                return 0, json.dumps({"ok": True}), ""

            res_fail = run_native_drc(eprj, lceda_bin=fake_bin, executor=exec_fail_drc)
            self.assertFalse(res_fail["passed"])
            self.assertEqual(res_fail["exit_code"], 2)
            self.assertEqual(res_fail["violation_count"], 2)

            # 联合门禁：语义通过但 DRC 失败 -> 必须阻断
            gate = run_combined_gate(eprj, lceda_bin=fake_bin, executor=exec_fail_drc)
            self.assertTrue(gate["audit_passed_no_p0"])
            self.assertFalse(gate["native_drc_passed"])
            self.assertFalse(gate["gate_passed"])
            self.assertEqual(gate["exit_code"], 2)

            # doctor 探测
            doc = probe_lceda_cli(
                lceda_bin=fake_bin,
                executor=lambda cmd, t: (0, json.dumps({"ok": True, "value": {"endpoint": "JLCEDAPro", "connected": True}}), ""),
            )
            self.assertTrue(doc["available"])
            self.assertEqual(doc["status"], "ready")

    def test_dft_accessibility_and_1to1_pogo_fixture_zero_offset(self):
        proj = _build_rich_board()
        dft = analyze_dft_accessibility(proj, min_clearance_mm=1.27)
        self.assertGreater(dft["summary"]["critical_net_count"], 5)
        self.assertGreaterEqual(dft["summary"]["dft_score_100"], 40.0)
        # 确认识别到高速差分对零桩线提醒
        self.assertTrue(any(p.get("high_speed_no_stub_warning") for p in dft["probes"]))

        # 测试 1:1 针床底板 .eprj3 生成、碰撞避让与零偏移闭环回读校验
        with tempfile.TemporaryDirectory() as td:
            res = generate_pogo_fixture_eprj3(proj, Path(td), min_pogo_pitch_mm=1.9)
            self.assertGreaterEqual(res["probe_count"], 5)
            rv = res["roundtrip_verification"]
            self.assertEqual(rv["parse_errors"], 0)
            self.assertTrue(rv["zero_offset_verified"])
            self.assertLessEqual(rv["max_coordinate_error_mm"], 0.005)
            # 确认 .epcb2 严格为 LF 行尾（无 CRLF）且符合 V4.1.78 官方字段规范
            epcb_bytes = Path(res["epcb2_path"]).read_bytes()
            self.assertNotIn(b"\r\n", epcb_bytes)
            epcb_text = epcb_bytes.decode("utf-8")
            self.assertIn('"holeType":"ROUND"', epcb_text)
            self.assertIn('"padType":"ELLIPSE"', epcb_text)
            eprj_obj = json.loads(Path(res["eprj3_path"]).read_text(encoding="utf-8"))
            self.assertEqual(eprj_obj.get("format"), "folder")
            self.assertEqual(len(eprj_obj["profile"]["pcbs"]), 1)
            pcb_uuid = next(iter(eprj_obj["profile"]["pcbs"].keys()))
            self.assertIn(f'"uuid":"{pcb_uuid}"', epcb_text)
            self.assertTrue(Path(res["pinmap_csv_path"]).is_file())
            self.assertTrue(Path(res["test_plan_md_path"]).is_file())

    def test_pogo_fixture_collision_avoidance_selects_alternate_pad(self):
        """当两个不同网络的首选焊盘间距 < 1.9mm 时，生成器应自动切换至同一网络的远处备选焊盘。"""
        proj = BoardProject(
            source_path="pitch_test.eprj3",
            pcb_name="PitchBoard.epcb2",
            outline=BoardOutline(0.0, 0.0, 40.0, 30.0),
            components=[
                Component("j1", "J1", role="connector", x_mm=10.0, y_mm=10.0),
                Component("c1", "C1", role="capacitor", x_mm=25.0, y_mm=20.0),
            ],
            pads=[
                Pad("J1", "1", "GND", 12, 10.0, 10.0, 1.4, 1.4, 0.8),
                # +3V3 首选排针脚紧挨 GND（仅 1.0 mm 冲突），但 C1.1 在 (25, 20) mm 处安全
                Pad("J1", "2", "+3V3", 12, 11.0, 10.0, 1.4, 1.4, 0.8),
                Pad("C1", "1", "+3V3", 1, 25.0, 20.0, 0.9, 0.9),
            ],
        )
        with tempfile.TemporaryDirectory() as td:
            res = generate_pogo_fixture_eprj3(proj, Path(td), min_pogo_pitch_mm=1.9)
            self.assertEqual(res["probe_count"], 2)
            p_3v3 = next(p for p in res["probes"] if p["dut_net"] == "+3V3")
            self.assertEqual(p_3v3["dut_pad"], "C1.1")
            self.assertTrue(res["roundtrip_verification"]["zero_offset_verified"])

    def test_mcp_server_stdio_ndjson_and_content_length_protocols(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            eprj = _make_sample_eprj3_dir(td_path)

            # 1. 直接单元测试 JSON-RPC 分发
            init_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "lceda-bringup")

            list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = {t["name"] for t in list_resp["result"]["tools"]}
            self.assertTrue({"lceda_inspect", "lceda_audit", "lceda_plan", "lceda_trace", "lceda_dft_analyze", "lceda_generate_fixture", "lceda_run_drc"} <= tool_names)

            # 2. 通过模拟 Stdio 管道验证 NDJSON 连续会话（initialize -> trace -> fixture）
            req_lines = [
                json.dumps({"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "lceda_trace", "arguments": {"project_path": str(eprj), "symptom": "3V3 短路", "format": "json"}}}),
                json.dumps({"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "lceda_generate_fixture", "arguments": {"project_path": str(eprj), "output_dir": str(td_path / "fix_out")}}}),
            ]
            in_buf = io.BytesIO(("\n".join(req_lines) + "\n").encode("utf-8"))
            out_buf = io.BytesIO()
            rc = serve_stdio(in_buf, out_buf)
            self.assertEqual(rc, 0)
            responses = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
            self.assertEqual(len(responses), 3)  # notification 无返回
            trace_payload = json.loads(responses[1]["result"]["content"][0]["text"])
            self.assertEqual(trace_payload["ranked_suspects"][0]["designator"], "C1")
            fix_payload = json.loads(responses[2]["result"]["content"][0]["text"])
            self.assertTrue(fix_payload["roundtrip_verification"]["zero_offset_verified"])

            # 3. 验证 Content-Length 帧头协议兼容
            body = json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"}).encode("utf-8")
            framed_in = io.BytesIO(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
            framed_out = io.BytesIO()
            serve_stdio(framed_in, framed_out)
            raw_out = framed_out.getvalue().decode("utf-8")
            self.assertIn("Content-Length:", raw_out)
            self.assertIn('"id":99', raw_out)

    def test_multi_vendor_llm_adapter_gemini_and_openai_compatible(self):
        proj = _build_rich_board()
        tr = trace_fault(proj, "3V3 短路")

        # Mock Gemini 响应（验证 generativelanguage.googleapis.com 默认端点与自定义 base_url 覆盖）
        seen_urls = []

        def _fake_gem_post(u, h, p, t):
            seen_urls.append(u)
            return {"candidates": [{"content": {"parts": [{"text": "断电测 TP1 对地短路，优先查 C1 和 D1。"}]}}]}

        res_gem = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider="gemini",
            api_key="AQ.test-key",
            http_post=_fake_gem_post,
        )
        self.assertTrue(res_gem["ok"])
        self.assertIn("generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite", seen_urls[-1])
        self.assertIn("C1", res_gem["grounded_designators_hit"])
        self.assertIn("D1", res_gem["grounded_designators_hit"])

        res_custom = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider="gemini",
            api_key="AQ.test-key",
            base_url="https://aiplatform.googleapis.com/v1/publishers/google",
            http_post=_fake_gem_post,
        )
        self.assertTrue(res_custom["ok"])
        self.assertIn("aiplatform.googleapis.com/v1/publishers/google/models/", seen_urls[-1])

        # Mock 智谱 GLM / 通义千问 OpenAI 兼容响应
        res_zhipu = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider="zhipu",
            api_key="test-key",
            http_post=lambda u, h, p, t: {"choices": [{"message": {"content": "先用蜂鸣档测 +3V3，再排查 C1、D1 与 U1。"}}]},
        )
        self.assertTrue(res_zhipu["ok"])
        self.assertEqual(res_zhipu["display_name"], "智谱 AI (GLM)")
        self.assertIn("C1", res_zhipu["grounded_designators_hit"])

        # 验证推理模型预设（kimi temperature=0.6 + thinking disabled）与空正文 finish_reason 诊断
        captured = {}

        def _fake_kimi_post(u, h, p, t):
            captured["url"] = u
            captured["payload"] = p
            return {"choices": [{"finish_reason": "length", "message": {"content": "", "reasoning_content": "thinking..."}}]}

        res_kimi = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider="kimi",
            api_key="test-key",
            http_post=_fake_kimi_post,
        )
        self.assertFalse(res_kimi["ok"])
        self.assertEqual(captured["payload"]["temperature"], 0.6)
        self.assertEqual(captured["payload"]["thinking"], {"type": "disabled"})
        self.assertIn("finish_reason=length", res_kimi["error"])

        captured_spark = {}

        def _fake_spark_post(u, h, p, t):
            captured_spark["payload"] = p
            return {"choices": [{"finish_reason": "stop", "message": {"content": "断电查 C1 与 D1。"}}]}

        res_spark = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider="spark",
            api_key="test-key",
            http_post=_fake_spark_post,
        )
        self.assertTrue(res_spark["ok"])
        self.assertIs(captured_spark["payload"]["enable_thinking"], False)


if __name__ == "__main__":
    unittest.main()
