"""LCEDA-Bringup 统一命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path
from typing import List, Optional

from . import __version__
from .board_viewer import render_board_viewer_html
from .bringup_plan import generate_bringup_plan, render_plan_markdown
from .circuit_audit import discover_power_tree, run_circuit_audit
from .dft_fixture import analyze_dft_accessibility, generate_pogo_fixture_eprj3
from .drc_runner import probe_lceda_cli, run_combined_gate, run_native_drc
from .fault_tracer import render_trace_markdown, trace_fault
from .live_eda import run_live_focus
from .llm_client import PROVIDER_PRESETS, explain_fault_with_llm
from .mcp_server import serve_stdio
from .project_loader import load_project


def _write_output(text: str, output_path: Optional[Path]) -> None:
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text, encoding="utf-8")
        print(f"[OK] 已写入: {output_path}")
    else:
        print(text)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lceda-bringup",
        description="嘉立创 .eprj3 / .epro2 硬件打样前电路防呆与上电点测排错工具箱",
    )
    parser.add_argument("--version", action="version", version=f"lceda-bringup {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name, help_text in (
        ("inspect", "查看工程概况与自动识别的电源树拓扑"),
        ("audit", "执行打样前电路防呆、5 大通信接口与测试点覆盖率体检"),
        ("plan", "生成 3 阶段上电防冒烟点测工单（Markdown / JSON）"),
        ("trace", "输入故障现象或网络/位号，沿网表反向追踪嫌疑器件与排查链路"),
        ("view", "生成零依赖 2D 交互式 PCB 上电点测与故障高亮网页看板（HTML）"),
        ("dft", "评估高密度板可测性（DFT）：计算物理探针间隙、底层针床可达性与量化评分"),
        ("fixture", "按待测板 1:1 测试点坐标自动生成 Pogo-Pin 针床测试底板 .eprj3 工程"),
        ("drc", "调用本机 lceda-pro CLI 执行原生无头严格 DRC 门禁（Fail-Closed）"),
        ("gate", "一键联合门禁：串联电路语义防呆体检 + 嘉立创原生严格 DRC"),
        ("live", "联动本机嘉立创专业版原生画布高亮故障网络、定位嫌疑器件并导出高清截图/3D 模型"),
        ("explain", "先执行本地确定性故障溯源，再可选调用多厂商大模型生成实操解读"),
    ):
        sp = sub.add_parser(cmd_name, help=help_text)
        sp.add_argument("project", type=Path, help="输入 .eprj3 目录/文件、.epcb2/.epru 或 .epro2 路径")
        sp.add_argument("--pcb", default=None, help="当工程包含多个 PCB 时指定目标文件名")
        sp.add_argument("--output", "-o", type=Path, default=None, help="可选输出文件/目录路径")
        if cmd_name == "plan":
            sp.add_argument("--format", choices=("md", "json"), default="md", help="工单输出格式（默认 md）")
        elif cmd_name == "trace":
            sp.add_argument("symptom", help="故障描述或网络/位号，如 '3V3 短路'、'I2C 无响应'、'U4'")
            sp.add_argument("--format", choices=("md", "json"), default="md", help="排障报告格式（默认 md）")
            sp.add_argument("--limit", type=int, default=12, help="最多返回的嫌疑器件数量（默认 12）")
        elif cmd_name == "view":
            sp.add_argument("--symptom", default=None, help="可选预加载故障现象，打开网页时自动高亮对应排障链路")
            sp.add_argument("--open", action="store_true", help="生成 HTML 后自动调用系统默认浏览器打开")
        elif cmd_name == "dft":
            sp.add_argument("--min-clearance", type=float, default=0.65, help="安全探针最小异网边缘间隙阈值 mm（默认 0.65，兼容 2.54mm 排针）")
        elif cmd_name == "fixture":
            sp.add_argument("--name", default=None, help="测试底板工程名称（默认 <PCB名>_PogoFixture）")
            sp.add_argument("--border", type=float, default=6.0, help="治具外框四周扩展边距 mm（默认 6.0）")
            sp.add_argument("--min-pitch", type=float, default=1.9, help="探针最小防碰撞中心距 mm（默认 1.9）")
        elif cmd_name in ("drc", "gate"):
            sp.add_argument("--no-strict", action="store_true", help="关闭严格模式（默认启用严格 DRC）")
            sp.add_argument("--lceda-bin", default=None, help="显式指定本机 lceda-pro 可执行文件路径")
            sp.add_argument("--timeout", type=int, default=90, help="原生 CLI 超时秒数（默认 90）")
        elif cmd_name == "live":
            sp.add_argument("--symptom", default=None, help="可选故障现象（自动运行网表反查并高亮关联网络/器件）")
            sp.add_argument("--net", dest="nets", action="append", default=[], help="显式高亮的网络名（可重复传入）")
            sp.add_argument("--focus", dest="focus_desigs", action="append", default=[], help="显式选中并聚焦的器件位号（可重复传入）")
            sp.add_argument("--zoom", choices=("overview", "focus"), default="overview", help="缩放模式：整板 overview 或聚焦嫌疑器件 focus")
            sp.add_argument("--no-declutter", action="store_true", help="关闭自动图层净化（默认隐藏 3D 外壳/机械等辅助层）")
            sp.add_argument("--keep-open", action="store_true", help="以可见窗口模式打开并保留嘉立创专业版界面（不自动销毁会话）")
            sp.add_argument("--snapshot", type=Path, default=None, help="可选导出原生画布渲染 PNG 快照路径")
            sp.add_argument("--export-3d", type=Path, default=None, help="可选导出真实 3D 模型文件路径（.obj / .step）")
            sp.add_argument("--3d-format", dest="fmt_3d", choices=("obj", "step"), default="obj", help="导出 3D 模型格式（默认 obj）")
            sp.add_argument("--lceda-bin", default=None, help="显式指定本机 lceda-pro 可执行文件路径")
            sp.add_argument("--timeout", type=int, default=120, help="原生 CLI 超时秒数（默认 120）")
        elif cmd_name == "explain":
            sp.add_argument("symptom", help="故障描述或网络/位号")
            sp.add_argument("--provider", choices=tuple(sorted(PROVIDER_PRESETS)), default="gemini", help="模型厂商（默认 gemini）")
            sp.add_argument("--model", default=None, help="可选覆盖默认模型名")
            sp.add_argument("--api-key", default=None, help="可选 API Key（推荐改用环境变量传入）")
            sp.add_argument("--base-url", default=None, help="可选自定义 API Base URL")

    sp_doc = sub.add_parser("doctor", help="探测本机嘉立创专业版 lceda-pro CLI 环境是否就绪")
    sp_doc.add_argument("--lceda-bin", default=None, help="显式指定本机 lceda-pro 可执行文件路径")
    sub.add_parser("mcp", help="启动标准 JSON-RPC 2.0 Stdio MCP Server（供 AI 宿主直接挂载）")

    args = parser.parse_args(argv)

    if args.command == "doctor":
        print(json.dumps(probe_lceda_cli(lceda_bin=args.lceda_bin), ensure_ascii=False, indent=2))
        return 0

    if args.command == "mcp":
        return serve_stdio()

    if args.command == "drc":
        res = run_native_drc(
            args.project,
            strict=not args.no_strict,
            pcb_name=args.pcb,
            lceda_bin=args.lceda_bin,
            timeout_sec=args.timeout,
        )
        _write_output(json.dumps(res, ensure_ascii=False, indent=2), args.output)
        return int(res.get("exit_code", 3))

    if args.command == "gate":
        res = run_combined_gate(
            args.project,
            strict=not args.no_strict,
            pcb_name=args.pcb,
            lceda_bin=args.lceda_bin,
            timeout_sec=args.timeout,
        )
        _write_output(json.dumps(res, ensure_ascii=False, indent=2), args.output)
        return int(res.get("exit_code", 3))

    if args.command == "live":
        res = run_live_focus(
            args.project,
            symptom=args.symptom,
            nets=args.nets,
            designators=args.focus_desigs,
            pcb_name=args.pcb,
            declutter_layers=not args.no_declutter,
            zoom_mode=args.zoom,
            snapshot_path=args.snapshot,
            export_3d_path=args.export_3d,
            export_3d_format=args.fmt_3d,
            keep_open=args.keep_open,
            lceda_bin=args.lceda_bin,
            timeout_sec=args.timeout,
        )
        _write_output(json.dumps(res, ensure_ascii=False, indent=2), args.output)
        return int(res.get("exit_code", 3))

    proj = load_project(args.project, pcb_name=args.pcb)

    if args.command == "inspect":
        payload = {"project": proj.summary(), "power_tree": discover_power_tree(proj)}
        _write_output(json.dumps(payload, ensure_ascii=False, indent=2), args.output)
        return 0

    if args.command == "audit":
        report = run_circuit_audit(proj)
        _write_output(json.dumps(report, ensure_ascii=False, indent=2), args.output)
        return 0 if report["summary"]["passed_no_p0"] else 2

    if args.command == "plan":
        plan = generate_bringup_plan(proj)
        text = render_plan_markdown(plan) if args.format == "md" else json.dumps(plan, ensure_ascii=False, indent=2)
        _write_output(text, args.output)
        return 0

    if args.command == "trace":
        result = trace_fault(proj, args.symptom, limit=args.limit)
        text = render_trace_markdown(result) if args.format == "md" else json.dumps(result, ensure_ascii=False, indent=2)
        _write_output(text, args.output)
        return 0

    if args.command == "view":
        html_doc = render_board_viewer_html(proj, initial_symptom=args.symptom)
        out_path = args.output
        if out_path is None:
            stem = Path(proj.pcb_name).stem or "board"
            out_path = Path.cwd() / f"{stem}_bringup_viewer.html"
        _write_output(html_doc, out_path)
        if args.open:
            webbrowser.open(out_path.resolve().as_uri())
        return 0

    if args.command == "dft":
        report = analyze_dft_accessibility(proj, min_clearance_mm=args.min_clearance)
        _write_output(json.dumps(report, ensure_ascii=False, indent=2), args.output)
        return 0

    if args.command == "fixture":
        out_dir = args.output or (Path.cwd() / "fixture_out")
        res = generate_pogo_fixture_eprj3(
            proj,
            out_dir,
            fixture_name=args.name,
            border_mm=args.border,
            min_pogo_pitch_mm=args.min_pitch,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["roundtrip_verification"]["zero_offset_verified"] else 2

    if args.command == "explain":
        tr = trace_fault(proj, args.symptom)
        llm_res = explain_fault_with_llm(
            tr,
            proj.summary(),
            provider=args.provider,
            model=args.model,
            api_key=args.api_key,
            base_url=args.base_url,
        )
        out = {"trace": tr, "llm_explanation": llm_res}
        _write_output(json.dumps(out, ensure_ascii=False, indent=2), args.output)
        return 0 if llm_res.get("ok") else 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
