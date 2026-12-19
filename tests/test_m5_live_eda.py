"""M5 单元测试：原生嘉立创专业版画布联动模块（live_eda.py）与 MCP 第 8 工具 lceda_eda_focus。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup.live_eda import build_live_focus_js, run_live_focus
from lceda_bringup.mcp_server import handle_jsonrpc_message
from test_core import _make_sample_eprj3_dir


class TestM5LiveEdaFocus(unittest.TestCase):
    def test_build_live_focus_js_contains_core_apis_and_declutter(self):
        js = build_live_focus_js(
            pcb_name="3D外壳示例文件-B",
            nets=["IIC-SDA", "iic-sda", "+5V"],
            designators=["u1", "R3"],
            declutter_layers=True,
            zoom_mode="focus",
            snapshot_path="C:/tmp/snap.png",
            export_3d_path="C:/tmp/board.obj",
            export_3d_format="obj",
        )
        self.assertIn("eda.pcb_Layer.setLayerInvisible", js)
        self.assertIn("keepInner", js)
        self.assertIn("eda.pcb_Net.highlightNet", js)
        self.assertIn("eda.pcb_SelectControl.doSelectPrimitives", js)
        self.assertIn("eda.dmt_EditorControl.zoomToSelectedPrimitives", js)
        self.assertIn("eda.dmt_EditorControl.getCurrentRenderedAreaImage", js)
        self.assertIn("eda.pcb_ManufactureData.get3DFile", js)
        self.assertIn('"U1", "R3"', js)
        self.assertIn('"IIC-SDA", "iic-sda", "+5V"', js)

        with self.assertRaises(ValueError):
            build_live_focus_js(zoom_mode="invalid")
        with self.assertRaises(ValueError):
            build_live_focus_js(export_3d_format="glb")

    def test_run_live_focus_symptom_trace_and_session_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            eprj = _make_sample_eprj3_dir(td_path)
            fake_bin = td_path / "lceda-pro.exe"
            fake_bin.write_text("", encoding="utf-8")
            snap_out = td_path / "out" / "shot.png"
            obj_out = td_path / "out" / "board.obj"

            calls: List[List[str]] = []

            def exec_ok(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
                calls.append(cmd)
                if "open" in cmd:
                    return 0, json.dumps({"ok": True, "value": {"sessionId": "live-001"}}), ""
                if "invoke" in cmd:
                    obj_out.parent.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(obj_out, "w") as zf:
                        zf.writestr("board.obj", "v 0 0 0\n")
                        zf.writestr("board.mtl", "newmtl m1\n")
                    return 0, json.dumps({
                        "ok": True,
                        "value": {
                            "noPcbLoaded": False,
                            "openedPcb": "PCB1",
                            "componentCount": 6,
                            "netCount": 5,
                            "visibleLayers": 6,
                            "hiddenLayers": 14,
                            "highlightedNets": ["+3V3"],
                            "selectedDesignators": ["C1", "U1"],
                            "zoomApplied": "selected",
                            "snapshotSaved": True,
                            "snapshotBytes": 245000,
                            "model3dSaved": True,
                            "model3dBytes": 512000,
                        },
                    }), ""
                if "session" in cmd and "close" in cmd:
                    return 0, json.dumps({"ok": True}), ""
                return 1, "", "unexpected"

            res = run_live_focus(
                eprj,
                symptom="3V3 短路",
                zoom_mode="focus",
                snapshot_path=snap_out,
                export_3d_path=obj_out,
                lceda_bin=fake_bin,
                executor=exec_ok,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["exit_code"], 0)
            self.assertIsNotNone(res["trace_summary"])
            self.assertIn("C1", res["trace_summary"]["top_suspects"])
            self.assertEqual(res["snapshot_bytes"], 245000)
            self.assertEqual(res["model_3d_bytes"], 512000)
            self.assertTrue(res["model_3d_path"].endswith("board.obj"))
            self.assertIn("board.mtl", res["model_3d_files"])
            self.assertTrue((obj_out.parent / "board.mtl").is_file())
            self.assertTrue(any("close" in c and "--destroy" in c for c in calls))

            # --keep-open 模式应使用 --headless false 且不销毁会话
            calls.clear()
            res_gui = run_live_focus(
                eprj,
                nets=["+3V3"],
                keep_open=True,
                lceda_bin=fake_bin,
                executor=exec_ok,
            )
            self.assertTrue(res_gui["ok"])
            self.assertEqual(res_gui["session_id"], "live-001")
            open_cmd = next(c for c in calls if "open" in c)
            self.assertIn("false", open_cmd)
            self.assertFalse(any("close" in c for c in calls))

    def test_run_live_focus_fail_closed_on_missing_cli_and_eprj2_graceful_note(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_eprj2 = td_path / "demo.eprj2"
            fake_eprj2.write_bytes(b"sqlite-placeholder")
            missing_bin = td_path / "nonexistent_lceda.exe"

            res_missing = run_live_focus(fake_eprj2, nets=["+5V"], lceda_bin=missing_bin)
            self.assertFalse(res_missing["ok"])
            self.assertEqual(res_missing["exit_code"], 3)
            self.assertEqual(res_missing["status"], "blocked_missing_cli")

            fake_bin = td_path / "lceda-pro.exe"
            fake_bin.write_text("", encoding="utf-8")

            def exec_eprj2(cmd: List[str], timeout: int) -> Tuple[int, str, str]:
                if "open" in cmd:
                    return 0, json.dumps({"ok": True, "value": {"sessionId": "live-e2"}}), ""
                if "invoke" in cmd:
                    return 0, json.dumps({
                        "ok": True,
                        "value": {"noPcbLoaded": False, "openedPcb": "BoardB", "highlightedNets": ["+5V"], "selectedDesignators": ["U1"]},
                    }), ""
                return 0, json.dumps({"ok": True}), ""

            # 传入 .eprj2 + symptom 时离线预解析失败不应崩掉，而应记录说明并继续执行原生聚焦
            res_e2 = run_live_focus(
                fake_eprj2,
                symptom="5V 没电压",
                nets=["+5V"],
                designators=["U1"],
                lceda_bin=fake_bin,
                executor=exec_eprj2,
            )
            self.assertTrue(res_e2["ok"])
            self.assertTrue(any("本地离线网表预解析跳过" in n for n in res_e2["notes"]))

    def test_mcp_exposes_lceda_eda_focus(self):
        list_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        self.assertEqual(len(tool_names), 8)
        self.assertIn("lceda_eda_focus", tool_names)

        # 未提供真实二进制时 Fail-Closed 返回 isError=True
        call_resp = handle_jsonrpc_message({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "lceda_eda_focus",
                "arguments": {
                    "project_path": "cases/02_esp32_typec_pitfalls/esp32_typec_pitfalls.eprj3",
                    "lceda_bin": "C:/does_not_exist/lceda-pro.exe",
                },
            },
        })
        self.assertTrue(call_resp["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
