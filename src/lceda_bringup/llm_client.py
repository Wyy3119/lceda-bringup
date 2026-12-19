"""零依赖多模型厂商故障自然语言解读与兼容性验证客户端（纯 Python stdlib urllib）。

设计原则：
1. 核心硬件分析（解析 .eprj3、阻值解码、电源树、短路嫌疑排序、表笔坐标）全部由本地确定性引擎完成；
2. 大模型仅作为可选自然语言润色与排障解释层，严格限定仅引用输入 JSON 中的真实位号与坐标，杜绝幻觉；
3. 原生支持 Google Gemini、智谱 AI (GLM)、阿里通义千问 (Qwen)、DeepSeek 及任意 OpenAI 兼容端点，
   并自动统计回复耗时与真实位号命中率，便于生成可复现的多厂商同任务验证记录。
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

PROVIDER_PRESETS: Dict[str, Dict[str, Any]] = {
    "gemini": {
        "protocol": "gemini",
        "display_name": "Google (Gemini)",
        "default_model": "gemini-3.5-flash-lite",
        "env_keys": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
    },
    "zhipu": {
        "protocol": "openai",
        "display_name": "智谱 AI (GLM)",
        "default_model": "glm-4-flash",
        "env_keys": ("ZHIPU_API_KEY", "GLM_API_KEY"),
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
    },
    "qwen": {
        "protocol": "openai",
        "display_name": "阿里通义千问 (Qwen)",
        "default_model": "qwen-plus",
        "env_keys": ("DASHSCOPE_API_KEY", "QWEN_API_KEY"),
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    },
    "deepseek": {
        "protocol": "openai",
        "display_name": "DeepSeek",
        "default_model": "deepseek-chat",
        "env_keys": ("DEEPSEEK_API_KEY",),
        "base_url": "https://api.deepseek.com/v1",
    },
    "spark": {
        "protocol": "openai",
        "display_name": "讯飞星火 (Spark)",
        "default_model": "spark-x2.6-4b",
        "env_keys": ("SPARK_API_KEY", "XFYUN_API_KEY"),
        "base_url": "https://maas-api.cn-huabei-1.xf-yun.com/v2",
        "max_tokens": 800,
        "extra_payload": {"enable_thinking": False},
    },
    "hunyuan": {
        "protocol": "openai",
        "display_name": "腾讯混元 (Hunyuan)",
        "default_model": "hy4-flash",
        "env_keys": ("HUNYUAN_API_KEY", "TOKENHUB_API_KEY"),
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "max_tokens": 1000,
        "extra_payload": {"thinking": {"type": "disabled"}},
    },
    "kimi": {
        "protocol": "openai",
        "display_name": "月之暗面 (Kimi)",
        "default_model": "kimi-k3",
        "env_keys": ("MOONSHOT_API_KEY", "KIMI_API_KEY", "TOKENHUB_API_KEY", "HUNYUAN_API_KEY"),
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "temperature": 0.6,
        "max_tokens": 1000,
        "extra_payload": {"thinking": {"type": "disabled"}},
    },
    "minimax": {
        "protocol": "openai",
        "display_name": "MiniMax",
        "default_model": "minimax-m3",
        "env_keys": ("MINIMAX_API_KEY", "TOKENHUB_API_KEY", "HUNYUAN_API_KEY"),
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "max_tokens": 1000,
        "extra_payload": {"thinking": {"type": "disabled"}},
    },
    "stepfun": {
        "protocol": "openai",
        "display_name": "阶跃星辰 (StepFun)",
        "default_model": "step-5",
        "env_keys": ("STEPFUN_API_KEY", "TOKENHUB_API_KEY", "HUNYUAN_API_KEY"),
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "max_tokens": 4096,
        "extra_payload": {"thinking": {"type": "disabled"}},
    },
    "mimo": {
        "protocol": "openai",
        "display_name": "小米 (MiMo)",
        "default_model": "mimo-v2.6-flash",
        "env_keys": ("MIMO_API_KEY", "TOKENHUB_API_KEY", "HUNYUAN_API_KEY"),
        "base_url": "https://tokenhub.tencentmaas.com/v1",
        "max_tokens": 2048,
    },
    "openai": {
        "protocol": "openai",
        "display_name": "OpenAI-Compatible",
        "default_model": "gpt-4o-mini",
        "env_keys": ("OPENAI_API_KEY",),
        "base_url": "https://api.openai.com/v1",
    },
}


def build_fault_explain_prompt(trace_result: Dict[str, Any], project_summary: Dict[str, Any]) -> Tuple[str, str]:
    """将确定性故障溯源 JSON 封装为防幻觉系统提示词与用户提示词。"""
    system_prompt = (
        "你是一位严谨的硬件测试与维修工程师。请基于工具提供的确定性 PCB 故障反查 JSON，"
        "用简洁直观的中文为工程师写一份可直接照做的 3~5 步实操排障指南。\n"
        "硬性约束：\n"
        "1. 只能引用 JSON 中明确给出的器件位号、焊盘引脚、坐标和阻值，严禁编造任何未出现的位号或参数；\n"
        "2. 必须先提醒安全断电测量与防冒烟注意事项；\n"
        "3. 直接给出可操作步骤，控制在 300 字以内。"
    )
    compact_ctx = {
        "pcb_name": project_summary.get("pcb_name"),
        "query": trace_result.get("query"),
        "primary_mode": trace_result.get("primary_mode"),
        "target_nets": trace_result.get("target_nets", [])[:6],
        "gnd_reference": trace_result.get("gnd_reference"),
        "probe_pads": trace_result.get("probe_pads", [])[:4],
        "power_chain": trace_result.get("power_chain", [])[:4],
        "related_audit_findings": trace_result.get("related_audit_findings", [])[:4],
        "top_suspects": trace_result.get("ranked_suspects", [])[:5],
    }
    user_prompt = (
        "以下是本地工具对嘉立创工程解析得到的故障溯源实测数据（JSON）：\n"
        f"{json.dumps(compact_ctx, ensure_ascii=False, indent=2)}\n\n"
        "请生成面向实验台实操的排障指导："
    )
    return system_prompt, user_prompt


def _default_http_post(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout_sec: int) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return json.loads(raw)


def _resolve_api_key(provider: str, explicit_key: Optional[str]) -> Optional[str]:
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    preset = PROVIDER_PRESETS.get(provider, {})
    for env_name in preset.get("env_keys", ()):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return None


def explain_fault_with_llm(
    trace_result: Dict[str, Any],
    project_summary: Dict[str, Any],
    *,
    provider: str = "gemini",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout_sec: int = 45,
    http_post: Callable[[str, Dict[str, str], Dict[str, Any], int], Dict[str, Any]] = _default_http_post,
) -> Dict[str, Any]:
    """调用指定大模型厂商将确定性故障反查结果解读为自然语言排障建议，并记录兼容性验证指标。"""
    prov = provider.lower().strip()
    if prov not in PROVIDER_PRESETS:
        raise ValueError(f"不支持的模型厂商 '{provider}'，可选: {', '.join(sorted(PROVIDER_PRESETS))}")

    preset = PROVIDER_PRESETS[prov]
    chosen_model = model or preset["default_model"]
    resolved_key = _resolve_api_key(prov, api_key)
    if not resolved_key:
        env_hint = " / ".join(preset["env_keys"])
        return {
            "ok": False,
            "provider": prov,
            "display_name": preset["display_name"],
            "model": chosen_model,
            "error": f"未检测到 API Key，请设置环境变量 {env_hint} 或通过 --api-key 传入（本地离线功能不受影响）",
        }

    sys_prompt, user_prompt = build_fault_explain_prompt(trace_result, project_summary)
    if base_url:
        endpoint_base = base_url.rstrip("/")
    elif prov == "openai" and os.environ.get("OPENAI_BASE_URL"):
        endpoint_base = os.environ["OPENAI_BASE_URL"].rstrip("/")
    elif prov == "gemini" and os.environ.get("GEMINI_BASE_URL"):
        endpoint_base = os.environ["GEMINI_BASE_URL"].rstrip("/")
    else:
        endpoint_base = preset["base_url"].rstrip("/")

    t0 = time.monotonic()
    text = ""
    max_tokens = int(preset.get("max_tokens", 600))
    last_finish = ""
    max_attempts = 3
    for attempt in range(max_attempts):
        try:
            if preset["protocol"] == "gemini":
                url = f"{endpoint_base}/models/{chosen_model}:generateContent"
                headers = {"Content-Type": "application/json", "x-goog-api-key": resolved_key}
                payload = {
                    "systemInstruction": {"parts": [{"text": sys_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens},
                }
                resp = http_post(url, headers, payload, timeout_sec)
                cands = resp.get("candidates") or []
                parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
                text = "\n".join(str(p.get("text", "")) for p in parts if p.get("text")).strip()
                last_finish = str(cands[0].get("finishReason", "")) if cands else ""
            else:
                url = f"{endpoint_base}/chat/completions"
                headers = {
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {resolved_key}",
                }
                payload = {
                    "model": chosen_model,
                    "temperature": float(preset.get("temperature", 0.2)),
                    "max_tokens": max_tokens,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                if preset.get("extra_payload"):
                    payload.update(preset["extra_payload"])
                resp = http_post(url, headers, payload, timeout_sec)
                choices = resp.get("choices") or []
                text = str(choices[0].get("message", {}).get("content", "")).strip() if choices else ""
                last_finish = str(choices[0].get("finish_reason", "")) if choices else ""
            break
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt + 1 < max_attempts:
                time.sleep(1.5 * (attempt + 1))
                continue
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace").strip().replace("\n", " ")[:220]
            except Exception:
                detail = ""
            msg = f"{exc}" + (f" | {detail}" if detail else "")
            return {
                "ok": False,
                "provider": prov,
                "display_name": preset["display_name"],
                "model": chosen_model,
                "elapsed_sec": round(time.monotonic() - t0, 3),
                "error": f"调用 {preset['display_name']} 接口失败: {msg}",
            }
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            return {
                "ok": False,
                "provider": prov,
                "display_name": preset["display_name"],
                "model": chosen_model,
                "elapsed_sec": round(time.monotonic() - t0, 3),
                "error": f"调用 {preset['display_name']} 接口失败: {exc}",
            }

    elapsed = round(time.monotonic() - t0, 3)
    expected_des = [s["designator"] for s in trace_result.get("ranked_suspects", [])[:5]]
    grounded_hits = [d for d in expected_des if d in text]

    out: Dict[str, Any] = {
        "ok": bool(text),
        "provider": prov,
        "display_name": preset["display_name"],
        "model": chosen_model,
        "elapsed_sec": elapsed,
        "grounded_designators_expected": expected_des,
        "grounded_designators_hit": grounded_hits,
        "explanation": text,
    }
    if not text:
        out["error"] = f"模型返回空内容（finish_reason={last_finish or 'unknown'}，可能为推理模型耗尽 max_tokens={max_tokens}）"
    return out
