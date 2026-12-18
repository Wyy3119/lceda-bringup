"""LCEDA-Bringup 统一命令行入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .bringup_plan import generate_bringup_plan, render_plan_markdown
from .circuit_audit import discover_power_tree, run_circuit_audit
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
    ):
        sp = sub.add_parser(cmd_name, help=help_text)
        sp.add_argument("project", type=Path, help="输入 .eprj3 目录/文件、.epcb2/.epru 或 .epro2 路径")
        sp.add_argument("--pcb", default=None, help="当工程包含多个 PCB 时指定目标文件名")
        sp.add_argument("--output", "-o", type=Path, default=None, help="可选输出文件路径")
        if cmd_name == "plan":
            sp.add_argument("--format", choices=("md", "json"), default="md", help="工单输出格式（默认 md）")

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

    return 1


if __name__ == "__main__":
    sys.exit(main())
