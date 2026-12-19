"""标准 MCP Server（Model Context Protocol over JSON-RPC 2.0 Stdio，零第三方依赖）。

可直接挂载至 Antigravity、Claude Code、Cursor、WorkBuddy 等主流 AI 宿主，暴露 8 个确定性硬件工程工具：
- `lceda_inspect`          ：工程概况与自动电源树
- `lceda_audit`            ：打样/上电前电路防呆与 5 大通信接口体检
- `lceda_plan`             ：3 阶段防冒烟上电点测工单（Markdown / JSON）
- `lceda_trace`            ：故障现象反向链路追踪与嫌疑器件排序
- `lceda_dft_analyze`      ：DFT 可测性物理间隙评估与针床覆盖率评分
- `lceda_generate_fixture` ：1:1 Pogo-Pin 针床测试底板 `.eprj3` 自动生成与零偏移自检
- `lceda_run_drc`          ：调用本机 `lceda-pro` CLI 执行原生严格 DRC 门禁（Fail-Closed）
- `lceda_eda_focus`        ：联动嘉立创专业版原生画布净化图层、高亮网络、定位器件并可选导出 PNG/3D 模型

兼容标准换行分隔 JSON-RPC（MCP stdio 规范）及 `Content-Length` 帧头协议。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

from . import __version__
from .bringup_plan import generate_bringup_plan, render_plan_markdown
from .circuit_audit import discover_power_tree, run_circuit_audit
from .dft_fixture import analyze_dft_accessibility, generate_pogo_fixture_eprj3
from .drc_runner import run_native_drc
from .fault_tracer import render_trace_markdown, trace_fault
from .live_eda import run_live_focus
from .project_loader import load_project

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "lceda_inspect",
        "description": "解析嘉立创 .eprj3 / .epcb2 / .epru / .epro2 工程，返回板卡概况与自动识别的完整电源树拓扑。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "工程路径（.eprj3 目录/文件、.epcb2/.epru 或 .epro2）"},
                "pcb_name": {"type": "string", "description": "多 PCB 工程时可选指定目标文件名"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "lceda_audit",
        "description": "执行打样前与上电前电路语义防呆体检：电源去耦、USB-C CC 5.1kΩ、I2C 上拉、CAN/485 120Ω、差分等长、MCU 启动脚及测试点覆盖率。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "工程路径"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "lceda_plan",
        "description": "生成 3 阶段上电防冒烟点测工单（Stage 0 断电测短路 → Stage 1 限流测电压 → Stage 2 时钟与接口核验）及推荐表笔焊盘坐标。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "工程路径"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
                "format": {"type": "string", "enum": ["md", "json"], "description": "返回格式（默认 md）"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "lceda_trace",
        "description": "输入自然语言故障现象（如 '3V3 短路'、'3.3V 没电压'、'I2C 无响应'、'USB 无法识别'）或网络/位号，沿网表反推排查链路与嫌疑器件排序。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "工程路径"},
                "symptom": {"type": "string", "description": "故障现象描述、网络名或器件位号"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
                "format": {"type": "string", "enum": ["md", "json"], "description": "返回格式（默认 md）"},
                "limit": {"type": "integer", "description": "返回嫌疑器件上限（默认 12）"},
            },
            "required": ["project_path", "symptom"],
        },
    },
    {
        "name": "lceda_dft_analyze",
        "description": "评估高密度板可测性（DFT）：计算所有关键电源/通信网络最佳测点的异网边缘物理间隙、底层针床可达性与 0~100 分量化评分。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "工程路径"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
                "min_clearance_mm": {"type": "number", "description": "安全探针最小异网边缘间隙阈值（默认 0.65 mm）"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "lceda_generate_fixture",
        "description": "按待测板测试点 1:1 坐标自动避让碰撞并生成 Pogo-Pin 针床测试底板 .eprj3 工程、引脚映射 CSV 及零偏移回读自检报告。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": "待测板工程路径"},
                "output_dir": {"type": "string", "description": "测试底板 .eprj3 输出父目录"},
                "fixture_name": {"type": "string", "description": "可选治具工程名称"},
                "pcb_name": {"type": "string", "description": "可选待测板 PCB 文件名"},
                "min_pogo_pitch_mm": {"type": "number", "description": "探针最小中心距防碰撞阈值（默认 1.9 mm）"},
            },
            "required": ["project_path", "output_dir"],
        },
    },
    {
        "name": "lceda_run_drc",
        "description": "调用本机嘉立创专业版官方 lceda-pro CLI 执行无头原生严格 DRC 门禁（Fail-Closed）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": ".eprj3 / .eprj2 / .epro2 工程路径"},
                "strict": {"type": "boolean", "description": "是否启用严格 DRC（默认 true）"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
                "lceda_bin": {"type": "string", "description": "可选显式指定 lceda-pro 可执行文件路径"},
            },
            "required": ["project_path"],
        },
    },
    {
        "name": "lceda_eda_focus",
        "description": "联动本机嘉立创专业版原生画布：自动隐藏辅助层、高亮故障网络、选中并缩放定位嫌疑器件，并可选导出高清 PNG 渲染快照或真实 3D 模型（.obj / .step）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {"type": "string", "description": ".eprj3 / .eprj2 / .eprj / .epro2 工程路径"},
                "pcb_name": {"type": "string", "description": "可选目标 PCB 文件名"},
                "symptom": {"type": "string", "description": "可选自然语言故障现象（自动运行网表反查填充高亮网络与嫌疑位号）"},
                "nets": {"type": "array", "items": {"type": "string"}, "description": "显式高亮的网络名列表"},
                "designators": {"type": "array", "items": {"type": "string"}, "description": "显式选中聚焦的器件位号列表"},
                "declutter_layers": {"type": "boolean", "description": "是否自动隐藏 3D 外壳/机械等辅助图层（默认 true）"},
                "zoom_mode": {"type": "string", "enum": ["overview", "focus"], "description": "缩放模式（默认 overview）"},
                "snapshot_path": {"type": "string", "description": "可选导出原生渲染 PNG 快照路径"},
                "export_3d_path": {"type": "string", "description": "可选导出真实 3D 模型文件路径"},
                "export_3d_format": {"type": "string", "enum": ["obj", "step"], "description": "导出 3D 模型格式（默认 obj）"},
                "keep_open": {"type": "boolean", "description": "是否保留 GUI 窗口供人工继续操作（默认 false）"},
                "lceda_bin": {"type": "string", "description": "可选显式指定 lceda-pro 可执行文件路径"},
            },
            "required": ["project_path"],
        },
    },
]


def _dispatch_tool(name: str, arguments: Dict[str, Any]) -> Tuple[str, bool]:
    """执行单个 MCP 工具调用，返回 (text_payload, is_error)。"""
    args = arguments or {}
    try:
        if name == "lceda_inspect":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            out = {"project": proj.summary(), "power_tree": discover_power_tree(proj)}
            return json.dumps(out, ensure_ascii=False, indent=2), False

        if name == "lceda_audit":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            out = run_circuit_audit(proj)
            return json.dumps(out, ensure_ascii=False, indent=2), False

        if name == "lceda_plan":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            plan = generate_bringup_plan(proj)
            fmt = str(args.get("format", "md")).lower()
            text = render_plan_markdown(plan) if fmt == "md" else json.dumps(plan, ensure_ascii=False, indent=2)
            return text, False

        if name == "lceda_trace":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            res = trace_fault(proj, str(args["symptom"]), limit=int(args.get("limit", 12)))
            fmt = str(args.get("format", "md")).lower()
            text = render_trace_markdown(res) if fmt == "md" else json.dumps(res, ensure_ascii=False, indent=2)
            return text, False

        if name == "lceda_dft_analyze":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            out = analyze_dft_accessibility(proj, min_clearance_mm=float(args.get("min_clearance_mm", 0.65)))
            return json.dumps(out, ensure_ascii=False, indent=2), False

        if name == "lceda_generate_fixture":
            proj = load_project(args["project_path"], pcb_name=args.get("pcb_name"))
            out = generate_pogo_fixture_eprj3(
                proj,
                Path(args["output_dir"]),
                fixture_name=args.get("fixture_name"),
                min_pogo_pitch_mm=float(args.get("min_pogo_pitch_mm", 1.9)),
            )
            return json.dumps(out, ensure_ascii=False, indent=2), False

        if name == "lceda_run_drc":
            out = run_native_drc(
                args["project_path"],
                strict=bool(args.get("strict", True)),
                pcb_name=args.get("pcb_name"),
                lceda_bin=args.get("lceda_bin"),
            )
            return json.dumps(out, ensure_ascii=False, indent=2), not bool(out.get("passed"))

        if name == "lceda_eda_focus":
            out = run_live_focus(
                args["project_path"],
                symptom=args.get("symptom"),
                nets=args.get("nets") or (),
                designators=args.get("designators") or (),
                pcb_name=args.get("pcb_name"),
                declutter_layers=bool(args.get("declutter_layers", True)),
                zoom_mode=str(args.get("zoom_mode", "overview")),
                snapshot_path=args.get("snapshot_path"),
                export_3d_path=args.get("export_3d_path"),
                export_3d_format=str(args.get("export_3d_format", "obj")),
                keep_open=bool(args.get("keep_open", False)),
                lceda_bin=args.get("lceda_bin"),
            )
            return json.dumps(out, ensure_ascii=False, indent=2), not bool(out.get("ok"))

        return json.dumps({"error": f"未知工具: {name}"}, ensure_ascii=False), True
    except Exception as exc:
        return json.dumps({"error": str(exc), "tool": name}, ensure_ascii=False), True


def handle_jsonrpc_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理单条 MCP JSON-RPC 2.0 消息；通知类消息返回 None。"""
    method = str(msg.get("method", ""))
    req_id = msg.get("id")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    # 无 id 的通知消息无需响应
    if req_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "lceda-bringup", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_DEFINITIONS}}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        tool_args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        text, is_err = _dispatch_tool(tool_name, tool_args)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": text}],
                "isError": is_err,
            },
        }

    if req_id is None:
        return None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _read_message(stream: BinaryIO) -> Tuple[Optional[Dict[str, Any]], bool]:
    """同时支持标准 MCP NDJSON 帧与 Content-Length 帧头，返回 (message, used_content_length)。"""
    while True:
        line = stream.readline()
        if not line:
            return None, False
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # 读空其余头行直至空行
            while True:
                hdr_line = stream.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return json.loads(body.decode("utf-8")), True
        return json.loads(stripped.decode("utf-8")), False


def _write_message(stream: BinaryIO, payload: Dict[str, Any], use_content_length: bool) -> None:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if use_content_length:
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stream.write(header + raw)
    else:
        stream.write(raw + b"\n")
    stream.flush()


def serve_stdio(
    in_stream: Optional[BinaryIO] = None,
    out_stream: Optional[BinaryIO] = None,
) -> int:
    """启动标准 MCP Stdio 服务主循环。"""
    src = in_stream or sys.stdin.buffer
    dst = out_stream or sys.stdout.buffer
    while True:
        try:
            msg, framed = _read_message(src)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            _write_message(dst, err_resp, False)
            continue
        if msg is None:
            return 0
        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            _write_message(dst, resp, framed)
