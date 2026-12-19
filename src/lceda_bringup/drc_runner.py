"""嘉立创 EDA 专业版官方 `lceda-pro` CLI 原生无头严格 DRC 门禁封装（Fail-Closed）。

遵循嘉立创 EDA 专业版 V4.1+ 官方 CLI 协议：
1. `lceda-pro doctor`：探测 CLI 二进制与端点状态；
2. `lceda-pro open --path <project.eprj3> --headless true`：无头打开工程获取 `sessionId`；
3. `lceda-pro invoke --session <id> --ext-uuid eda --code ...`：切入目标 PCB 文档并调用
   `eda.pcb_Drc.check(strict, false, includeVerboseError)` 执行原生几何与网表 DRC；
4. `finally` 块始终执行 `lceda-pro session close --session <id> --destroy`，杜绝孤儿后台会话。

严格遵守 Fail-Closed 原则：缺失客户端、超时、返回非 JSON 或 `ok != true` 均判定未通过（非零退出码），绝不静默放行。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .circuit_audit import run_circuit_audit
from .project_loader import load_project

_DEFAULT_BINARY_CANDIDATES = (
    r"D:\lceda-pro\lceda-pro.exe",
    r"C:\Program Files\LCEDA-Pro\lceda-pro.exe",
    r"C:\Program Files (x86)\LCEDA-Pro\lceda-pro.exe",
    "/Applications/LCEDA-Pro.app/Contents/MacOS/lceda-pro",
    "/usr/local/bin/lceda-pro",
    "/opt/lceda-pro/lceda-pro",
)


def find_lceda_binary(explicit_path: Optional[str | Path] = None) -> Optional[Path]:
    """按优先级查找本机 `lceda-pro` 可执行文件：显式参数 → 环境变量 → PATH → 常见安装路径。

    若显式传入了 `explicit_path` 但该文件不存在，则严格按 Fail-Closed 返回 None，不静默回退至其他路径。
    """
    if explicit_path:
        p = Path(str(explicit_path))
        return p if p.is_file() else None

    env_bin = os.environ.get("LCEDA_PRO_BIN", "").strip()
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p

    for cmd in ("lceda-pro", "lceda-pro.exe"):
        found = shutil.which(cmd)
        if found:
            return Path(found)

    for raw in _DEFAULT_BINARY_CANDIDATES:
        p = Path(raw)
        if p.is_file():
            return p
    return None


def _parse_json_stdout(stdout: str) -> Optional[Dict[str, Any]]:
    """从 CLI stdout 中提取最后一个合法 JSON 对象（兼容少量非 JSON 诊断日志前置输出）。"""
    text = (stdout or "").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    # 从后往前寻找成对 JSON 块
    idx = text.rfind("{")
    while idx >= 0:
        try:
            obj = json.loads(text[idx:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        idx = text.rfind("{", 0, idx)
    return None


def _default_exec(cmd: List[str], timeout_sec: int) -> Tuple[int, str, str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _extract_pcb_doc_uuid(epcb_text: str, fallback_uuid: str) -> str:
    """从 .epru / .epcb2 文本提取主 PCB 文档的 DOCHEAD uuid。"""
    for raw in epcb_text.splitlines():
        s = raw.strip()
        if "||" not in s or '"DOCHEAD"' not in s:
            continue
        h_part, b_part = s.split("||", 1)
        try:
            hdr = json.loads(h_part)
            if hdr.get("type") != "DOCHEAD":
                continue
            body = json.loads(b_part[:-1] if b_part.endswith("|") else b_part)
            if isinstance(body, dict) and str(body.get("docType", "")).upper() == "PCB" and body.get("uuid"):
                return str(body["uuid"])
        except json.JSONDecodeError:
            continue
    return fallback_uuid


def build_official_eprj3_index(
    project_name: str,
    pcb_title: str,
    pcb_uuid: str,
    board_uuid: str,
    description: str = "",
) -> Dict[str, Any]:
    """构造严格符合嘉立创 EDA 专业版 V4.1+ 规范的 `.eprj3` 文件夹工程索引结构。"""
    now_ms = int(time.time() * 1000)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    owner_uuid = "cf3e77014f4c4858906373b314a7d2f5"
    return {
        "name": project_name,
        "owner_uuid": owner_uuid,
        "creator_uuid": owner_uuid,
        "created_at": now_str,
        "updated_at": now_str,
        "modifier_uuid": owner_uuid,
        "content": description,
        "archive": False,
        "cbb_project": 0,
        "thumb": "",
        "ticket": 1,
        "g_ticket": 1,
        "boards": [],
        "block_symbol_attrs_groups": {},
        "default_sheet": "",
        "branch_uuid": "",
        "pcb_count": 1,
        "format": "folder",
        "profile": {
            "boards": {
                board_uuid: {"uuid": board_uuid, "title": "Board1", "zIndex": 1}
            },
            "schematics": {},
            "sheets": {},
            "pcbs": {
                pcb_uuid: {
                    "uuid": pcb_uuid,
                    "title": pcb_title,
                    "board": board_uuid,
                    "parent_uuid": "",
                    "source": "",
                    "version": str(now_ms),
                    "updateTime": now_ms,
                }
            },
            "panels": {},
            "blockSymbols": {},
            "owner": {"uuid": owner_uuid},
            "simSchematics": {},
            "simulations": {},
        },
        "config": {},
    }


def _resolve_openable_project(project_path: Path, tmp_dir: Path) -> Tuple[Path, Optional[str]]:
    """将输入路径解析为 `lceda-pro open --path` 可直接打开的工程路径（支持 .eprj3/.eprj2/.eprj 及 .epro2 自动封装 .eprj3）。"""
    target = Path(project_path).resolve()
    if not target.exists():
        raise FileNotFoundError(f"找不到工程路径: {target}")

    if target.is_dir():
        eprj3_files = sorted(target.glob("*.eprj3"))
        if eprj3_files:
            return eprj3_files[0], None
        raise ValueError(f"目录 {target} 中未找到 .eprj3 工程索引文件")

    suf = target.suffix.lower()
    if suf in (".eprj3", ".eprj2", ".eprj"):
        return target, None

    if suf in (".epro2", ".zip") and zipfile.is_zipfile(target):
        unpacked = tmp_dir / target.stem
        unpacked.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "r") as zf:
            zf.extractall(unpacked)
        eprj3_files = sorted(unpacked.rglob("*.eprj3"))
        if eprj3_files:
            return eprj3_files[0], "已自动将 .epro2 归档解包为临时 .eprj3 目录供原生 CLI 校验"

        # 嘉立创 .epro2 常见内部结构为 project2.json + <PCB>.epru，将其规范封装为官方 folder 型 .eprj3
        pcb_files = sorted(
            p for p in unpacked.rglob("*")
            if p.is_file() and p.suffix.lower() in (".epcb2", ".epru")
        )
        if pcb_files:
            src_pcb = pcb_files[0]
            pcb_title = src_pcb.stem
            pcb_text = src_pcb.read_text(encoding="utf-8", errors="ignore")
            pcb_uuid = _extract_pcb_doc_uuid(pcb_text, "4389c0f1fef5427d")
            board_uuid = "e191c8e0cc9e3503"
            pcb_dir = unpacked / "pcb"
            pcb_dir.mkdir(exist_ok=True)
            dst_pcb = pcb_dir / f"{pcb_title}.epcb2"
            if src_pcb.resolve() != dst_pcb.resolve():
                dst_pcb.write_text(pcb_text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
            idx_path = unpacked / f"{target.stem}.eprj3"
            idx_obj = build_official_eprj3_index(target.stem, pcb_title, pcb_uuid, board_uuid)
            idx_path.write_text(json.dumps(idx_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            return idx_path, "已将 .epro2 归档自动封装为标准 V4.1 .eprj3 文件夹工程供原生 CLI 校验"
        return target, "尝试直接将归档路径交由 lceda-pro 打开"

    raise ValueError(f"原生 DRC 门禁需要 .eprj3 / .eprj2 / .eprj / .epro2 工程路径，收到: {target}")


def _build_drc_invoke_js(strict: bool, pcb_name: Optional[str] = None, settle_ms: int = 2500) -> str:
    """构造在嘉立创 EDA 专业版编辑器上下文中运行的原生 PCB DRC 检查脚本（含无头工程水合等待与画布就绪检测）。"""
    strict_js = "true" if strict else "false"
    pcb_filter = json.dumps(pcb_name or "", ensure_ascii=False)
    return (
        f"const targetPcb = {pcb_filter};"
        "let proj = null, pcbs = [], boards = [];"
        "for (let i = 0; i < 20; i++) {"
        "  proj = await eda.dmt_Project.getCurrentProjectInfo();"
        "  pcbs = (await eda.dmt_Pcb.getAllPcbsInfo()) || [];"
        "  boards = (await eda.dmt_Board.getAllBoardsInfo()) || [];"
        "  if (pcbs.length > 0 || boards.length > 0 || (proj && Array.isArray(proj.data) && proj.data.length > 0)) break;"
        "  await new Promise((r) => setTimeout(r, 1000));"
        "}"
        "let chosenUuid = null, openedPcb = null;"
        "if (pcbs.length > 0) {"
        "  let c = pcbs[0];"
        "  if (targetPcb) {"
        "    const h = pcbs.find((x) => x && (x.name === targetPcb || (x.name + '.epcb2') === targetPcb));"
        "    if (h) c = h;"
        "  }"
        "  chosenUuid = c && c.uuid;"
        "  openedPcb = (c && c.name) || chosenUuid;"
        "} else if (boards.length > 0) {"
        "  let b = boards[0];"
        "  if (targetPcb) {"
        "    const h = boards.find((x) => x && x.pcb && (x.pcb.name === targetPcb || (x.pcb.name + '.epcb2') === targetPcb));"
        "    if (h) b = h;"
        "  }"
        "  chosenUuid = b && b.pcb && b.pcb.uuid;"
        "  openedPcb = (b && b.pcb && b.pcb.name) || chosenUuid;"
        "} else if (proj && Array.isArray(proj.data) && proj.data[0] && proj.data[0].pcb) {"
        "  chosenUuid = proj.data[0].pcb.uuid;"
        "  openedPcb = proj.data[0].pcb.name || chosenUuid;"
        "}"
        "if (!chosenUuid) {"
        "  return { openedPcb: null, strict: " + strict_js + ", passed: false, violationCount: 0, violations: [], netCount: 0, noPcbLoaded: true };"
        "}"
        "const docTab = await eda.dmt_EditorControl.openDocument(chosenUuid);"
        "if (eda.dmt_EditorControl.waitForDocumentReady) {"
        "  try { await eda.dmt_EditorControl.waitForDocumentReady(docTab || chosenUuid); } catch (_) {}"
        "}"
        f"await new Promise((r) => setTimeout(r, {int(settle_ms)}));"
        f"const passed = await eda.pcb_Drc.check({strict_js}, false, false);"
        f"const verbose = passed ? [] : await eda.pcb_Drc.check({strict_js}, false, true);"
        "const nets = await eda.pcb_Net.getAllNetsName();"
        "const violations = Array.isArray(verbose) ? verbose : (verbose ? [verbose] : []);"
        "return {"
        "  openedPcb,"
        f"  strict: {strict_js},"
        "  passed: Boolean(passed),"
        "  violationCount: violations.length,"
        "  violations: violations.slice(0, 50),"
        "  netCount: Array.isArray(nets) ? nets.length : 0,"
        "  noPcbLoaded: false"
        "};"
    )


def probe_lceda_cli(
    lceda_bin: Optional[str | Path] = None,
    timeout_sec: int = 15,
    executor: Callable[[List[str], int], Tuple[int, str, str]] = _default_exec,
) -> Dict[str, Any]:
    """执行 `lceda-pro doctor`，返回本机嘉立创专业版 CLI 可用性与端点信息。"""
    binary = find_lceda_binary(lceda_bin)
    if not binary:
        return {
            "available": False,
            "binary": None,
            "status": "missing_cli",
            "message": "未找到 lceda-pro 可执行文件；请安装嘉立创 EDA 专业版 V4.1+ 并配置 PATH 或 LCEDA_PRO_BIN",
        }

    t0 = time.monotonic()
    try:
        rc, stdout, stderr = executor([str(binary), "doctor"], timeout_sec)
    except subprocess.TimeoutExpired:
        return {
            "available": False,
            "binary": str(binary),
            "status": "timeout",
            "elapsed_sec": round(time.monotonic() - t0, 3),
            "message": f"lceda-pro doctor 超时（>{timeout_sec}s）",
        }
    except OSError as exc:
        return {
            "available": False,
            "binary": str(binary),
            "status": "exec_error",
            "message": str(exc),
        }

    parsed = _parse_json_stdout(stdout)
    ok = rc == 0 and isinstance(parsed, dict) and parsed.get("ok") is True
    return {
        "available": ok,
        "binary": str(binary),
        "status": "ready" if ok else "doctor_failed",
        "returncode": rc,
        "elapsed_sec": round(time.monotonic() - t0, 3),
        "doctor": parsed.get("value") if isinstance(parsed, dict) else None,
        "stderr": stderr.strip()[:400] if stderr else "",
    }


def run_native_drc(
    project_path: Path | str,
    *,
    strict: bool = True,
    headless: bool = True,
    pcb_name: Optional[str] = None,
    lceda_bin: Optional[str | Path] = None,
    timeout_sec: int = 90,
    executor: Callable[[List[str], int], Tuple[int, str, str]] = _default_exec,
) -> Dict[str, Any]:
    """调用官方 `lceda-pro` CLI 执行原生无头 PCB DRC 门禁（Fail-Closed）。"""
    t0 = time.monotonic()
    binary = find_lceda_binary(lceda_bin)
    if not binary:
        return {
            "status": "blocked_missing_cli",
            "passed": False,
            "exit_code": 3,
            "strict": strict,
            "binary": None,
            "project_path": str(project_path),
            "message": "Fail-Closed 阻断：本机未找到 lceda-pro CLI，请通过 --lceda-bin 或 LCEDA_PRO_BIN 指定路径",
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    session_id: Optional[str] = None
    notes: List[str] = []

    with tempfile.TemporaryDirectory(prefix="lceda_bringup_drc_", ignore_cleanup_errors=True) as td:
        try:
            open_target, prep_note = _resolve_openable_project(Path(project_path), Path(td))
            if prep_note:
                notes.append(prep_note)
        except (FileNotFoundError, ValueError) as exc:
            return {
                "status": "invalid_input",
                "passed": False,
                "exit_code": 3,
                "strict": strict,
                "binary": str(binary),
                "project_path": str(project_path),
                "message": str(exc),
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }

        try:
            # 1. 打开无头会话
            open_cmd = [
                str(binary),
                "open",
                "--path",
                str(open_target),
                "--headless",
                "true" if headless else "false",
            ]
            rc_open, out_open, err_open = executor(open_cmd, min(timeout_sec, 60))
            open_json = _parse_json_stdout(out_open)
            if rc_open != 0 or not open_json or open_json.get("ok") is not True:
                return {
                    "status": "open_failed",
                    "passed": False,
                    "exit_code": 3,
                    "strict": strict,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "notes": notes,
                    "message": "Fail-Closed 阻断：lceda-pro open 打开工程失败",
                    "raw_response": open_json or out_open[:600],
                    "stderr": err_open.strip()[:400],
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            val_open = open_json.get("value") if isinstance(open_json.get("value"), dict) else {}
            session_id = str(val_open.get("sessionId") or "")
            if not session_id:
                return {
                    "status": "open_failed",
                    "passed": False,
                    "exit_code": 3,
                    "strict": strict,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "notes": notes,
                    "message": "Fail-Closed 阻断：lceda-pro open 未返回有效 sessionId",
                    "raw_response": open_json,
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            # 2. 调用原生 PCB_Drc.check()
            drc_code = _build_drc_invoke_js(strict=strict, pcb_name=pcb_name)
            invoke_cmd = [
                str(binary),
                "invoke",
                "--session",
                session_id,
                "--ext-uuid",
                "eda",
                "--timeout",
                str(int(timeout_sec * 1000)),
                "--code",
                drc_code,
            ]
            rc_inv, out_inv, err_inv = executor(invoke_cmd, timeout_sec + 10)
            inv_json = _parse_json_stdout(out_inv)
            if rc_inv != 0 or not inv_json or inv_json.get("ok") is not True:
                return {
                    "status": "invoke_failed",
                    "passed": False,
                    "exit_code": 3,
                    "strict": strict,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "session_id": session_id,
                    "notes": notes,
                    "message": "Fail-Closed 阻断：lceda-pro invoke 执行 PCB_Drc.check 失败",
                    "raw_response": inv_json or out_inv[:600],
                    "stderr": err_inv.strip()[:400],
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            drc_val = inv_json.get("value") if isinstance(inv_json.get("value"), dict) else {}
            if drc_val.get("noPcbLoaded"):
                return {
                    "status": "no_pcb_loaded",
                    "passed": False,
                    "exit_code": 3,
                    "strict": strict,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "notes": notes,
                    "message": "Fail-Closed 阻断：工程中未加载到可校验的 PCB 文档（请确认 .eprj3 索引结构有效）",
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }
            violations_raw = drc_val.get("violations", [])
            if isinstance(violations_raw, list) and violations_raw and all(isinstance(v, dict) and "count" in v for v in violations_raw):
                total_violations = sum(int(v.get("count", 0) or 0) for v in violations_raw)
                violation_summaries = [
                    f"{v.get('name', 'DRC')} ({int(v.get('count', 0) or 0)})"
                    for v in violations_raw
                ]
            else:
                total_violations = int(drc_val.get("violationCount", 0))
                violation_summaries = [str(v)[:160] for v in (violations_raw if isinstance(violations_raw, list) else [])[:10]]
            drc_passed = drc_val.get("passed") is True and total_violations == 0
            return {
                "status": "passed" if drc_passed else "failed_drc",
                "passed": drc_passed,
                "exit_code": 0 if drc_passed else 2,
                "strict": strict,
                "binary": str(binary),
                "project_path": str(project_path),
                "opened_pcb": drc_val.get("openedPcb"),
                "net_count": drc_val.get("netCount", 0),
                "violation_count": total_violations,
                "violation_summaries": violation_summaries,
                "violations": violations_raw,
                "notes": notes,
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }

        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "passed": False,
                "exit_code": 3,
                "strict": strict,
                "binary": str(binary),
                "project_path": str(project_path),
                "notes": notes,
                "message": f"Fail-Closed 阻断：原生 DRC 执行超时（>{timeout_sec}s）",
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }
        finally:
            if session_id:
                try:
                    executor(
                        [str(binary), "session", "close", "--session", session_id, "--destroy", "true"],
                        15,
                    )
                except Exception:
                    pass


def run_combined_gate(
    project_path: Path | str,
    *,
    strict: bool = True,
    pcb_name: Optional[str] = None,
    lceda_bin: Optional[str | Path] = None,
    timeout_sec: int = 90,
    executor: Callable[[List[str], int], Tuple[int, str, str]] = _default_exec,
) -> Dict[str, Any]:
    """一键联合门禁：串联「电路语义防呆体检（audit）」+「嘉立创原生严格 DRC（drc）」，任一阻断即返回非零退出码。"""
    proj = load_project(project_path, pcb_name=pcb_name)
    audit = run_circuit_audit(proj)
    drc = run_native_drc(
        project_path,
        strict=strict,
        pcb_name=pcb_name,
        lceda_bin=lceda_bin,
        timeout_sec=timeout_sec,
        executor=executor,
    )
    audit_ok = bool(audit["summary"]["passed_no_p0"])
    drc_ok = bool(drc["passed"])
    gate_passed = audit_ok and drc_ok
    exit_code = 0 if gate_passed else (2 if (not audit_ok or drc.get("exit_code") == 2) else 3)
    return {
        "gate_passed": gate_passed,
        "exit_code": exit_code,
        "audit_passed_no_p0": audit_ok,
        "native_drc_passed": drc_ok,
        "audit": audit,
        "native_drc": drc,
    }
