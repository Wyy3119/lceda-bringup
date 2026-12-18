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
from .fault_tracer import render_trace_markdown, trace_fault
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
    ):
        sp = sub.add_parser(cmd_name, help=help_text)
        sp.add_argument("project", type=Path, help="输入 .eprj3 目录/文件、.epcb2/.epru 或 .epro2 路径")
        sp.add_argument("--pcb", default=None, help="当工程包含多个 PCB 时指定目标文件名")
        sp.add_argument("--output", "-o", type=Path, default=None, help="可选输出文件路径")
        if cmd_name == "plan":
            sp.add_argument("--format", choices=("md", "json"), default="md", help="工单输出格式（默认 md）")
        elif cmd_name == "trace":
            sp.add_argument("symptom", help="故障描述或网络/位号，如 '3V3 短路'、'I2C 无响应'、'U4'")
            sp.add_argument("--format", choices=("md", "json"), default="md", help="排障报告格式（默认 md）")
            sp.add_argument("--limit", type=int, default=12, help="最多返回的嫌疑器件数量（默认 12）")
        elif cmd_name == "view":
            sp.add_argument("--symptom", default=None, help="可选预加载故障现象，打开网页时自动高亮对应排障链路")
            sp.add_argument("--open", action="store_true", help="生成 HTML 后自动调用系统默认浏览器打开")

    args = parser.parse_args(argv)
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

    return 1


if __name__ == "__main__":
    sys.exit(main())
