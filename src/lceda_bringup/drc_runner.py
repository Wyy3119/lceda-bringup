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
    """按优先级查找本机 `lceda-pro` 可执行文件：显式参数 → 环境变量 → PATH → 常见安装路径。"""
    candidates: List[str] = []
    if explicit_path:
        candidates.append(str(explicit_path))
    env_bin = os.environ.get("LCEDA_PRO_BIN", "").strip()
    if env_bin:
        candidates.append(env_bin)

    for item in candidates:
        p = Path(item)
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


def _resolve_openable_project(project_path: Path, tmp_dir: Path) -> Tuple[Path, Optional[str]]:
    """将输入路径解析为 `lceda-pro open --path` 可直接打开的工程路径（支持 .eprj3/.eprj2/.eprj 及 .epro2 临时解包）。"""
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
        # 若 .epro2 归档内未含 .eprj3 索引，检查 project.json 并生成最小索引或返回原路径
        proj_json = unpacked / "project.json"
        if proj_json.is_file():
            idx_path = unpacked / f"{target.stem}.eprj3"
            idx_path.write_text(proj_json.read_text(encoding="utf-8", errors="ignore"), encoding="utf-8")
            return idx_path, "已基于 .epro2 内 project.json 构造临时 .eprj3 索引"
        return target, "尝试直接将归档路径交由 lceda-pro 打开"

    raise ValueError(f"原生 DRC 门禁需要 .eprj3 / .eprj2 / .eprj / .epro2 工程路径，收到: {target}")


def _build_drc_invoke_js(strict: bool, pcb_name: Optional[str] = None, settle_ms: int = 2000) -> str:
    """构造在嘉立创 EDA 专业版编辑器上下文中运行的原生 PCB DRC 检查脚本。"""
    strict_js = "true" if strict else "false"
    pcb_filter = json.dumps(pcb_name or "", ensure_ascii=False)
    return (
        f"const targetPcb = {pcb_filter};"
        "const boards = await eda.dmt_Board.getAllBoardsInfo();"
        "let openedPcb = null;"
        "if (Array.isArray(boards) && boards.length > 0) {"
        "  let chosen = boards[0];"
        "  if (targetPcb) {"
        "    const hit = boards.find((b) => b && b.pcb && (b.pcb.name === targetPcb || (b.pcb.name + '.epcb2') === targetPcb));"
        "    if (hit) chosen = hit;"
        "  }"
        "  if (chosen && chosen.pcb && chosen.pcb.uuid) {"
        "    openedPcb = chosen.pcb.name || chosen.pcb.uuid;"
        "    await eda.dmt_EditorControl.openDocument(chosen.pcb.uuid);"
        f"    await new Promise((r) => setTimeout(r, {int(settle_ms)}));"
        "  }"
        "}"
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
        "  netCount: Array.isArray(nets) ? nets.length : 0"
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

    with tempfile.TemporaryDirectory(prefix="lceda_bringup_drc_") as td:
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
            drc_passed = drc_val.get("passed") is True and int(drc_val.get("violationCount", 0)) == 0
            return {
                "status": "passed" if drc_passed else "failed_drc",
                "passed": drc_passed,
                "exit_code": 0 if drc_passed else 2,
                "strict": strict,
                "binary": str(binary),
                "project_path": str(project_path),
                "opened_pcb": drc_val.get("openedPcb"),
                "net_count": drc_val.get("netCount", 0),
                "violation_count": int(drc_val.get("violationCount", 0)),
                "violations": drc_val.get("violations", []),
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
                        [str(binary), "session", "close", "--session", session_id, "--destroy"],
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
