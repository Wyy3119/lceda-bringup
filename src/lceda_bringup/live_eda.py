"""嘉立创 EDA 专业版原生画布联动模块（`lceda-bringup live` & MCP `lceda_eda_focus`）。

直接通过官方 `lceda-pro` CLI + `eda.*` 扩展 API 操控真正的嘉立创 EDA 专业版界面：
1. 无头或可视化（`--keep-open`）打开 `.eprj3` / `.eprj2` / `.eprj` / `.epro2` 工程与目标 PCB；
2. 智能图层净化（保留顶/底/内层走线、丝印、板框与多层过孔，隐藏 3D 外壳/机械/辅助文档图层）；
3. 联动 `trace_fault` 本地网表反查结果，原生调用 `eda.pcb_Net.highlightNet()` 高亮故障网络，
   并调用 `eda.pcb_SelectControl.doSelectPrimitives()` + `zoomToSelectedPrimitives()` 锁定嫌疑器件；
4. 可选调用 `eda.dmt_EditorControl.getCurrentRenderedAreaImage()` 导出原生画布高清 PNG 快照，
   或调用 `eda.pcb_ManufactureData.get3DFile()` 导出真实 `.obj` / `.step` 三维模型；
5. 非 `--keep-open` 模式下，`finally` 始终执行 `session close --destroy true` 清理后台会话。
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .drc_runner import (
    _default_exec,
    _parse_json_stdout,
    _resolve_openable_project,
    find_lceda_binary,
)
from .fault_tracer import trace_fault
from .project_loader import load_project

_VALID_ZOOM_MODES = ("overview", "focus")
_VALID_3D_FORMATS = ("obj", "step")


def _dedup_strings(items: Sequence[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in items:
        s = str(raw).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def build_live_focus_js(
    *,
    pcb_name: Optional[str] = None,
    nets: Sequence[str] = (),
    designators: Sequence[str] = (),
    declutter_layers: bool = True,
    zoom_mode: str = "overview",
    snapshot_path: Optional[Path | str] = None,
    export_3d_path: Optional[Path | str] = None,
    export_3d_format: str = "obj",
    settle_ms: int = 2000,
) -> str:
    """构造在嘉立创 EDA 专业版编辑器上下文中运行的画布聚焦、高亮与导出脚本。"""
    if zoom_mode not in _VALID_ZOOM_MODES:
        raise ValueError(f"不支持的 zoom_mode: {zoom_mode}（可选 {_VALID_ZOOM_MODES}）")
    fmt_3d = export_3d_format.lower()
    if fmt_3d not in _VALID_3D_FORMATS:
        raise ValueError(f"不支持的 export_3d_format: {export_3d_format}（可选 {_VALID_3D_FORMATS}）")

    pcb_filter_js = json.dumps(pcb_name or "", ensure_ascii=False)
    nets_js = json.dumps(_dedup_strings(nets), ensure_ascii=False)
    desigs_js = json.dumps([d.upper() for d in _dedup_strings(designators)], ensure_ascii=False)
    declutter_js = "true" if declutter_layers else "false"
    zoom_js = json.dumps(zoom_mode)
    snap_js = json.dumps(Path(snapshot_path).resolve().as_posix() if snapshot_path else "", ensure_ascii=False)
    out3d_js = json.dumps(Path(export_3d_path).resolve().as_posix() if export_3d_path else "", ensure_ascii=False)
    fmt3d_js = json.dumps(fmt_3d)
    name3d_js = json.dumps(Path(export_3d_path).stem if export_3d_path else "board_3d", ensure_ascii=False)

    return (
        f"const targetPcb = {pcb_filter_js};"
        f"const wantNets = {nets_js};"
        f"const wantDesigs = {desigs_js};"
        f"const declutter = {declutter_js};"
        f"const zoomMode = {zoom_js};"
        f"const snapUri = {snap_js};"
        f"const out3dUri = {out3d_js};"
        f"const fmt3d = {fmt3d_js};"
        f"const name3d = {name3d_js};"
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
        "    const h = pcbs.find((x) => x && (x.name === targetPcb || (x.name + '.epcb2') === targetPcb || (x.name || '').includes(targetPcb)));"
        "    if (h) c = h;"
        "  }"
        "  chosenUuid = c && c.uuid;"
        "  openedPcb = (c && c.name) || chosenUuid;"
        "} else if (boards.length > 0) {"
        "  let b = boards[0];"
        "  if (targetPcb) {"
        "    const h = boards.find((x) => x && x.pcb && (x.pcb.name === targetPcb || (x.pcb.name + '.epcb2') === targetPcb || (x.pcb.name || '').includes(targetPcb)));"
        "    if (h) b = h;"
        "  }"
        "  chosenUuid = b && b.pcb && b.pcb.uuid;"
        "  openedPcb = (b && b.pcb && b.pcb.name) || chosenUuid;"
        "} else if (proj && Array.isArray(proj.data) && proj.data[0] && proj.data[0].pcb) {"
        "  chosenUuid = proj.data[0].pcb.uuid;"
        "  openedPcb = proj.data[0].pcb.name || chosenUuid;"
        "}"
        "if (!chosenUuid) {"
        "  return { noPcbLoaded: true, openedPcb: null };"
        "}"
        "const docTab = await eda.dmt_EditorControl.openDocument(chosenUuid);"
        "if (eda.dmt_EditorControl.waitForDocumentReady) {"
        "  try { await eda.dmt_EditorControl.waitForDocumentReady(docTab || chosenUuid); } catch (_) {}"
        "}"
        "await new Promise((r) => setTimeout(r, 1200));"
        "let hiddenLayers = 0, visibleLayers = 0;"
        "if (declutter && eda.pcb_Layer && eda.pcb_Layer.getAllLayers) {"
        "  const allLayers = (await eda.pcb_Layer.getAllLayers()) || [];"
        "  for (const l of allLayers) {"
        "    const lid = l && l.id;"
        "    if (typeof lid !== 'number') continue;"
        "    const ltype = String(l.type || '').toUpperCase();"
        "    const keepCore = (lid === 1 || lid === 2 || lid === 3 || lid === 4 || lid === 11 || lid === 12);"
        "    const keepInner = (lid >= 15 && (ltype === 'SIGNAL' || ltype === 'PLANE') && l.layerStatus === 1);"
        "    try {"
        "      if (keepCore || keepInner) {"
        "        if (eda.pcb_Layer.setLayerVisible) await eda.pcb_Layer.setLayerVisible(lid);"
        "        visibleLayers++;"
        "      } else {"
        "        if (eda.pcb_Layer.setLayerInvisible) await eda.pcb_Layer.setLayerInvisible(lid);"
        "        hiddenLayers++;"
        "      }"
        "    } catch (_) {}"
        "  }"
        "}"
        "try { if (eda.pcb_Net && eda.pcb_Net.unhighlightAllNets) await eda.pcb_Net.unhighlightAllNets(); } catch (_) {}"
        "try { if (eda.pcb_SelectControl && eda.pcb_SelectControl.clearSelected) await eda.pcb_SelectControl.clearSelected(); } catch (_) {}"
        "const allNets = (eda.pcb_Net && eda.pcb_Net.getAllNetsName) ? ((await eda.pcb_Net.getAllNetsName()) || []) : [];"
        "const netLowerMap = new Map();"
        "for (const n of allNets) { const k = String(n || '').toUpperCase(); if (!netLowerMap.has(k)) netLowerMap.set(k, n); }"
        "const highlightedNets = [];"
        "for (const req of wantNets) {"
        "  const matched = allNets.includes(req) ? req : netLowerMap.get(String(req).toUpperCase());"
        "  if (matched && !highlightedNets.includes(matched)) {"
        "    try {"
        "      await eda.pcb_Net.highlightNet(matched);"
        "      highlightedNets.push(matched);"
        "    } catch (_) {}"
        "  }"
        "}"
        "const comps = (eda.pcb_PrimitiveComponent && eda.pcb_PrimitiveComponent.getAll) ? ((await eda.pcb_PrimitiveComponent.getAll()) || []) : [];"
        "const selectedPids = [];"
        "const selectedDesigs = [];"
        "if (wantDesigs.length > 0) {"
        "  const wantSet = new Set(wantDesigs);"
        "  for (const c of comps) {"
        "    if (!c) continue;"
        "    const d = String((c.getState_Designator ? c.getState_Designator() : c.designator) || '').toUpperCase();"
        "    const pid = c.getState_PrimitiveId ? c.getState_PrimitiveId() : c.primitiveId;"
        "    if (d && pid && wantSet.has(d)) {"
        "      selectedPids.push(pid);"
        "      if (!selectedDesigs.includes(d)) selectedDesigs.push(d);"
        "    }"
        "  }"
        "}"
        "let zoomApplied = 'none';"
        "if (selectedPids.length > 0 && eda.pcb_SelectControl && eda.pcb_SelectControl.doSelectPrimitives) {"
        "  try { await eda.pcb_SelectControl.doSelectPrimitives(selectedPids); } catch (_) {}"
        "}"
        "if (zoomMode === 'focus' && selectedPids.length > 0 && eda.dmt_EditorControl.zoomToSelectedPrimitives) {"
        "  try { await eda.dmt_EditorControl.zoomToSelectedPrimitives(); zoomApplied = 'selected'; } catch (_) {}"
        "} else if (eda.pcb_Document && eda.pcb_Document.zoomToBoardOutline) {"
        "  try { await eda.pcb_Document.zoomToBoardOutline(); zoomApplied = 'board_outline'; } catch (_) {}"
        "} else if (eda.dmt_EditorControl.zoomToAllPrimitives) {"
        "  try { await eda.dmt_EditorControl.zoomToAllPrimitives(); zoomApplied = 'all_primitives'; } catch (_) {}"
        "}"
        f"await new Promise((r) => setTimeout(r, {int(settle_ms)}));"
        "let snapshotSaved = false, snapshotBytes = 0;"
        "if (snapUri) {"
        "  const blob = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(docTab || chosenUuid);"
        "  if (blob) {"
        "    await eda.sys_FileSystem.saveFileToFileSystem(snapUri, blob, undefined, true);"
        "    snapshotSaved = true;"
        "    snapshotBytes = blob.size || 0;"
        "  }"
        "}"
        "let model3dSaved = false, model3dBytes = 0, model3dName = '';"
        "if (out3dUri) {"
        "  const f3d = await eda.pcb_ManufactureData.get3DFile(name3d, fmt3d, ['Component Model'], 'Outfit', true);"
        "  if (f3d) {"
        "    await eda.sys_FileSystem.saveFileToFileSystem(out3dUri, f3d, undefined, true);"
        "    model3dSaved = true;"
        "    model3dBytes = f3d.size || 0;"
        "    model3dName = f3d.name || '';"
        "  }"
        "}"
        "return {"
        "  noPcbLoaded: false,"
        "  openedPcb,"
        "  tabId: docTab || chosenUuid,"
        "  componentCount: comps.length,"
        "  netCount: allNets.length,"
        "  visibleLayers,"
        "  hiddenLayers,"
        "  highlightedNets,"
        "  selectedDesignators: selectedDesigs,"
        "  zoomApplied,"
        "  snapshotSaved,"
        "  snapshotBytes,"
        "  model3dSaved,"
        "  model3dBytes,"
        "  model3dName"
        "};"
    )


def run_live_focus(
    project_path: Path | str,
    *,
    symptom: Optional[str] = None,
    nets: Sequence[str] = (),
    designators: Sequence[str] = (),
    pcb_name: Optional[str] = None,
    declutter_layers: bool = True,
    zoom_mode: str = "overview",
    snapshot_path: Optional[Path | str] = None,
    export_3d_path: Optional[Path | str] = None,
    export_3d_format: str = "obj",
    keep_open: bool = False,
    lceda_bin: Optional[str | Path] = None,
    timeout_sec: int = 120,
    settle_ms: int = 2000,
    executor: Callable[[List[str], int], Tuple[int, str, str]] = _default_exec,
) -> Dict[str, Any]:
    """联动本机嘉立创 EDA 专业版真实画布执行图层净化、故障网络高亮、器件定位及截图/3D 导出。"""
    t0 = time.monotonic()
    binary = find_lceda_binary(lceda_bin)
    if not binary:
        return {
            "ok": False,
            "status": "blocked_missing_cli",
            "exit_code": 3,
            "binary": None,
            "project_path": str(project_path),
            "message": "Fail-Closed 阻断：本机未找到 lceda-pro CLI，请通过 --lceda-bin 或 LCEDA_PRO_BIN 指定路径",
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    notes: List[str] = []
    merged_nets: List[str] = list(nets)
    merged_desigs: List[str] = list(designators)
    trace_summary: Optional[Dict[str, Any]] = None

    # 若指定自然语言故障现象，优先调用确定性网表引擎生成网络与嫌疑位号
    if symptom:
        try:
            proj = load_project(project_path, pcb_name=pcb_name)
            tr = trace_fault(proj, symptom, limit=6)
            trace_summary = {
                "query": tr["query"],
                "primary_mode": tr["primary_mode"],
                "target_nets": tr["target_nets"][:6],
                "top_suspects": [s["designator"] for s in tr["ranked_suspects"][:6]],
            }
            merged_nets.extend(tr["target_nets"][:6])
            merged_desigs.extend(tr["highlight_designators"][:6])
        except Exception as exc:
            notes.append(f"本地离线网表预解析跳过（将以原生软件直接打开并应用显式网络/位号）：{exc}")

    merged_nets = _dedup_strings(merged_nets)
    merged_desigs = _dedup_strings(merged_desigs)

    # 若需要截图或导出 3D，预先创建目标父目录
    resolved_snap: Optional[Path] = None
    if snapshot_path:
        resolved_snap = Path(snapshot_path).resolve()
        resolved_snap.parent.mkdir(parents=True, exist_ok=True)
    resolved_3d: Optional[Path] = None
    if export_3d_path:
        resolved_3d = Path(export_3d_path).resolve()
        resolved_3d.parent.mkdir(parents=True, exist_ok=True)

    session_id: Optional[str] = None
    with tempfile.TemporaryDirectory(prefix="lceda_bringup_live_", ignore_cleanup_errors=True) as td:
        try:
            open_target, prep_note = _resolve_openable_project(Path(project_path), Path(td))
            if prep_note:
                notes.append(prep_note)
        except (FileNotFoundError, ValueError) as exc:
            return {
                "ok": False,
                "status": "invalid_input",
                "exit_code": 3,
                "binary": str(binary),
                "project_path": str(project_path),
                "message": str(exc),
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }

        try:
            open_cmd = [
                str(binary),
                "open",
                "--path",
                str(open_target),
                "--headless",
                "false" if keep_open else "true",
            ]
            rc_open, out_open, err_open = executor(open_cmd, min(timeout_sec, 60))
            open_json = _parse_json_stdout(out_open)
            if rc_open != 0 or not open_json or open_json.get("ok") is not True:
                return {
                    "ok": False,
                    "status": "open_failed",
                    "exit_code": 3,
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
                    "ok": False,
                    "status": "open_failed",
                    "exit_code": 3,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "notes": notes,
                    "message": "Fail-Closed 阻断：lceda-pro open 未返回有效 sessionId",
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            js_code = build_live_focus_js(
                pcb_name=pcb_name,
                nets=merged_nets,
                designators=merged_desigs,
                declutter_layers=declutter_layers,
                zoom_mode=zoom_mode,
                snapshot_path=resolved_snap,
                export_3d_path=resolved_3d,
                export_3d_format=export_3d_format,
                settle_ms=settle_ms,
            )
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
                js_code,
            ]
            rc_inv, out_inv, err_inv = executor(invoke_cmd, timeout_sec + 15)
            inv_json = _parse_json_stdout(out_inv)
            if rc_inv != 0 or not inv_json or inv_json.get("ok") is not True:
                return {
                    "ok": False,
                    "status": "invoke_failed",
                    "exit_code": 3,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "session_id": session_id,
                    "notes": notes,
                    "message": "Fail-Closed 阻断：lceda-pro invoke 执行画布联动失败",
                    "raw_response": inv_json or out_inv[:600],
                    "stderr": err_inv.strip()[:400],
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            val = inv_json.get("value") if isinstance(inv_json.get("value"), dict) else {}
            if val.get("noPcbLoaded"):
                return {
                    "ok": False,
                    "status": "no_pcb_loaded",
                    "exit_code": 3,
                    "binary": str(binary),
                    "project_path": str(project_path),
                    "notes": notes,
                    "message": "Fail-Closed 阻断：工程中未加载到可用的 PCB 文档",
                    "elapsed_sec": round(time.monotonic() - t0, 3),
                }

            resolved_3d_out: Optional[Path] = None
            extracted_3d_files: List[str] = []
            if resolved_3d and val.get("model3dSaved") and resolved_3d.exists():
                resolved_3d_out = resolved_3d
                # 嘉立创 get3DFile(..., 'obj') 实际返回 ZIP（内含 .obj + .mtl），若目标为 .obj 则自动解包到同目录
                if resolved_3d.suffix.lower() == ".obj" and zipfile.is_zipfile(resolved_3d):
                    zip_backup = resolved_3d.with_suffix(".obj.zip")
                    resolved_3d.replace(zip_backup)
                    try:
                        with zipfile.ZipFile(zip_backup, "r") as zf:
                            zf.extractall(resolved_3d.parent)
                            extracted_3d_files = zf.namelist()
                        # 若包内存在同名或首个 .obj，优先指向该文件
                        objs = [resolved_3d.parent / n for n in extracted_3d_files if n.lower().endswith(".obj")]
                        if objs and objs[0].exists():
                            resolved_3d_out = objs[0]
                    finally:
                        zip_backup.unlink(missing_ok=True)
                    notes.append(f"已自动将嘉立创 3D OBJ 归档解包为纯文本模型：{', '.join(extracted_3d_files)}")

            return {
                "ok": True,
                "status": "focused",
                "exit_code": 0,
                "binary": str(binary),
                "project_path": str(project_path),
                "keep_open": keep_open,
                "session_id": session_id if keep_open else None,
                "trace_summary": trace_summary,
                "opened_pcb": val.get("openedPcb"),
                "component_count": val.get("componentCount", 0),
                "net_count": val.get("netCount", 0),
                "visible_layers": val.get("visibleLayers", 0),
                "hidden_layers": val.get("hiddenLayers", 0),
                "highlighted_nets": val.get("highlightedNets", []),
                "selected_designators": val.get("selectedDesignators", []),
                "zoom_applied": val.get("zoomApplied", "none"),
                "snapshot_path": str(resolved_snap) if (resolved_snap and val.get("snapshotSaved")) else None,
                "snapshot_bytes": val.get("snapshotBytes", 0),
                "model_3d_path": str(resolved_3d_out) if resolved_3d_out else None,
                "model_3d_bytes": val.get("model3dBytes", 0),
                "model_3d_files": extracted_3d_files,
                "notes": notes,
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }

        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "status": "timeout",
                "exit_code": 3,
                "binary": str(binary),
                "project_path": str(project_path),
                "notes": notes,
                "message": f"Fail-Closed 阻断：画布联动执行超时（>{timeout_sec}s）",
                "elapsed_sec": round(time.monotonic() - t0, 3),
            }
        finally:
            if session_id and not keep_open:
                try:
                    executor(
                        [str(binary), "session", "close", "--session", session_id, "--destroy", "true"],
                        15,
                    )
                except Exception:
                    pass
