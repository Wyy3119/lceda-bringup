"""一键复现演示脚本：批跑 cases/ 下全部 3 套公开原创 `.eprj3` 工程并汇总验收指标。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/run_cases_demo.py [--out-dir demo_out]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup import (
    analyze_dft_accessibility,
    generate_bringup_plan,
    generate_pogo_fixture_eprj3,
    load_project,
    render_board_viewer_html,
    render_plan_markdown,
    render_trace_markdown,
    run_circuit_audit,
    trace_fault,
)

CASE_SYMPTOMS = {
    "stm32_sensor_node": "3V3 短路",
    "esp32_typec_pitfalls": "USB 无法识别",
    "industrial_can_rs485": "CAN/485 通信失败",
    "ai_highspeed_pitfalls": "CLK_100M",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="一键批跑 LCEDA-Bringup 全部公开 .eprj3 演示案例")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "demo_out", help="产物输出目录（默认 ./demo_out）")
    args = parser.parse_args()
    out_root = args.out_dir
    out_root.mkdir(parents=True, exist_ok=True)

    cases = sorted((ROOT / "cases").glob("*/*.eprj3"))
    if not cases:
        print("[ERR] 未找到 cases/*/*.eprj3")
        return 1

    print(f"LCEDA-Bringup 公开案例一键验收（共 {len(cases)} 套原生 .eprj3 工程）\n")
    print(f"{'案例工程':<24} {'器件/焊盘/网络':<14} {'P0/P1(HS)':<12} {'DFT分':<7} {'针床探针/误差':<18} {'默认症状追踪'}")
    print("-" * 100)

    all_ok = True
    for eprj in cases:
        stem = eprj.stem
        case_out = out_root / stem
        case_out.mkdir(parents=True, exist_ok=True)

        proj = load_project(eprj)
        audit = run_circuit_audit(proj)
        plan = generate_bringup_plan(proj)
        symptom = CASE_SYMPTOMS.get(stem, "3V3 短路")
        tr = trace_fault(proj, symptom)
        dft = analyze_dft_accessibility(proj)
        fix = generate_pogo_fixture_eprj3(proj, case_out / "fixture")
        html_doc = render_board_viewer_html(proj, initial_symptom=symptom)

        (case_out / "bringup_plan.md").write_text(render_plan_markdown(plan), encoding="utf-8")
        (case_out / "fault_trace.md").write_text(render_trace_markdown(tr), encoding="utf-8")
        (case_out / "viewer.html").write_text(html_doc, encoding="utf-8")

        rv = fix["roundtrip_verification"]
        if proj.parse_errors != 0 or not rv["zero_offset_verified"]:
            all_ok = False

        scale = f"{len(proj.components)}/{len(proj.pads)}/{len(proj.all_nets())}"
        hs_cnt = audit["summary"].get("hs_findings", 0)
        p0p1 = f"{audit['summary']['p0_blocking']}/{audit['summary']['p1_review']}({hs_cnt})"
        fix_str = f"{fix['probe_count']}p / {rv['max_coordinate_error_mm']}mm"
        top_sus = tr["ranked_suspects"][0]["designator"] if tr["ranked_suspects"] else "-"
        print(f"{stem:<24} {scale:<14} {p0p1:<12} {dft['summary']['dft_score_100']:<7.1f} {fix_str:<18} {symptom} -> Top1:{top_sus}")

    print("-" * 96)
    print(f"产物已全部写入: {out_root.resolve()}")
    print("包含每个案例的 bringup_plan.md、fault_trace.md、viewer.html（离线 2D 高亮看板）及 1:1 针床 .eprj3 工程。")
    return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())
