"""多模型厂商同任务兼容性一键评测脚本（10 家厂商：Gemini / GLM / Qwen / DeepSeek / Spark / Hunyuan / Kimi / MiniMax / StepFun / MiMo）。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/benchmark_models.py
    PYTHONPATH=src python scripts/benchmark_models.py --providers gemini,zhipu,qwen,deepseek
    PYTHONPATH=src python scripts/benchmark_models.py --dry-run

安全说明：
- 自动读取当前环境变量或仓库根目录本地 `.env`（`.env` 已加入 `.gitignore`，严禁提交至 Git）；
- 输出的 JSON 与 Markdown 报告绝不包含任何 API Key。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lceda_bringup import PROVIDER_PRESETS, explain_fault_with_llm, load_project, trace_fault

DEFAULT_PROVIDERS = ("gemini", "zhipu", "qwen", "deepseek", "spark", "hunyuan", "kimi", "minimax", "stepfun", "mimo")


def load_local_dotenv(env_path: Path) -> Dict[str, str]:
    """轻量读取本地 .env（优先覆盖失效的旧系统环境变量，零第三方依赖）。"""
    loaded: Dict[str, str] = {}
    if not env_path.is_file():
        return loaded
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val:
            os.environ[key] = val
            loaded[key] = "***"
    return loaded


def _provider_has_key(provider: str) -> bool:
    preset = PROVIDER_PRESETS.get(provider, {})
    return any(bool(os.environ.get(k, "").strip()) for k in preset.get("env_keys", ()))


def render_benchmark_markdown(
    project_rel: str,
    symptom: str,
    expected_designators: List[str],
    results: List[Dict[str, Any]],
) -> str:
    """将多模型实测结果渲染为可直接粘贴至 ACCEPTANCE.md 的 Markdown 对比表。"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# 多模型厂商同任务兼容性实测报告（{now}）",
        "",
        f"- **统一测试工程**：`{project_rel}`",
        f"- **统一故障任务**：`{symptom}`",
        f"- **本地确定性引擎基准嫌疑位号（Top 5）**：{', '.join(f'`{d}`' for d in expected_designators) or '（无）'}",
        "",
        "| 模型厂商 | 模型名称 | 状态 | 耗时 (s) | 真实位号命中 | 核心排障回复摘要 |",
        "|---|---|---|---:|---|---|",
    ]
    for r in results:
        status = "✅ 通过" if r.get("ok") else ("⏭️ 未配置 Key" if r.get("skipped") else "❌ 失败")
        elapsed = f"{r['elapsed_sec']:.2f}" if isinstance(r.get("elapsed_sec"), (int, float)) else "-"
        exp = r.get("grounded_designators_expected") or expected_designators
        hit = r.get("grounded_designators_hit") or []
        hit_str = f"`{len(hit)}/{len(exp)}` ({', '.join(hit)})" if r.get("ok") else "-"
        snippet_src = r.get("explanation") or r.get("error") or ""
        snippet = " ".join(str(snippet_src).split())[:90].replace("|", "\\|")
        lines.append(
            f"| {r.get('display_name', r.get('provider'))} | `{r.get('model', '-')}` | {status} | {elapsed} | {hit_str} | {snippet} |"
        )
    lines.append("")
    return "\n".join(lines)


def run_benchmark(
    project_path: Path,
    symptom: str,
    providers: List[str],
    *,
    dry_run: bool = False,
    http_post: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    proj = load_project(project_path)
    tr = trace_fault(proj, symptom)
    summary = proj.summary()
    expected = [s["designator"] for s in tr.get("ranked_suspects", [])[:5]]

    results: List[Dict[str, Any]] = []
    for prov in providers:
        p = prov.strip().lower()
        if p not in PROVIDER_PRESETS:
            results.append({
                "ok": False,
                "provider": p,
                "display_name": p,
                "model": "-",
                "error": f"未知厂商 '{p}'",
            })
            continue

        preset = PROVIDER_PRESETS[p]
        if dry_run:
            has_k = _provider_has_key(p)
            results.append({
                "ok": False,
                "skipped": True,
                "provider": p,
                "display_name": preset["display_name"],
                "model": preset["default_model"],
                "error": f"Dry-Run 检查：Key {'已就绪' if has_k else '未配置（' + ' / '.join(preset['env_keys']) + '）'}",
            })
            continue

        if not _provider_has_key(p) and http_post is None:
            results.append({
                "ok": False,
                "skipped": True,
                "provider": p,
                "display_name": preset["display_name"],
                "model": preset["default_model"],
                "error": f"跳过：未配置环境变量 {' / '.join(preset['env_keys'])}",
            })
            continue

        kwargs: Dict[str, Any] = {"provider": p}
        if http_post is not None:
            kwargs["http_post"] = http_post
            kwargs["api_key"] = "mock-key"
        res = explain_fault_with_llm(tr, summary, **kwargs)
        results.append(res)

    try:
        rel_proj = str(project_path.resolve().relative_to(ROOT))
    except ValueError:
        rel_proj = str(project_path)

    md = render_benchmark_markdown(rel_proj, symptom, expected, results)
    return {
        "project": rel_proj,
        "symptom": symptom,
        "expected_designators": expected,
        "passed_providers": [r["provider"] for r in results if r.get("ok")],
        "results": results,
        "markdown": md,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="LCEDA-Bringup 多模型厂商同任务兼容性一键评测")
    parser.add_argument(
        "--project",
        type=Path,
        default=ROOT / "cases" / "02_esp32_typec_pitfalls" / "esp32_typec_pitfalls.eprj3",
        help="统一评测工程路径（默认 cases/02_esp32_typec_pitfalls）",
    )
    parser.add_argument("--symptom", default="USB 无法识别", help="统一故障现象（默认 'USB 无法识别'）")
    parser.add_argument(
        "--providers",
        default=",".join(DEFAULT_PROVIDERS),
        help="逗号分隔的模型厂商列表（默认 gemini,zhipu,qwen,deepseek）",
    )
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env", help="可选本地 .env 文件路径（默认 ./.env）")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "demo_out", help="报告输出目录（默认 ./demo_out）")
    parser.add_argument("--dry-run", action="store_true", help="仅检查各厂商密钥是否就绪，不发起网络请求")
    args = parser.parse_args(argv)

    load_local_dotenv(args.env_file)
    providers = [x.strip() for x in args.providers.split(",") if x.strip()]
    report = run_benchmark(args.project, args.symptom, providers, dry_run=args.dry_run)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    md_path = args.out_dir / "model_benchmark.md"
    json_path = args.out_dir / "model_benchmark.json"
    md_path.write_text(report["markdown"], encoding="utf-8")
    json_path.write_text(
        json.dumps({k: v for k, v in report.items() if k != "markdown"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(report["markdown"])
    print(f"[OK] 已写入对比报告: {md_path}")
    print(f"[OK] 已写入原始记录: {json_path}")
    if args.dry_run:
        return 0
    return 0 if report["passed_providers"] else 2


if __name__ == "__main__":
    sys.exit(main())
