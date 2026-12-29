"""原生扩展 (.eext) 审计引擎回归测试：校验打包完整性、核心规则与 getDocumentSource 补全逻辑。"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT_DIR = ROOT / "extension"
ENGINE_JS = EXT_DIR / "iframe" / "engine.js"
EEXT_PATH = EXT_DIR / "dist" / "lceda-bringup-mirror_v0.28.0.eext"


def _find_node() -> str | None:
    return shutil.which("node") or (r"D:\node.exe" if Path(r"D:\node.exe").is_file() else None)


class ExtensionPackageTest(unittest.TestCase):
    def test_eext_archive_and_manifest(self) -> None:
        self.assertTrue(EEXT_PATH.is_file(), f"缺少构建产物: {EEXT_PATH}")
        with zipfile.ZipFile(EEXT_PATH, "r") as zf:
            self.assertIsNone(zf.testzip())
            names = set(zf.namelist())
            for req in ("extension.json", "dist/index.js", "iframe/index.html", "images/logo.png", "README.md", "CHANGELOG.md"):
                self.assertIn(req, names)
            manifest = json.loads(zf.read("extension.json").decode("utf-8"))
            self.assertEqual(len(manifest["uuid"]), 32)
            self.assertEqual(manifest["entry"], "./dist/index")
            html = zf.read("iframe/index.html").decode("utf-8")
            self.assertNotIn("/* __INLINE_ENGINE_JS__ */", html)
            self.assertIn("window.BringupMirror", html)
            # Ensure official EasyEDA Pro IIFE globalName contract (no raw ESM export!)
            entry = zf.read("dist/index.js").decode("utf-8")
            self.assertIn("var edaEsbuildExportName =", entry)
            self.assertNotIn("export function", entry)
            self.assertNotIn("export default", entry)
            for menus in manifest["headerMenus"].values():
                for group in menus:
                    for item in group["menuItems"]:
                        fn = item["registerFn"]
                        self.assertIn(f"function {fn}", entry)

    def test_engine_rules_via_node(self) -> None:
        node = _find_node()
        if not node:
            self.skipTest("Node.js unavailable")
        script = r"""
const assert = require('assert');
const M = require(process.argv[2]);

// 1. Clean board -> 100/100 green
const clean = M.buildAuditResult({
  name: 'clean_board',
  components: [
    { id: 'u1', designator: 'U1', name: 'STM32F103', role: 'ic', x: 20, y: 20 },
    { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 21, y: 20 },
    { id: 'tp1', designator: 'TP1', name: 'TP', role: 'testpoint', x: 25, y: 20 },
  ],
  pads: [
    { id: 'p1', designator: 'U1', padNum: '1', net: '+3V3', x: 20, y: 20, w: 0.6, h: 0.6 },
    { id: 'p2', designator: 'C1', padNum: '1', net: '+3V3', x: 21, y: 20, w: 0.6, h: 0.6 },
    { id: 'p3', designator: 'C1', padNum: '2', net: 'GND', x: 22, y: 20, w: 0.6, h: 0.6 },
    { id: 'p4', designator: 'TP1', padNum: '1', net: '+3V3', x: 25, y: 20, w: 1.0, h: 1.0 },
  ],
  traces: [{ id: 't1', net: '+3V3', layer: 1, x1: 20, y1: 20, x2: 25, y2: 20, w: 0.4 }],
  vias: [],
  copperRegions: [],
  keepouts: [],
  outlineBbox: [0, 0, 50, 40],
  stackupOrder: [1, 2],
  drc: { executed: true, count: 0 },
});
assert.strictEqual(clean.score, 100);
assert.strictEqual(clean.verdict, 'pass');
assert.strictEqual(clean.counts.p0, 0);
assert.strictEqual(clean.counts.p1, 0);

// 1b. Native DRC > 0 must prevent green "可放心打样" verdict contradiction
const drcDirty = M.buildAuditResult({
  name: 'drc_dirty',
  components: [{ id: 'u1', designator: 'U1', name: 'STM32F103', role: 'ic', x: 20, y: 20 }],
  pads: [{ id: 'p1', designator: 'U1', padNum: '1', net: 'SIG1', x: 20, y: 20 }],
  traces: [], vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 50, 40], stackupOrder: [1, 2],
  drc: { executed: true, count: 1 },
});
assert.strictEqual(drcDirty.verdict, 'warn');
assert.ok(drcDirty.verdictText.includes('DRC'), 'verdictText must warn when native DRC > 0');

// 2. Shared CC + I2C missing pullup + BOOT0 floating + HS-07 split GND crossing via getDocumentSource()
const target = { copperRegions: [], keepouts: [], stackupOrder: [] };
const docSrc = [
  '{"type":"LAYER_PHYS","id":"[\\"LAYER_PHYS\\",1]"}||{"material":"COPPER","zIndex":1000}|',
  '{"type":"LAYER_PHYS","id":"[\\"LAYER_PHYS\\",15]"}||{"material":"COPPER","zIndex":1002}|',
  '{"type":"LAYER_PHYS","id":"[\\"LAYER_PHYS\\",2]"}||{"material":"COPPER","zIndex":1004}|',
  '{"type":"POUR","id":"pour1"}||{"netName":"GND","layerId":15,"path":[0,0,"L",0,1574.8,787.4,1574.8,787.4,0,0,0]}|',
  '{"type":"POUR","id":"pour2"}||{"netName":"GND","layerId":15,"path":[1181.1,0,"L",1181.1,1574.8,2362.2,1574.8,2362.2,0,1181.1,0]}|',
].join('\n');
M.supplementFromDocumentSource(docSrc, target);
assert.deepStrictEqual(target.stackupOrder, [1, 15, 2]);
assert.strictEqual(target.copperRegions.length, 2);

const bad = M.buildAuditResult({
  name: 'bad_ai_board',
  components: [
    { id: 'r1', designator: 'R1', name: '0603WAF5101T5E', mpn: '0603WAF5101T5E', x: 10, y: 10 },
    { id: 'u1', designator: 'U1', name: 'ESP32-S3', role: 'ic', x: 25, y: 20 },
  ],
  pads: [
    { id: 'p1', designator: 'R1', padNum: '1', net: 'USB_CC1', x: 10, y: 10 },
    { id: 'p2', designator: 'R1', padNum: '2', net: 'USB_CC2', x: 10, y: 11 },
    { id: 'p3', designator: 'R1', padNum: '3', net: 'GND', x: 11, y: 10 },
    { id: 'p4', designator: 'U1', padNum: '1', net: 'I2C_SDA', x: 25, y: 20 },
    { id: 'p5', designator: 'U1', padNum: '2', net: 'BOOT0', x: 25, y: 21 },
  ],
  traces: [
    { id: 'tr1', net: 'PCIE_TX0_P', layer: 1, x1: 10, y1: 20, x2: 40, y2: 20, w: 0.15 },
  ],
  vias: [],
  copperRegions: target.copperRegions,
  keepouts: target.keepouts,
  outlineBbox: [0, 0, 60, 40],
  stackupOrder: target.stackupOrder,
  drc: { executed: true, count: 0 },
});
const ruleIds = new Set(bad.findings.map(f => f.ruleId));
assert.strictEqual(bad.verdict, 'block');
assert.ok(ruleIds.has('IF-04'), 'missing IF-04');
assert.ok(ruleIds.has('IF-02'), 'missing IF-02');
assert.ok(ruleIds.has('MCU-01'), 'missing MCU-01');
assert.ok(ruleIds.has('HS-07'), 'missing HS-07 split GND crossing');
assert.strictEqual(bad.stats.planeCheckActive, true);
assert.strictEqual(M.decodeOhm('0603WAF5101T5E'), 5100);
assert.strictEqual(M.decodeOhm('RC0603FR-075K1L'), 5100);
assert.strictEqual(M.decodeOhm('5.1kΩ'), 5100);
assert.strictEqual(M.decodeOhm('RMC06035.1K5%N'), 5100);
assert.strictEqual(M.decodeOhm('AC0603DR-07470RL'), 470);

// 3. Regression: short <0.4mm jog connecting OSC_IN to pad must NOT trigger fake HS-06 stub
const oscOk = M.buildAuditResult({
  name: 'osc_jog_ok',
  components: [{ id: 'y1', designator: 'Y1', name: '8MHz', role: 'crystal', x: 20, y: 20 }],
  pads: [
    { id: 'yp1', designator: 'Y1', padNum: '1', net: 'OSC_IN', x: 20, y: 20, w: 0.9, h: 0.9 },
    { id: 'cp1', designator: 'C5', padNum: '1', net: 'OSC_IN', x: 25, y: 20, w: 0.8, h: 0.8 },
  ],
  traces: [
    { id: 'jog', net: 'OSC_IN', layer: 1, x1: 20, y1: 20, x2: 20.3, y2: 20, w: 0.2 },
    { id: 'main', net: 'OSC_IN', layer: 1, x1: 20.3, y1: 20, x2: 25, y2: 20, w: 0.2 },
  ],
  vias: [],
  copperRegions: [],
  keepouts: [],
  outlineBbox: [0, 0, 50, 40],
  stackupOrder: [1, 2],
  drc: { executed: true, count: 0 },
});
assert.ok(!oscOk.findings.some(f => f.ruleId === 'HS-06'), 'short jog caused fake HS-06 stub');

// 4. True dangling stub still caught
const oscStub = M.buildAuditResult({
  name: 'osc_true_stub',
  components: [{ id: 'y1', designator: 'Y1', name: '8MHz', role: 'crystal', x: 20, y: 20 }],
  pads: [{ id: 'yp1', designator: 'Y1', padNum: '1', net: 'OSC_IN', x: 20, y: 20, w: 0.9, h: 0.9 }],
  traces: [{ id: 'stub', net: 'OSC_IN', layer: 1, x1: 20, y1: 20, x2: 24, y2: 20, w: 0.2 }],
  vias: [],
  copperRegions: [],
  keepouts: [],
  outlineBbox: [0, 0, 50, 40],
  stackupOrder: [1, 2],
  drc: { executed: true, count: 0 },
});
assert.ok(oscStub.findings.some(f => f.ruleId === 'HS-06'), 'true stub was missed');

// 5. v0.9.0 real-board blind-test regressions (domain signal, 1-hop I2C, bare DP/DM, XTAL-01, POUR-01, STACK-01)
const v09 = M.buildAuditResult({
  name: 'v09_regressions',
  components: [
    { id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 20, y: 20 },
    { id: 'r39', designator: 'R39', name: '22Ω', value: '22Ω', role: 'resistor', x: 22, y: 20 },
    { id: 'r37', designator: 'R37', name: '4.7kΩ', value: '4.7kΩ', role: 'resistor', x: 24, y: 20 },
    { id: 'x1', designator: 'X1', name: '12MHz', role: 'crystal', x: 32, y: 20 },
  ],
  pads: [
    { id: 'p1', designator: 'U1', padNum: '1', net: 'I2C_SCL_1V8', x: 20, y: 20 },
    { id: 'p2', designator: 'R39', padNum: '1', net: 'I2C_SCL_1V8', x: 22, y: 20 },
    { id: 'p3', designator: 'R39', padNum: '2', net: '$N1', x: 22.5, y: 20 },
    { id: 'p4', designator: 'R37', padNum: '1', net: '$N1', x: 24, y: 20 },
    { id: 'p5', designator: 'R37', padNum: '2', net: '+3V3', x: 24.5, y: 20 },
    { id: 'p6', designator: 'X1', padNum: '1', net: 'XTAL1', x: 32, y: 20 },
    { id: 'p7', designator: 'U1', padNum: '2', net: 'XTAL1', x: 20, y: 21 },
    { id: 'p8', designator: 'U1', padNum: '3', net: 'DP1', x: 20, y: 22 },
    { id: 'p9', designator: 'U1', padNum: '4', net: 'DM1', x: 20, y: 23 },
  ],
  traces: [
    { id: 'td1', net: 'DP1', layer: 1, x1: 20, y1: 22, x2: 30, y2: 22, w: 0.2 },
    { id: 'td2', net: 'DM1', layer: 1, x1: 20, y1: 23, x2: 26, y2: 23, w: 0.2 },
  ],
  vias: [],
  copperRegions: [{ net: 'GND', layer: 15, kind: 'pour', rings: [[[0,0],[10,0],[10,10],[0,10]]], bbox: [0,0,10,10] }],
  keepouts: [],
  outlineBbox: [0, 0, 50, 40],
  stackupOrder: [1, 2],
  drc: { executed: true, count: 0 },
});
const v09Ids = new Set(v09.findings.map(f => f.ruleId));
assert.ok(!v09.findings.some(f => f.ruleId === 'PWR-01' && f.target.includes('I2C_SCL_1V8')), 'domain signal misclassified as power');
assert.ok(!v09.findings.some(f => f.ruleId === 'IF-02'), '1-hop 22ohm series resistor pullup missed');
assert.ok(v09Ids.has('IF-01'), 'bare DP1/DM1 USB diff pair missed');
assert.ok(v09Ids.has('XTAL-01'), 'XTAL-01 missing');
assert.ok(v09Ids.has('POUR-01'), 'POUR-01 missing');
assert.ok(v09Ids.has('STACK-01'), 'STACK-01 missing');

// 6. v0.10.0 regressions: ETH_3V3 power rail excluded from HS-02, POUR-02 dead GND island, renderAiFixPrompt
const v10 = M.buildAuditResult({
  name: 'v10_regressions',
  components: [
    { id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 20, y: 20 },
    { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 45, y: 20 },
  ],
  pads: [
    { id: 'p1', designator: 'U1', padNum: '1', net: 'ETH_3V3', x: 20, y: 20 },
    { id: 'p2', designator: 'C1', padNum: '1', net: 'ETH_3V3', x: 45, y: 20 },
    { id: 'p3', designator: 'C1', padNum: '2', net: 'GND', x: 46, y: 20 },
  ],
  traces: [],
  vias: [{ id: 'v1', net: 'ETH_3V3', x: 30, y: 20, d: 0.6 }, { id: 'vg', net: 'GND', x: 2, y: 2, d: 0.6 }],
  copperRegions: [
    { net: 'GND', layer: 1, kind: 'poured', rings: [[[10, 10], [16, 10], [16, 16], [10, 16]]], bbox: [10, 10, 16, 16] },
    { net: 'GND', layer: 2, kind: 'poured', rings: [[[10, 10], [16, 10], [16, 16], [10, 16]]], bbox: [10, 10, 16, 16] },
  ],
  keepouts: [],
  outlineBbox: [0, 0, 50, 40],
  stackupOrder: [1, 2],
  drc: { executed: true, count: 1, summaries: ['Netlist Error (1) — Import Changes mismatch'] },
});
assert.ok(!v10.findings.some(f => f.ruleId === 'HS-02' && f.nets.includes('ETH_3V3')), 'ETH_3V3 power rail leaked into HS-02');
const p2List = v10.findings.filter(f => f.ruleId === 'POUR-02');
assert.strictEqual(p2List.length, 1, 'same-XY L1/L2 POUR-02 islands must merge');
assert.ok(p2List[0].title.includes('L1/L2'), 'merged POUR-02 title should list L1/L2');
const aiPrompt = M.renderAiFixPrompt(v10);
assert.ok(aiPrompt.includes('POUR-02') && aiPrompt.includes('全部重建') && aiPrompt.includes('Netlist Error (1)') && aiPrompt.includes('U1.1') && aiPrompt.includes('备份'), 'AI fix prompt missing v0.10.2 details');

// 7. v0.11.0 transactional preview -> rollback -> commit contract test (mock EDA API)
(async () => {
  const state = {
    vias: new Map(),
    comps: new Map([['c1', { id: 'c1', x: 45 / M.MIL_TO_MM, y: 20 / M.MIL_TO_MM, rot: 90, locked: true }]]),
    rebuilt: 0,
    saved: 0,
  };
  const mockEda = {
    pcb_PrimitiveVia: {
      create: async (net, x, y) => { const id = 'via_' + (state.vias.size + 1); state.vias.set(id, { net, x, y }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { for (const id of ids) state.vias.delete(id); return true; },
    },
    pcb_PrimitiveComponent: {
      get: async (id) => {
        const c = state.comps.get(id);
        return { getState_X: () => c.x, getState_Y: () => c.y, getState_Rotation: () => c.rot, getState_PrimitiveLock: () => c.locked };
      },
      modify: async (id, opts) => {
        const c = state.comps.get(id);
        if (opts.x != null) c.x = opts.x;
        if (opts.y != null) c.y = opts.y;
        if (opts.rotation != null) c.rot = opts.rotation;
        if (opts.primitiveLock != null) c.locked = opts.primitiveLock;
        return true;
      },
    },
    pcb_PrimitivePour: { rebuildAllCopperRegions: async () => { state.rebuilt++; return []; } },
    pcb_Drc: { check: async () => true },
    pcb_Document: { save: async () => { state.saved++; return true; } },
    pcb_SelectControl: { doSelectPrimitives: async () => true, clearSelected: async () => true },
    pcb_Net: { unhighlightAllNets: async () => true },
  };
  const origBoard = {
    name: 'tx_test',
    components: [{ id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 20, y: 20 }, { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 45, y: 20 }],
    pads: [{ id: 'p1', designator: 'U1', padNum: '1', net: 'ETH_3V3', x: 20, y: 20 }, { id: 'p2', designator: 'C1', padNum: '1', net: 'ETH_3V3', x: 45, y: 20 }, { id: 'p3', designator: 'C1', padNum: '2', net: 'GND', x: 46, y: 20 }],
    traces: [],
    vias: [{ id: 'vhs', net: 'CLK_100M', x: 30, y: 30, d: 0.6 }, { id: 'vg', net: 'GND', x: 2, y: 2, d: 0.6 }],
    copperRegions: [{ net: 'GND', layer: 1, kind: 'poured', rings: [[[10, 10], [16, 10], [16, 16], [10, 16]]], bbox: [10, 10, 16, 16] }],
    keepouts: [],
    outlineBbox: [0, 0, 60, 40],
    stackupOrder: [1, 2],
    drc: { executed: true, count: 0, summaries: [] },
  };
  const origX = state.comps.get('c1').x;
  const tx = await M.applyPreviewFixes(M.buildAuditResult(origBoard), origBoard, mockEda);
  assert.strictEqual(tx.createdViaIds.length, 2, 'should add 2 GND vias (HS-02 + POUR-02)');
  assert.strictEqual(tx.movedComponents.length, 1, 'should preview-unlock and move locked C1 near U1.1');
  assert.strictEqual(tx.movedComponents[0].wasLocked, true);
  assert.strictEqual(state.saved, 0, 'preview MUST NOT auto-save');
  assert.ok(state.comps.get('c1').x !== origX, 'C1 should have moved in preview');
  const rb = await M.rollbackPreviewFixes(tx, mockEda);
  assert.strictEqual(rb.deletedVias, 2, 'rollback must delete both created vias');
  assert.strictEqual(rb.restoredComps, 1, 'rollback must restore moved C1');
  assert.strictEqual(state.vias.size, 0, 'all temp vias must be gone after rollback');
  assert.strictEqual(state.comps.get('c1').x, origX, 'C1 must return to exact original coordinate');
  assert.strictEqual(state.comps.get('c1').locked, true, 'C1 must be re-locked on rollback');
  // 8. v0.11.2 per-step DRC guard MUST auto-undo any fix that worsens DRC (e.g. moving C1 causes 1 -> 11)
  const worseningEda = Object.assign({}, mockEda, {
    pcb_Drc: {
      check: async () => (state.comps.get('c1').x !== origX ? [{ name: 'Clearance Error', count: 10 }] : true),
    },
  });
  const txGuard = await M.applyPreviewFixes(M.buildAuditResult(origBoard), origBoard, worseningEda);
  assert.strictEqual(txGuard.movedComponents.length, 0, 'move worsening DRC must be auto-reverted');
  assert.strictEqual(state.comps.get('c1').x, origX, 'C1 must stay at original position when DRC worsens');
  assert.strictEqual(state.comps.get('c1').locked, true, 'C1 lock must stay restored after auto-revert');
  assert.ok(txGuard.skipped.some(s => s.includes('DRC')), 'skipped note must explain auto-revert');
  assert.ok(txGuard.attempts.length >= 1, 'should log tried-and-reverted strategies');

  // 9. v0.12.0 coordinated POUR-02 strategy A (preserveSilos: false) + rollback restores preserveSilos: true
  const pourState = { preserveSilos: true };
  const pourEda = Object.assign({}, mockEda, {
    pcb_PrimitivePour: {
      getAll: async () => [{ getState_PrimitiveId: () => 'pour_gnd', getState_Net: () => 'GND', getState_PreserveSilos: () => pourState.preserveSilos }],
      modify: async (id, opts) => { if (opts.preserveSilos != null) pourState.preserveSilos = opts.preserveSilos; return true; },
      rebuildAllCopperRegions: async () => { state.rebuilt++; return []; },
    },
    pcb_PrimitiveLine: { create: async () => ({ getState_PrimitiveId: () => 'ln_1' }), delete: async () => true },
    pcb_PrimitiveComponent: Object.assign({}, mockEda.pcb_PrimitiveComponent, {
      getAllPinsByPrimitiveId: async () => [
        { getState_Net: () => 'ETH_3V3', getState_X: () => 22 / M.MIL_TO_MM, getState_Y: () => 20 / M.MIL_TO_MM },
        { getState_Net: () => 'GND', getState_X: () => 23 / M.MIL_TO_MM, getState_Y: () => 20 / M.MIL_TO_MM },
      ],
    }),
  });
  const txCoord = await M.applyPreviewFixes(M.buildAuditResult(origBoard), origBoard, pourEda);
  assert.strictEqual(txCoord.modifiedPours.length, 1, 'POUR-02 strategy A must disable preserveSilos');
  assert.strictEqual(pourState.preserveSilos, false);
  await M.rollbackPreviewFixes(txCoord, pourEda);
  assert.strictEqual(pourState.preserveSilos, true, 'rollback must restore preserveSilos: true');

  // 10. Regression tests: p.designator in XTAL-01/POUR-02 MH filter + HS-03 re-ID rollback & layer-flip via
  const mhBoard = {
    name: 'mh_and_xtal',
    components: [
      { id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 20, y: 20, layer: 1 },
      { id: 'y1', designator: 'Y1', name: '8MHz', role: 'crystal', x: 35, y: 20, layer: 1 },
      { id: 'mh1', designator: 'MH1', name: 'MountingHole_M3', role: 'other', x: 4, y: 3, layer: 1 },
    ],
    pads: [
      { id: 'p1', designator: 'U1', padNum: '1', net: 'OSC_IN', x: 20, y: 20, layer: 1 },
      { id: 'p2', designator: 'Y1', padNum: '1', net: 'OSC_IN', x: 35, y: 20, layer: 1 },
    ],
    traces: [], vias: [],
    copperRegions: [{ net: 'GND', layer: 1, kind: 'poured', rings: [[[1, 0], [7, 0], [7, 6], [1, 6]]], bbox: [1, 0, 7, 6] }],
    keepouts: [], outlineBbox: [0, 0, 50, 40], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  };
  const mhRes = M.buildAuditResult(mhBoard);
  assert.ok(!mhRes.findings.some(f => f.ruleId === 'POUR-02'), 'MH1 ring without hole field must not trigger POUR-02');
  assert.ok(mhRes.findings.some(f => f.ruleId === 'XTAL-01' && f.title.includes('过远')), 'XTAL-01 distance must use p.designator');

  // HS-03 multi-candidate rollback re-ID + layer-flip transition via (no duplicate lines!)
  let lnSeq = 0;
  const liveLines = new Map([['old_1', { net: 'ETH_3V3', layer: 1, x1: 45 / M.MIL_TO_MM, y1: 20 / M.MIL_TO_MM, x2: 47 / M.MIL_TO_MM, y2: 20 / M.MIL_TO_MM, w: 0.25 / M.MIL_TO_MM }]]);
  const liveVias = new Map();
  const capSt = { x: 45 / M.MIL_TO_MM, y: 20 / M.MIL_TO_MM, rot: 0, layer: 1, locked: false };
  let failTries = 0;
  const flipEda = {
    pcb_PrimitiveLine: {
      create: async (net, layer, x1, y1, x2, y2, w) => { const id = 'nl_' + (++lnSeq); liveLines.set(id, { net, layer, x1, y1, x2, y2, w }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { for (const id of ids) liveLines.delete(id); return true; },
    },
    pcb_PrimitiveVia: {
      create: async (net, x, y) => { const id = 'nv_' + (liveVias.size + 1); liveVias.set(id, { net, x, y }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { for (const id of ids) liveVias.delete(id); return true; },
    },
    pcb_PrimitiveComponent: {
      get: async () => ({ getState_X: () => capSt.x, getState_Y: () => capSt.y, getState_Rotation: () => capSt.rot, getState_Layer: () => capSt.layer, getState_PrimitiveLock: () => capSt.locked }),
      modify: async (id, opts) => {
        if (opts.x != null) capSt.x = opts.x;
        if (opts.y != null) capSt.y = opts.y;
        if (opts.rotation != null) capSt.rot = opts.rotation;
        if (opts.layer != null) capSt.layer = opts.layer;
        if (opts.primitiveLock != null) capSt.locked = opts.primitiveLock;
        return true;
      },
      getAllPinsByPrimitiveId: async () => [
        { getState_Net: () => 'ETH_3V3', getState_X: () => capSt.x, getState_Y: () => capSt.y },
        { getState_Net: () => 'GND', getState_X: () => capSt.x + 20, getState_Y: () => capSt.y },
      ],
    },
    pcb_PrimitivePour: { rebuildAllCopperRegions: async () => [] },
    pcb_Drc: {
      check: async () => {
        // Force all L1 attempts to fail so engine flips to L2 and inserts a transition via
        if (capSt.layer === 1 && capSt.x !== 45 / M.MIL_TO_MM) { failTries++; return [{ name: 'Short', count: 2 }]; }
        return true;
      },
    },
    pcb_SelectControl: { doSelectPrimitives: async () => true, clearSelected: async () => true },
    pcb_Net: { unhighlightAllNets: async () => true },
  };
  const flipBoard = {
    name: 'flip_test',
    components: [{ id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 20, y: 20, layer: 1 }, { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 45, y: 20, layer: 1 }],
    pads: [
      { id: 'p1', designator: 'U1', padNum: '1', net: 'ETH_3V3', x: 20, y: 20, layer: 1 },
      { id: 'p2', designator: 'C1', padNum: '1', net: 'ETH_3V3', x: 45, y: 20, layer: 1 },
      { id: 'p3', designator: 'C1', padNum: '2', net: 'GND', x: 46, y: 20, layer: 1 },
    ],
    traces: [{ id: 'old_1', net: 'ETH_3V3', layer: 1, x1: 45, y1: 20, x2: 47, y2: 20, w: 0.25 }],
    vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 60, 40], stackupOrder: [1, 2],
    drc: { executed: true, count: 0, summaries: [] },
  };
  const txFlip = await M.applyPreviewFixes(M.buildAuditResult(flipBoard), flipBoard, flipEda);
  assert.ok(failTries >= 1, 'should have tried L1 first and rolled back');
  assert.strictEqual(capSt.layer, 2, 'should have flipped C1 to bottom layer L2');
  assert.strictEqual(txFlip.deletedLines.length, 1, 'should have detached exactly 1 old trace (no duplicates)');
  assert.strictEqual(liveVias.size, 2, 'L2 flip must insert 1 ETH_3V3 transition via + 1 GND via');
  assert.strictEqual(liveLines.size, 3, 'L2 flip must have 2 ETH_3V3 segments + 1 GND segment (old trace cleanly deleted)');
  await M.rollbackPreviewFixes(txFlip, flipEda);
  assert.strictEqual(capSt.layer, 1, 'rollback must restore C1 to L1');
  assert.strictEqual(liveVias.size, 0, 'rollback must delete both vias');
  assert.strictEqual(liveLines.size, 1, 'rollback must leave exactly 1 original line (no duplicates)');

  // 11. v0.13.0: TPCB_PrimitivePadHole tuple parsing, standalone MH pad auto-exclusion, spot dedup, shared-cap protection & L-route
  assert.ok(Math.abs(M.parsePadHoleMm(['ROUND', 126]) - 126 * M.MIL_TO_MM) < 1e-4, 'ROUND hole tuple must decode to mm');
  assert.ok(Math.abs(M.parsePadHoleMm(['SLOT', 40, 80]) - 80 * M.MIL_TO_MM) < 1e-4, 'SLOT hole tuple must decode max span');
  const [sw, sh] = M.parsePadSizeMm(['ELLIPSE', 216, 216]);
  assert.ok(Math.abs(sw - 216 * M.MIL_TO_MM) < 1e-4 && Math.abs(sh - 216 * M.MIL_TO_MM) < 1e-4);

  const realMhBoard = {
    name: 'real_mh_standalone',
    components: [],
    pads: [{ id: 'e4', designator: 'BOARD', padNum: 'MH', net: '', x: 4.06, y: 4.06, layer: 12, w: sw, h: sh, hole: 126 * M.MIL_TO_MM }],
    traces: [], vias: [],
    copperRegions: [{ net: 'GND', layer: 1, kind: 'poured', rings: [[[0.6, 0], [7.0, 0], [7.0, 6.0], [0.6, 6.0]]], bbox: [0.6, 0, 7.0, 6.0] }],
    keepouts: [], outlineBbox: [0, 0, 60, 40], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  };
  assert.ok(!M.buildAuditResult(realMhBoard).findings.some(f => f.ruleId === 'POUR-02'), 'standalone MH NPTH pad must suppress POUR-02');

  const uniqSpots = M.findSafeSpotsNear(10, 10, [0.0, 0.8, 1.5], { pads: [], vias: [], components: [], traces: [], outlineBbox: [0, 0, 30, 30] }, 0.5, null, 6);
  const uniqSet = new Set(uniqSpots.map(s => s[0] + ':' + s[1]));
  assert.strictEqual(uniqSpots.length, uniqSet.size, 'r=0.0 must not emit duplicate candidate spots');

  const sharedBoard = {
    name: 'shared_cap_guard',
    components: [
      { id: 'u3', designator: 'U3', name: 'IC_A', role: 'ic', x: 58, y: 22, layer: 1 },
      { id: 'u4', designator: 'U4', name: 'IC_B', role: 'ic', x: 18, y: 31, layer: 1 },
      { id: 'c10', designator: 'C10', name: '100nF', role: 'capacitor', x: 20, y: 31, layer: 1 },
    ],
    pads: [
      { id: 'p3', designator: 'U3', padNum: '9', net: '+5V', x: 58, y: 22, layer: 1 },
      { id: 'p4', designator: 'U4', padNum: '1', net: '+5V', x: 18, y: 31, layer: 1 },
      { id: 'pc1', designator: 'C10', padNum: '1', net: '+5V', x: 20, y: 31, layer: 1 },
      { id: 'pc2', designator: 'C10', padNum: '2', net: 'GND', x: 21, y: 31, layer: 1 },
    ],
    traces: [], vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 70, 45], stackupOrder: [1, 2],
    drc: { executed: true, count: 0, summaries: [] },
  };
  const sharedRes = M.buildAuditResult(sharedBoard);
  const shFind = sharedRes.findings.find(f => f.ruleId === 'HS-03');
  assert.ok(shFind && shFind.capSharedWith === 'U4', 'must detect C10 belongs to U4');
  assert.ok(shFind.fix.includes('新增'), 'must recommend adding a fresh 100 nF cap instead of stealing U4 cap');
  const txShared = await M.applyPreviewFixes(sharedRes, sharedBoard, flipEda);
  assert.strictEqual(txShared.movedComponents.length, 0, 'must NOT yank U4 decoupling cap to U3');
  assert.ok(txShared.skipped.some(s => s.includes('U4') && s.includes('100 nF')));

  const lBoard = {
    pads: [{ id: 'blk', designator: 'R9', padNum: '1', net: 'SIG_BLOCK', x: 5, y: 5, layer: 1, w: 0.8, h: 0.8 }],
    vias: [], traces: [],
  };
  const lRoute = M.buildCapRouteOptions(0, 0, 10, 10, 1, '+5V', lBoard, 'C1');
  assert.ok(Array.isArray(lRoute) && lRoute.length === 2, 'must pick L-route around center obstacle instead of direct short');

  // 12. v0.14.0: DRC template interpolation, HS-08 progressive widening + rollback, POUR-02 polygon-hit Strategy B, executable AI prompt
  assert.strictEqual(M.formatDrcExplanation({ str: '{obj1} to {obj2} < 4mil', param: { obj1: 'Via', obj2: 'Track' } }), 'Via to Track < 4mil');

  const lineWState = new Map([['pwr_seg1', 0.20 / M.MIL_TO_MM]]);
  const widenEda = Object.assign({}, mockEda, {
    pcb_PrimitiveLine: {
      modify: async (id, opts) => { if (opts.lineWidth != null) lineWState.set(id, opts.lineWidth); return true; },
      create: async () => ({ getState_PrimitiveId: () => 'x' }),
      delete: async () => true,
    },
    pcb_Drc: {
      check: async () => {
        // Reject >= 0.38 mm so engine steps down cleanly 0.50 -> 0.40 -> 0.30 mm!
        return (lineWState.get('pwr_seg1') * M.MIL_TO_MM > 0.35) ? [{ name: 'Clearance', count: 1 }] : true;
      },
    },
  });
  const thinBoard = {
    name: 'thin_5v_and_l_island',
    components: [], pads: [],
    traces: [{ id: 'pwr_seg1', net: '5V', layer: 1, x1: 5, y1: 5, x2: 15, y2: 5, w: 0.20 }],
    vias: [],
    // L-shaped GND island whose bbox center (13, 13) is OUTSIDE the polygon!
    copperRegions: [{ net: 'GND', layer: 1, kind: 'poured', rings: [[[10, 10], [16, 10], [16, 12], [12, 12], [12, 16], [10, 16]]], bbox: [10, 10, 16, 16] }],
    keepouts: [], outlineBbox: [0, 0, 30, 30], stackupOrder: [1, 2], drc: { executed: true, count: 0, summaries: [] },
  };
  const thinRes = M.buildAuditResult(thinBoard);
  assert.ok(thinRes.findings.some(f => f.ruleId === 'HS-08' && f.category === 'power'), 'thin 5V trace must trigger HS-08');
  const execPrompt = M.renderAiFixPrompt(thinRes, thinBoard);
  assert.ok(execPrompt.includes('withDrcGuard') && execPrompt.includes('pwr_seg1') && execPrompt.includes('rebuildAllCopperRegions'), 'AI prompt must include executable script with primitiveId and DRC guard');
  const txWiden = await M.applyPreviewFixes(thinRes, thinBoard, widenEda);
  assert.strictEqual(txWiden.modifiedLines.length, 1, 'HS-08 must widen thin 5V trace');
  assert.ok(Math.abs(lineWState.get('pwr_seg1') * M.MIL_TO_MM - 0.30) < 0.01, 'must step down 0.50->0.40->0.30 mm on DRC collision');
  assert.strictEqual(txWiden.createdViaIds.length, 1, 'POUR-02 must place a GND via inside the L-shaped island');
  await M.rollbackPreviewFixes(txWiden, widenEda);
  assert.ok(Math.abs(lineWState.get('pwr_seg1') * M.MIL_TO_MM - 0.20) < 0.01, 'rollback must restore original 0.20 mm trace width');

  // 13. v0.15.0: IF-01 U-bump serpentine length matching + rollback, HS-03 one-click 100nF cap creation + delete rollback
  const diffLines = new Map([
    ['dp1', { net: 'USB_DP', layer: 1, x1: 5 / M.MIL_TO_MM, y1: 10 / M.MIL_TO_MM, x2: 15 / M.MIL_TO_MM, y2: 10 / M.MIL_TO_MM, w: 0.2 / M.MIL_TO_MM }],
    ['dn1', { net: 'USB_DN', layer: 1, x1: 5 / M.MIL_TO_MM, y1: 14 / M.MIL_TO_MM, x2: 19 / M.MIL_TO_MM, y2: 14 / M.MIL_TO_MM, w: 0.2 / M.MIL_TO_MM }],
  ]);
  let dlSeq = 0;
  const diffEda = Object.assign({}, mockEda, {
    pcb_PrimitiveLine: {
      create: async (net, layer, x1, y1, x2, y2, w) => { const id = 's_' + (++dlSeq); diffLines.set(id, { net, layer, x1, y1, x2, y2, w }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { for (const id of ids) diffLines.delete(id); return true; },
    },
  });
  const diffBoard = {
    name: 'usb_skew_test', components: [], pads: [],
    traces: [
      { id: 'dp1', net: 'USB_DP', layer: 1, x1: 5, y1: 10, x2: 15, y2: 10, w: 0.20 },
      { id: 'dn1', net: 'USB_DN', layer: 1, x1: 5, y1: 14, x2: 19, y2: 14, w: 0.20 },
    ],
    vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 30, 30], stackupOrder: [1, 2],
    drc: { executed: true, count: 0, summaries: [] },
  };
  const txDiff = await M.applyPreviewFixes(M.buildAuditResult(diffBoard), diffBoard, diffEda);
  assert.strictEqual(txDiff.deletedLines.length, 1, 'IF-01 serpentine must split shorter USB_DP segment');
  assert.ok(txDiff.createdLineIds.length >= 5, 'U-bump must create 5 segments');
  assert.ok(txDiff.actions.some(a => a.includes('蛇形等长')));
  await M.rollbackPreviewFixes(txDiff, diffEda);
  assert.strictEqual(diffLines.size, 2, 'rollback must restore exact 2 original diff lines');

  // (v0.20.0: removed experimental placeDecouplingCapPreview UI/API per user feedback; kept HS-03 move/DFM guards)

  // 14. v0.16.0: BOM cost-down (Basic vs Extended vs Missing, strict same-pkg swap, cross-pkg advisory & full rollback)
  assert.strictEqual(M.normalizePkg('C0603'), '0603');
  assert.strictEqual(M.normalizePkg('SOT-223-3_L6.5-W3.4-P2.30-LS7.0-BR'), 'SOT-223');
  assert.strictEqual(M.normalizePkg('SOIC-8'), 'SOP-8');
  const bomComps = new Map([
    ['u1', { id: 'u1', sup: 'C2891839', mpn: 'AMS1117-3.3', mfr: 'YYT', name: 'AMS1117-3.3', other: { 'Supplier Part': 'C2891839', 'JLCPCB Part Class': 'Extended Part' }, locked: true }],
  ]);
  const bomEda = {
    lib_Device: {
      searchByProperties: async ({ supplierId }) => {
        if (supplierId === 'C2891839') return [{ uuid: 'd1', name: 'AMS1117-3.3', supplierId: 'C2891839', manufacturer: 'YYT', manufacturerId: 'AMS1117-3.3', footprintName: 'SOT-223-3_L6.5', otherProperty: { 'Supplier Part': 'C2891839', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C14663') return [{ uuid: 'd2', name: 'CC0603KRX7R9BB104', supplierId: 'C14663', manufacturer: 'YAGEO', manufacturerId: 'CC0603KRX7R9BB104', footprintName: 'C0603', otherProperty: { 'Supplier Part': 'C14663', 'JLCPCB Part Class': 'Basic Part' } }];
        return [];
      },
      search: async (kw) => {
        if (/AMS1117/i.test(kw)) return [{ uuid: 'db', name: 'AMS1117-3.3', supplierId: 'C6186', manufacturer: 'AMS', manufacturerId: 'AMS1117-3.3', footprintName: 'SOT-223-3', otherProperty: { 'Supplier Part': 'C6186', 'JLCPCB Part Class': 'Basic Part', Datasheet: 'https://item.szlcsc.com/1.html' } }];
        if (/CH340C/i.test(kw)) return [{ uuid: 'dc', name: 'CH340C', supplierId: 'C84681', manufacturer: 'WCH', manufacturerId: 'CH340C', footprintName: 'SOP-16', otherProperty: { 'Supplier Part': 'C84681', 'JLCPCB Part Class': 'Extended Part' } }];
        return [];
      },
    },
    pcb_PrimitiveComponent: {
      get: async (id) => {
        const c = bomComps.get(id);
        return { getState_SupplierId: () => c.sup, getState_ManufacturerId: () => c.mpn, getState_Manufacturer: () => c.mfr, getState_Name: () => c.name, getState_OtherProperty: () => c.other, getState_PrimitiveLock: () => c.locked };
      },
      modify: async (id, opts) => {
        const c = bomComps.get(id);
        if (opts.supplierId != null) c.sup = opts.supplierId;
        if (opts.manufacturerId != null) c.mpn = opts.manufacturerId;
        if (opts.manufacturer != null) c.mfr = opts.manufacturer;
        if (opts.name != null) c.name = opts.name;
        if (opts.otherProperty != null) c.other = opts.otherProperty;
        if (opts.primitiveLock != null) c.locked = opts.primitiveLock;
        return true;
      },
    },
  };
  const bomBoard = {
    components: [
      { id: 'u1', designator: 'U1', name: 'AMS1117-3.3', mpn: 'AMS1117-3.3', supplierId: 'C2891839', footprint: 'SOT-223-3_L6.5', role: 'regulator' },
      { id: 'c1', designator: 'C1', name: '100nF', supplierId: 'C14663', footprint: 'C0603', value: '100nF', role: 'capacitor' },
      { id: 'u2', designator: 'U2', name: 'FT232RL', mpn: 'FT232RL', footprint: 'SSOP-28', role: 'ic' },
      { id: 'u3', designator: 'U3', name: 'FAKE_AI_999', mpn: 'FAKE_AI_999', footprint: 'QFN-16', role: 'ic' },
    ],
  };
  const bomRep = await M.scanBomCostDown(bomBoard, bomEda);
  assert.strictEqual(bomRep.basicCount, 1);
  assert.strictEqual(bomRep.extendedCount, 1);
  assert.strictEqual(bomRep.dropInCount, 1);
  assert.strictEqual(bomRep.reviewAltCount, 1);
  assert.strictEqual(bomRep.notFoundCount, 2);
  const dropItem = bomRep.items.find(i => i.displayName === 'AMS1117-3.3');
  assert.strictEqual(dropItem.status, 'drop_in_basic');
  assert.strictEqual(dropItem.swapCandidate.supplierId, 'C6186');
  const ftItem = bomRep.items.find(i => i.displayName === 'FT232RL');
  assert.strictEqual(ftItem.status, 'review_alt', 'FT232RL->CH340C must be advisory only, never blind swap');
  const txSwap = await M.applyBomSwapPreview(dropItem, dropItem.swapCandidate, bomEda);
  assert.strictEqual(bomComps.get('u1').sup, 'C6186');
  assert.strictEqual(bomComps.get('u1').locked, true, 'must preserve primitiveLock after swap');
  await M.rollbackBomSwap(txSwap, bomEda);
  assert.strictEqual(bomComps.get('u1').sup, 'C2891839', 'rollback must restore exact original Cxxxxx');

  // 15. v0.16.2: reject C99* community pseudo-parts, cold-start retry, desc passive extract, consolidation tip & CSV export
  assert.strictEqual(M.isRealLcscId('C14663'), true);
  assert.strictEqual(M.isRealLcscId('C9900014849'), false, 'C99* community pseudo-part must be rejected');
  assert.strictEqual(M.extractPassiveValFromDesc('容值:100nF;精度:±10%;'), '100nF');
  let retryFlag = 0;
  const v162Eda = {
    lib_Device: {
      searchByProperties: async ({ supplierId }) => {
        if (supplierId === 'C72043') return [{ uuid: 'l1', name: '19-217/GHC', supplierId: 'C72043', footprintName: '0603', description: '发光颜色:翠绿色;', otherProperty: { 'Supplier Part': 'C72043', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C11111') return [{ uuid: 'r1', name: '10kA', supplierId: 'C11111', footprintName: '0603', description: '阻值:10kΩ;', otherProperty: { 'Supplier Part': 'C11111', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C22222') return [{ uuid: 'r2', name: '10kB', supplierId: 'C22222', footprintName: '0603', description: '阻值:10kΩ;', otherProperty: { 'Supplier Part': 'C22222', 'JLCPCB Part Class': 'Basic Part' } }];
        return [];
      },
      search: async (kw) => {
        if (/LED 0603 绿/.test(kw)) {
          if (retryFlag === 0) { retryFlag++; throw Object.assign(new Error('DOCUMENT_NOT_READY'), { code: 'DOCUMENT_NOT_READY' }); }
          return [
            { uuid: 'bad', name: 'FAKE_LED', supplierId: 'C9900014849', footprintName: 'LED0603-RD_GREEN', description: '绿色', otherProperty: { 'Supplier Part': 'C9900014849', 'JLCPCB Part Class': 'Basic Part' } },
          ];
        }
        return [];
      },
    },
  };
  const v162Rep = await M.scanBomCostDown({
    components: [
      { id: 'led1', designator: 'LED1', name: '19-217/GHC', supplierId: 'C72043', footprint: 'LED0603', role: 'led' },
      { id: 'ra', designator: 'R1', name: '10kA', supplierId: 'C11111', footprint: 'R0603', role: 'resistor' },
      { id: 'rb', designator: 'R2', name: '10kB', supplierId: 'C22222', footprint: 'R0603', role: 'resistor' },
    ],
  }, v162Eda);
  assert.strictEqual(retryFlag, 1, 'must auto-retry once on DOCUMENT_NOT_READY');
  assert.strictEqual(v162Rep.dropInCount, 0, 'C99* community pseudo-part must NEVER be recommended as drop-in Basic Part');
  assert.ok(v162Rep.consolidateTips.length === 1 && v162Rep.consolidateTips[0].includes('10kΩ'), 'must flag duplicate 10k 0603 BOM consolidation');
  const csv = M.renderBomCsv(v162Rep);
  assert.ok(csv.startsWith('\uFEFF') && csv.includes('C72043') && csv.includes('推荐平替编号'), 'CSV must have UTF-8 BOM and columns');

  // 16. v0.17.0: R-polygon Y-direction, poured 10-mil scale, TL072!=LM393, Basic passive lookup, QRCODE skip, SCH-01, XTAL-01 destMm, BOM focus
  const rRing = M.parsePolygonToRing(['R', 0, 1437.01, 1811.02, 1437.01], M.MIL_TO_MM);
  const rYs = rRing.map(pt => pt[1]);
  assert.ok(Math.abs(Math.min(...rYs) - 0) < 0.05 && Math.abs(Math.max(...rYs) - 36.5) < 0.05, 'R polygon must span [y-h, y], got ' + JSON.stringify(rYs));

  const pouredEda = {
    dmt_Pcb: { getCurrentPcbInfo: async () => ({ name: 'P10' }) },
    dmt_Board: { getAllBoardsInfo: async () => [{ name: 'Board1_1', schematic: { uuid: 'sch_ok' }, pcb: { uuid: 'pcb_1' } }] },
    dmt_Schematic: { getAllSchematicsInfo: async () => [{ uuid: 'sch_ok', name: 'Schematic1_1' }, { uuid: 'sch_loose', name: 'Schematic1' }] },
    pcb_PrimitiveComponent: { getAll: async () => [] },
    pcb_PrimitivePad: { getAll: async () => [] },
    pcb_PrimitiveLine: { getAll: async () => [] },
    pcb_PrimitiveArc: { getAll: async () => [] },
    pcb_PrimitiveVia: { getAll: async () => [{ getState_PrimitiveId: () => 'gv1', getState_Net: () => 'GND', getState_X: () => 500, getState_Y: () => 500, getState_Diameter: () => 24, getState_HoleDiameter: () => 12 }] },
    pcb_PrimitivePour: { getAll: async () => [{ getState_PrimitiveId: () => 'pr1', getState_Net: () => 'GND', getState_Layer: () => 1, getState_ComplexPolygon: () => null }] },
    pcb_PrimitivePoured: { getAll: async () => [{ getState_PourPrimitiveId: () => 'pr1', getState_Layer: () => 1, getState_PourFills: () => [{ path: [0, 0, 'L', 100, 0, 100, 100, 0, 100] }] }] },
    pcb_PrimitivePolyline: { getAll: async () => [] },
    pcb_Layer: { getAllLayers: async () => [{ id: 1, layerStatus: 1, type: 'SIGNAL' }, { id: 2, layerStatus: 1, type: 'SIGNAL' }] },
    sys_FileManager: { getDocumentSource: async () => '' },
  };
  const b10 = await M.extractBoardFromEda(pouredEda, false);
  const pouredReg = b10.copperRegions.find(r => r.kind === 'poured');
  assert.ok(pouredReg && Math.abs(pouredReg.bbox[2] - 25.4) < 0.05, 'POURED.pourFill must scale by 10 mil (0.254 mm), got ' + (pouredReg && pouredReg.bbox[2]));
  const schRes = M.buildAuditResult(b10);
  const sch01 = schRes.findings.find(f => f.ruleId === 'SCH-01');
  assert.ok(sch01 && sch01.severity === 'INFO' && sch01.title.includes('Schematic1'), 'must warn loose orphan Schematic1 without score penalty');
  assert.strictEqual(schRes.score, 100);

  // TL072 must NOT recommend LM393DR2G; 100nF 0402 MUST hit verified live Basic Part C1525; QRCODE skipped
  const v170BomEda = {
    lib_Device: {
      searchByProperties: async ({ supplierId }) => {
        if (supplierId === 'C67473') return [{ uuid: 'op', name: 'TL072CDR', manufacturerId: 'TL072CDR', footprintName: 'SOP-8', otherProperty: { 'Supplier Part': 'C67473', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C5137468') return [{ uuid: 'c_ext', name: '100nF', footprintName: '0402', description: '容值:100nF;精度:±10%;额定电压:16V;温度系数:X7R;', otherProperty: { 'Supplier Part': 'C5137468', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C1525') return [{ uuid: 'c_bas', name: 'CL05B104KO5NNNC', manufacturerId: 'CL05B104KO5NNNC', footprintName: '0402', description: '容值:100nF;精度:±10%;额定电压:16V;温度系数:X7R;', otherProperty: { 'Supplier Part': 'C1525', 'JLCPCB Part Class': 'Basic Part' } }];
        return [];
      },
      search: async (kw) => {
        if (/LM393/i.test(kw)) return [{ uuid: 'cmp', name: 'LM393DR2G', manufacturerId: 'LM393DR2G', footprintName: 'SOP-8', otherProperty: { 'Supplier Part': 'C7955', 'JLCPCB Part Class': 'Basic Part' } }];
        return [];
      },
    },
  };
  const v170Rep = await M.scanBomCostDown({
    components: [
      { id: 'u41', designator: 'U41', name: 'TL072CDR', mpn: 'TL072CDR', supplierId: 'C67473', footprint: 'SOP-8', role: 'ic' },
      { id: 'c9', designator: 'C9', name: '100nF', supplierId: 'C5137468', footprint: 'C0402', role: 'capacitor' },
      { id: 'qr', designator: 'U6', name: 'U6', footprint: 'JLC-QRCODE-5X5', role: 'ic' },
    ],
  }, v170BomEda);
  const tlItem = v170Rep.items.find(i => i.displayName === 'TL072CDR');
  assert.ok(tlItem && (!tlItem.swapCandidate || tlItem.swapCandidate.supplierId !== 'C7955'), 'TL072CDR op-amp must NEVER swap to LM393 comparator');
  const c9Item = v170Rep.items.find(i => i.currentSupplierId === 'C5137468');
  assert.strictEqual(c9Item.status, 'drop_in_basic');
  assert.strictEqual(c9Item.swapCandidate.supplierId, 'C1525', '100nF 0402 Extended must hit live-verified Basic Part C1525');
  assert.strictEqual(v170Rep.notFoundCount, 0, 'JLC-QRCODE-5X5 virtual footprint must be skipped');

  assert.strictEqual(M.normalizePassiveVal('0.1uF'), '100NF');
  assert.strictEqual(M.normalizePassiveVal('10kΩ'), '10K');
  assert.strictEqual(M.normalizePassiveVal('0Ω'), '0R');

  const xtalBoard = {
    name: 'xtal_b',
    components: [
      { id: 'u1', designator: 'U1', name: 'STM32', role: 'ic', x: 10, y: 10 },
      { id: 'y1', designator: 'Y1', name: '8MHz', role: 'crystal', x: 22, y: 10 },
      { id: 'c1', designator: 'C1', name: '20pF', role: 'capacitor', x: 23, y: 10 },
      { id: 'c2', designator: 'C2', name: '20pF', role: 'capacitor', x: 23, y: 11 },
    ],
    pads: [
      { id: 'p1', designator: 'U1', padNum: '5', net: 'OSC_IN', x: 10, y: 10, layer: 1 },
      { id: 'p2', designator: 'U1', padNum: '6', net: 'OSC_OUT', x: 10, y: 10.5, layer: 1 },
      { id: 'p3', designator: 'Y1', padNum: '1', net: 'OSC_IN', x: 22, y: 10, layer: 1 },
      { id: 'p4', designator: 'Y1', padNum: '2', net: 'OSC_OUT', x: 22, y: 10.5, layer: 1 },
      { id: 'p5', designator: 'C1', padNum: '1', net: 'OSC_IN', x: 23, y: 10, layer: 1 },
      { id: 'p6', designator: 'C1', padNum: '2', net: 'GND', x: 23.5, y: 10, layer: 1 },
      { id: 'p7', designator: 'C2', padNum: '1', net: 'OSC_OUT', x: 23, y: 11, layer: 1 },
      { id: 'p8', designator: 'C2', padNum: '2', net: 'GND', x: 23.5, y: 11, layer: 1 },
    ],
    traces: [], vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 40, 30], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  };
  const xtalRes = M.buildAuditResult(xtalBoard);
  const xtalFar = xtalRes.findings.find(f => f.ruleId === 'XTAL-01' && f.destMm);
  assert.ok(xtalFar && xtalFar.destLabel === 'U1.5' && xtalFar.destMm[0] === 10, 'XTAL-01 must record exact MCU pin destMm/destLabel');
  assert.ok(M.renderAiFixPrompt(xtalRes, xtalBoard).includes('U1.5'), 'AI prompt must include XTAL-01 MCU pin guidance');

  let bomSelected = null, bomZoomed = false;
  const focusOk = await M.focusBomItemOnCanvas({ compIds: ['u41'], designators: ['U41'] }, null, {
    pcb_SelectControl: { clearSelected: async () => {}, doSelectPrimitives: async (ids) => { bomSelected = ids; } },
    dmt_EditorControl: { zoomToSelectedPrimitives: async () => { bomZoomed = true; } },
  });
  assert.strictEqual(focusOk, true);
  assert.deepStrictEqual(bomSelected, ['u41']);
  assert.strictEqual(bomZoomed, true);

  // 17. v0.18.0: POUR-02 true shoelace area, thermal cutout connectivity, XTAL-01 single-pin highlight, voltage derating guard, advisory self-echo filter
  const lShape = {
    bbox: [0, 0, 4, 4],
    rings: [[[0, 0], [4, 0], [4, 0.5], [0.5, 0.5], [0.5, 4], [0, 4]]],
  };
  assert.ok(M.regionAreaMm2(lShape) < 4.0, 'L-shape shoelace area must be <4 mm2 even though bbox is 16 mm2');
  const pourWithThermalHole = {
    bbox: [0, 0, 10, 10],
    rings: [
      [[0, 0], [10, 0], [10, 10], [0, 10]],
      [[4.5, 4.5], [5.5, 4.5], [5.5, 5.5], [4.5, 5.5]],
    ],
  };
  assert.strictEqual(M.isGndElementConnectedToRegion(5.0, 5.0, pourWithThermalHole, 0.5), true, 'GND via inside small <=2.4mm thermal cutout must count as connected');
  assert.ok(xtalFar.targetPids.includes('y1') && xtalFar.targetPids.includes('p1') && !xtalFar.targetPids.includes('u1'), 'XTAL-01 should select crystal + exact MCU pin, not entire giant U1 package');
  assert.strictEqual(M.parseVoltageV('容值:100nF;额定电压:50V;'), 50);
  assert.strictEqual(M.parseVoltageV('容值:100nF;额定电压:16V;'), 16);
  const derateEda = {
    lib_Device: {
      searchByProperties: async ({ supplierId }) => {
        if (supplierId === 'C85858') return [{ uuid: 'c50', name: '100nF', footprintName: '0402', description: '容值:100nF;额定电压:50V;', otherProperty: { 'Supplier Part': 'C85858', 'JLCPCB Part Class': 'Extended Part' } }];
        if (supplierId === 'C1525') return [{ uuid: 'c16', name: 'CL05B104KO5NNNC', manufacturerId: 'CL05B104KO5NNNC', footprintName: '0402', description: '容值:100nF;额定电压:16V;', otherProperty: { 'Supplier Part': 'C1525', 'JLCPCB Part Class': 'Basic Part' } }];
        if (supplierId === 'C67473') return [{ uuid: 't72', name: 'TL072CDR', manufacturerId: 'TL072CDR', footprintName: 'SOP-8', otherProperty: { 'Supplier Part': 'C67473', 'JLCPCB Part Class': 'Extended Part' } }];
        return [];
      },
      search: async (kw) => {
        if (/TL072|TL082/i.test(kw)) return [
          { uuid: 't72', name: 'TL072CDR', manufacturerId: 'TL072CDR', footprintName: 'SOP-8', otherProperty: { 'Supplier Part': 'C67473', 'JLCPCB Part Class': 'Extended Part' } },
          { uuid: 't82', name: 'TL082CDR', manufacturerId: 'TL082CDR', footprintName: 'SOP-8', otherProperty: { 'Supplier Part': 'C9385', 'JLCPCB Part Class': 'Extended Part' } },
        ];
        return [];
      },
    },
  };
  const dRep = await M.scanBomCostDown({
    components: [
      { id: 'c1', designator: 'C1', name: '100nF', supplierId: 'C85858', footprint: 'C0402', role: 'capacitor' },
      { id: 'u41', designator: 'U41', name: 'TL072CDR', mpn: 'TL072CDR', supplierId: 'C67473', footprint: 'SOP-8', role: 'ic' },
    ],
  }, derateEda);
  const c50Item = dRep.items.find(i => i.currentSupplierId === 'C85858');
  assert.strictEqual(c50Item.status, 'review_alt', '50V -> 16V capacitor must downgrade to review_alt warning instead of silent swap');
  assert.ok(c50Item.note.includes('50V') && c50Item.note.includes('16V'));
  const t72Item = dRep.items.find(i => i.currentSupplierId === 'C67473');
  assert.ok(!t72Item.advisoryAlts.some(a => a.supplierId === 'C67473'), 'advisoryAlts must not echo current supplierId');
  let selectedLayer = null;
  const fPour = { ruleId: 'POUR-02', nets: ['GND'], targetPids: [], locationMm: [5, 5] };
  Object.defineProperty(fPour, '_islandLayer', { value: 2 });
  Object.defineProperty(fPour, '_islandBbox', { value: [2, 2, 8, 8] });
  await M.focusFindingOnCanvas(fPour, {
    pcb_Layer: { selectLayer: async (l) => { selectedLayer = l; return true; } },
    dmt_EditorControl: { zoomToRegion: async () => true },
  });
  assert.strictEqual(selectedLayer, 2, 'focusFindingOnCanvas must switch active layer for POUR-02');

  // 18. v0.19.0: zero via-in-pad / stacked-via DFM guard, refuse congested cap insertion with blocker hints, DFM-02 same-net audit
  const capBoard = {
    outlineBbox: [0, 0, 30, 30],
    pads: [
      { id: 'cp1', designator: 'C18', padNum: '1', net: '+5V', x: 10, y: 10, w: 0.8, h: 0.9, layer: 2, hole: 0 },
      { id: 'cp2', designator: 'C18', padNum: '2', net: 'GND', x: 10, y: 11.5, w: 0.8, h: 0.9, layer: 2, hole: 0 },
    ],
    vias: [{ id: 'ev1', net: '+5V', x: 9.2, y: 10, d: 0.55 }],
    traces: [
      { id: 'bt1', net: 'IN4', layer: 1, x1: 8, y1: 10, x2: 12, y2: 10, w: 0.2 },
    ],
    components: [{ id: 'bz', designator: 'BZ1', x: 10, y: 13 }],
  };
  assert.strictEqual(M.isViaSpotDfmClean(10.4, 10, capBoard, [], 0.25, 0.30, 0.55), false, 'via overlapping C18 pad must be blocked');
  assert.strictEqual(M.isViaSpotDfmClean(9.6, 10, capBoard, [], 0.25, 0.30, 0.55), false, 'via stacking/kissing existing +5V via must be blocked');
  assert.strictEqual(M.isViaSpotDfmClean(15, 15, capBoard, [], 0.25, 0.30, 0.55), true, 'clear open via spot must pass');
  const blks = M.findNearbyBlockers(10, 10, 3.0, capBoard);
  assert.ok(blks.includes('L1:IN4') && blks.includes('BZ1'), 'must report exact blocking net and component, got: ' + blks);
  assert.strictEqual(M.placeDecouplingCapPreview, undefined, 'experimental cap-add API must be removed');
  // DFM-02 catches same-net via touching SMD pad & stacked vias (zero score penalty)
  const dfmRes = M.buildAuditResult({
    name: 'dfm_test',
    components: [{ id: 'c18', designator: 'C18', name: '100nF', role: 'capacitor', x: 10, y: 10 }],
    pads: [{ id: 'cp1', designator: 'C18', padNum: '2', net: '+5V', x: 10, y: 10, w: 0.8, h: 0.9, layer: 2, hole: 0 }],
    vias: [
      { id: 'v1', net: '+5V', x: 9.45, y: 10, d: 0.55 },
      { id: 'v2', net: '+5V', x: 9.0, y: 10, d: 0.55 },
    ],
    traces: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 20, 20], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  });
  const dfm02 = dfmRes.findings.filter(f => f.ruleId === 'DFM-02');
  assert.strictEqual(dfm02.length, 2, 'DFM-02 must flag both via-on-pad and stacked vias');
  assert.strictEqual(dfmRes.score, 100, 'DFM-02 is read-only INFO with zero score penalty');

  // 19. v0.21.0: in-canvas Bring-up plan (power tree + bestProbePad) & fault reverse tracer
  const buBoard = {
    name: 'bu_demo',
    components: [
      { id: 'f1', designator: 'F1', name: 'PPTC', role: 'protection', x: 5, y: 5 },
      { id: 'u1', designator: 'U1', name: 'AMS1117-3.3', mpn: 'AMS1117-3.3', role: 'regulator', x: 12, y: 5 },
      { id: 'u2', designator: 'U2', name: 'ESP32-S3', role: 'ic', x: 25, y: 12 },
      { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 16, y: 5 },
      { id: 'r1', designator: 'R1', name: '4.7k', role: 'resistor', x: 22, y: 10 },
      { id: 'tp1', designator: 'TP1', name: 'TP_3V3', role: 'testpoint', x: 18, y: 8 },
    ],
    pads: [
      { id: 'p_f1a', designator: 'F1', padNum: '1', net: 'VBUS', x: 4, y: 5, w: 1.0, h: 1.0, layer: 1 },
      { id: 'p_f1b', designator: 'F1', padNum: '2', net: '+5V', x: 6, y: 5, w: 1.0, h: 1.0, layer: 1 },
      { id: 'p_u1a', designator: 'U1', padNum: '3', net: '+5V', x: 11, y: 5, w: 1.0, h: 1.0, layer: 1 },
      { id: 'p_u1b', designator: 'U1', padNum: '2', net: '+3V3', x: 13, y: 5, w: 1.2, h: 1.2, layer: 1 },
      { id: 'p_u1g', designator: 'U1', padNum: '1', net: 'GND', x: 12, y: 3, w: 1.0, h: 1.0, layer: 1 },
      { id: 'p_c1a', designator: 'C1', padNum: '1', net: '+3V3', x: 16, y: 5, w: 0.8, h: 0.9, layer: 1 },
      { id: 'p_c1b', designator: 'C1', padNum: '2', net: 'GND', x: 16, y: 6, w: 0.8, h: 0.9, layer: 1 },
      { id: 'p_u2a', designator: 'U2', padNum: '1', net: '+3V3', x: 24, y: 12, w: 0.4, h: 0.4, layer: 1 },
      { id: 'p_u2s', designator: 'U2', padNum: '2', net: 'I2C_SDA', x: 24, y: 11, w: 0.4, h: 0.4, layer: 1 },
      { id: 'p_r1a', designator: 'R1', padNum: '1', net: '+3V3', x: 22, y: 10, w: 0.8, h: 0.9, layer: 1 },
      { id: 'p_r1b', designator: 'R1', padNum: '2', net: 'I2C_SDA', x: 22, y: 11, w: 0.8, h: 0.9, layer: 1 },
      { id: 'p_tp1', designator: 'TP1', padNum: '1', net: '+3V3', x: 18, y: 8, w: 1.2, h: 1.2, layer: 1 },
    ],
    traces: [], vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 35, 25], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  };
  const plan = M.buildBringupPlan(buBoard, null);
  assert.ok(plan.powerTree.powerLinks.length === 2, 'must discover VBUS->F1->+5V and +5V->U1->+3V3 links');
  const r33 = plan.stage0.find(s => s.net === '+3V3');
  assert.strictEqual(r33.probe.designator, 'TP1', 'bestProbePad must prefer dedicated testpoint TP1 over fine IC pin');
  const trShort = M.traceFaultInBoard(buBoard, '3V3 短路', null);
  assert.strictEqual(trShort.mode, 'power_short');
  assert.strictEqual(trShort.suspects[0].designator, 'C1', 'power short must rank GND-bridging MLCC C1 first');
  assert.ok(trShort.chain.some(lk => lk.designator === 'U1'), 'must walk upstream regulator U1');
  const trMiss = M.traceFaultInBoard(buBoard, '3.3V 没电', null);
  assert.strictEqual(trMiss.suspects[0].designator, 'U1', 'missing 3V3 must rank regulator U1 first');
  const trI2c = M.traceFaultInBoard(buBoard, 'I2C 无响应', null);
  assert.strictEqual(trI2c.suspects[0].designator, 'R1', 'I2C fault must rank pull-up resistor R1 first');
  const trComp = M.traceFaultInBoard(buBoard, 'U1', null);
  assert.strictEqual(trComp.suspects[0].designator, 'U1');
  const buMd = M.renderBringupMarkdown(plan);
  assert.ok(buMd.includes('eext-interactive-html-bom') && buMd.includes('Stage 0') && buMd.includes('TP1'));
  let pSel = null, pNet = null;
  await M.focusProbeOnCanvas(r33.probe, {
    pcb_Net: { highlightNet: async (n) => { pNet = n; } },
    pcb_SelectControl: { doSelectPrimitives: async (ids) => { pSel = ids; } },
    dmt_EditorControl: { zoomToSelectedPrimitives: async () => true },
  });
  assert.strictEqual(pNet, '+3V3');
  assert.deepStrictEqual(pSel, ['p_tp1']);

  // 20. v0.22.0: reading evaluator, GND flood guard, Stage 2 focus, BOM EIA/batch swap, Markdown progress & POUR-02 net
  assert.strictEqual(M.normalizePassiveVal('4K7'), '4.7K');
  assert.strictEqual(M.normalizePassiveVal('5R1'), '5.1R');
  assert.strictEqual(M.normalizePassiveVal('0.47uF'), '470NF');
  assert.strictEqual(M.normalizePassiveVal('0.047uF'), '47NF');
  const s0Step = plan.stage0.find(s => s.net === '+3V3');
  const s1Step = plan.stage1.find(s => s.net === '+3V3');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '12Ω').status, 'FAIL');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '50mΩ').status, 'FAIL');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '450Ω').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '1.2k').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '2Mohm').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s0Step, 'OL').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '蜂鸣长鸣').status, 'FAIL');
  assert.strictEqual(M.evaluateProbeReading(s0Step, '不响').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s1Step, '3.31V').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s1Step, '3300mV').status, 'PASS');
  assert.strictEqual(M.evaluateProbeReading(s1Step, '2.8V').status, 'FAIL');
  assert.strictEqual(M.evaluateProbeReading(s1Step, ''), null);
  const buMdProg = M.renderBringupMarkdown(plan, { [s0Step.stepId]: { st: 'PASS', val: '450Ω' }, [s1Step.stepId]: { st: 'FAIL', val: '2.8V' } });
  assert.ok(buMdProg.includes('通过 **1**') && buMdProg.includes('异常 **1**') && buMdProg.includes('`450Ω`') && buMdProg.includes('`2.8V`'));
  // Stage 2 has probe attached when I2C net exists
  const i2cBuBoard = Object.assign({}, buBoard, { pads: buBoard.pads.slice() });
  const i2cS2 = M.buildBringupPlan(i2cBuBoard, null).stage2.find(s => s.topic.includes('I2C'));
  assert.ok(i2cS2 && i2cS2.probe && i2cS2.probe.net === 'I2C_SDA', 'Stage 2 I2C must attach probe pad');
  // focusProbeOnCanvas must NOT highlight whole GND plane
  let gndHighlighted = false, gndSel = null;
  await M.focusProbeOnCanvas({ id: 'p_u1g', net: 'GND', layer: 1, x: 12, y: 3 }, {
    pcb_Net: { highlightNet: async () => { gndHighlighted = true; } },
    pcb_SelectControl: { doSelectPrimitives: async (ids) => { gndSel = ids; } },
    dmt_EditorControl: { zoomToSelectedPrimitives: async () => true },
  });
  assert.strictEqual(gndHighlighted, false, 'focusProbeOnCanvas must skip full-board GND highlight');
  assert.deepStrictEqual(gndSel, ['p_u1g']);
  // POUR-02 AI fix script uses actual island net (AGND, not hardcoded GND)
  const agndFinding = { ruleId: 'POUR-02', severity: 'P1', title: 'AGND island', target: 'L1', nets: ['AGND'], locationMm: [10, 10], impact: 'x', fix: 'y' };
  const agndPrompt = M.renderAiFixPrompt({ boardName: 'ag', score: 94, verdictText: 'y', drc: { executed: true, count: 0 }, findings: [agndFinding] }, { pads: [], vias: [], traces: [], components: [], outlineBbox: [0, 0, 20, 20] });
  assert.ok(agndPrompt.includes('pcb_PrimitiveVia.create("AGND"') && !agndPrompt.includes("pcb_PrimitiveVia.create('GND'"), 'POUR-02 AI prompt must use actual island net');
  // Batch BOM swap preview & rollback + progress callback + normalized consolidation
  const compStore = {
    rc1: { getState_PrimitiveLock: () => false, getState_SupplierId: () => 'C111', getState_ManufacturerId: () => 'OLD1', getState_Manufacturer: () => 'M1', getState_Name: () => '100nF', getState_OtherProperty: () => ({}) },
    rc2: { getState_PrimitiveLock: () => true, getState_SupplierId: () => 'C222', getState_ManufacturerId: () => 'OLD2', getState_Manufacturer: () => 'M2', getState_Name: () => '10k', getState_OtherProperty: () => ({}) },
  };
  const mockBomEda = {
    pcb_PrimitiveComponent: {
      get: async (id) => compStore[id],
      modify: async (id, patch) => {
        const cur = compStore[id];
        if (patch.supplierId !== undefined) cur.getState_SupplierId = () => patch.supplierId;
        if (patch.primitiveLock !== undefined) cur.getState_PrimitiveLock = () => patch.primitiveLock;
      },
    },
  };
  const bTx = await M.applyBomBatchSwapPreview([
    { status: 'drop_in_basic', compIds: ['rc1'], designators: ['C1'], pkg: '0402', swapCandidate: { supplierId: 'C1525', mpn: 'CL05B104', pkg: '0402' } },
    { status: 'drop_in_basic', compIds: ['rc2'], designators: ['R1'], pkg: '0402', swapCandidate: { supplierId: 'C25744', mpn: '0402WGF1002', pkg: '0402' } },
    { status: 'review_alt', compIds: ['rc3'], designators: ['C9'], pkg: '0402', swapCandidate: { supplierId: 'C1525', mpn: 'CL05B104', pkg: '0402' } },
  ], mockBomEda);
  assert.strictEqual(bTx.swappedComps.length, 2, 'batch swap must skip review_alt items');
  assert.strictEqual(compStore.rc1.getState_SupplierId(), 'C1525');
  assert.strictEqual(compStore.rc2.getState_SupplierId(), 'C25744');
  assert.strictEqual(compStore.rc2.getState_PrimitiveLock(), true, 'batch swap must preserve lock');
  await M.rollbackBomSwap(bTx, mockBomEda);
  assert.strictEqual(compStore.rc1.getState_SupplierId(), 'C111');
  assert.strictEqual(compStore.rc2.getState_SupplierId(), 'C222');
  // scanBomCostDown progress callback + 0.1uF/100nF consolidation
  const progHits = [];
  const fakeLibEda = {
    lib_Device: {
      searchByProperties: async (q) => {
        if (q.supplierId === 'C5137468') return [{ supplierId: 'C5137468', name: '0.1uF', footprintName: 'C0402', description: '容值:0.1uF; 额定电压:16V', otherProperty: { 'JLCPCB Part Class': 'Extended Part', 'Supplier Part': 'C5137468', 'Supplier Footprint': '0402' } }];
        if (q.supplierId === 'C1525') return [{ supplierId: 'C1525', name: '100nF', footprintName: 'C0402', description: '容值:100nF; 额定电压:16V', otherProperty: { 'JLCPCB Part Class': 'Basic Part', 'Supplier Part': 'C1525', 'Supplier Footprint': '0402' } }];
        return [];
      },
      search: async () => [],
    },
  };
  const consRep = await M.scanBomCostDown({
    components: [
      { id: 'x1', designator: 'C1', role: 'capacitor', footprint: 'C0402', supplierId: 'C5137468', value: '0.1uF' },
      { id: 'x2', designator: 'C2', role: 'capacitor', footprint: 'C0402', supplierId: 'C1525', value: '100nF' },
    ],
  }, fakeLibEda, (cur, total) => progHits.push(`${cur}/${total}`));
  assert.deepStrictEqual(progHits, ['1/2', '2/2']);
  assert.ok(consRep.consolidateTips.length === 1 && /0\.1uF|100nF/i.test(consRep.consolidateTips[0]), '0.1uF and 100nF on 0402 must merge into consolidation tip');

  // 21. v0.23.0: structured electrical spec extraction, spec diff warnings, English Voltage Rating derating & concurrent prefetch
  assert.strictEqual(M.parseVoltageV('16V'), 16);
  assert.strictEqual(M.parseVoltageV('1kV'), 1000);
  const specStm = M.extractKeySpecs({ 'CPU Maximum Speed': '72MHz', 'Program Storage Size': '64KB', 'RAM Size': '20KB', 'Voltage - Supply': '2V~3.6V', 'Number of I/O': '37' }, '');
  const specGd = M.extractKeySpecs({ 'CPU Maximum Speed': '108MHz', 'Program Storage Size': '64KB', 'RAM Size': '20KB', 'Voltage - Supply': '2.6V~3.6V', 'Number of I/O': '37' }, '');
  assert.ok(specStm.summary.includes('72MHz') && specStm.summary.includes('Flash 64KB'));
  const mcuDiff = M.buildSpecDiff({ specs: specStm }, { specs: specGd });
  assert.ok(mcuDiff.summary.includes('主频 72MHz→108MHz') && mcuDiff.warnings.some(w => w.includes('最低供电电压收窄')));
  let activeReqs = 0, maxActiveReqs = 0;
  const engVoltEda = {
    lib_Device: {
      searchByProperties: async (q) => {
        activeReqs++;
        if (activeReqs > maxActiveReqs) maxActiveReqs = activeReqs;
        await new Promise((res) => setTimeout(res, 15));
        activeReqs--;
        if (q.supplierId === 'C85858') return [{ supplierId: 'C85858', name: '100nF', footprintName: 'C0402', description: '', otherProperty: { 'JLCPCB Part Class': 'Extended Part', 'Supplier Part': 'C85858', 'Supplier Footprint': '0402', 'Voltage Rating': '50V', 'Tolerance': '±10%', 'Temperature Coefficient': 'X7R' } }];
        if (q.supplierId === 'C1525') return [{ supplierId: 'C1525', name: 'CL05B104KO5NNNC', footprintName: 'C0402', description: '', otherProperty: { 'JLCPCB Part Class': 'Basic Part', 'Supplier Part': 'C1525', 'Supplier Footprint': '0402', 'Voltage Rating': '16V', 'Tolerance': '±10%', 'Temperature Coefficient': 'X7R' } }];
        return [];
      },
      search: async () => [],
    },
  };
  const v23Rep = await M.scanBomCostDown({
    components: [
      { id: 'v1', designator: 'C1', role: 'capacitor', footprint: 'C0402', supplierId: 'C85858', value: '100nF' },
      { id: 'v2', designator: 'C2', role: 'capacitor', footprint: 'C0402', supplierId: 'C1525', value: '100nF' },
    ],
  }, engVoltEda);
  assert.ok(maxActiveReqs >= 2, 'must prefetch supplierIds concurrently, got maxActive=' + maxActiveReqs);
  const c85Item = v23Rep.items.find(x => x.currentSupplierId === 'C85858');
  assert.strictEqual(c85Item.status, 'review_alt', 'English Voltage Rating 50V->16V must downgrade to advisory review_alt');
  assert.ok(c85Item.advisoryAlts[0].specDiff.warnings.some(w => w.includes('耐压降低')), 'advisory must carry derating warning');
  const csv23 = M.renderBomCsv(v23Rep);
  assert.ok(csv23.includes('当前关键参数') && csv23.includes('参数差异') && csv23.includes('50V'));

  // 22. v0.24.0: LED-01 (P0), NET-01 (twin typo P1 vs unpaired INFO vs digit bus), MCU-02, THM-01, HS-09, HS-04 per-layer binning
  const v24Res = M.buildAuditResult({
    name: 'v24_defects',
    components: [
      { id: 'ld1', designator: 'LED1', name: 'RED_LED', role: 'led', x: 5, y: 5, layer: 1 },
      { id: 'u1', designator: 'U1', name: 'STM32F103', role: 'ic', x: 20, y: 20, layer: 1 },
      { id: 'y1', designator: 'Y1', name: '8MHz', role: 'crystal', x: 30, y: 20, layer: 1 },
      { id: 'j1', designator: 'J1', name: 'CONN', role: 'connector', x: 2, y: 20, layer: 1 },
    ],
    pads: [
      { id: 'lp1', designator: 'LED1', padNum: '1', net: '+3V3', x: 4.5, y: 5, w: 0.8, h: 0.8, layer: 1 },
      { id: 'lp2', designator: 'LED1', padNum: '2', net: 'GND', x: 5.5, y: 5, w: 0.8, h: 0.8, layer: 1 },
      { id: 'up1', designator: 'U1', padNum: '29', net: 'GND', x: 20, y: 20, w: 3.2, h: 3.2, layer: 1, hole: 0 },
      { id: 'ur', designator: 'U1', padNum: '7', net: 'NRST', x: 18, y: 20, w: 0.5, h: 0.5, layer: 1 },
      { id: 'udp', designator: 'U1', padNum: '11', net: 'USB_D_P', x: 18, y: 21, w: 0.5, h: 0.5, layer: 1 },
      { id: 'jdp', designator: 'J1', padNum: '1', net: 'USB_DP', x: 2, y: 20, w: 0.8, h: 0.8, layer: 1 },
      { id: 'jdp2', designator: 'J1', padNum: '2', net: 'USB_DP', x: 2, y: 21, w: 0.8, h: 0.8, layer: 1 },
      { id: 'i1a', designator: 'U1', padNum: '15', net: 'I2C1_SDA', x: 18, y: 22, w: 0.5, h: 0.5, layer: 1 },
      { id: 'i1b', designator: 'J1', padNum: '3', net: 'I2C1_SDA', x: 2, y: 22, w: 0.8, h: 0.8, layer: 1 },
      { id: 'i3a', designator: 'U1', padNum: '16', net: 'I2C3_SDA', x: 18, y: 23, w: 0.5, h: 0.5, layer: 1 },
      { id: 'swd', designator: 'U1', padNum: '34', net: 'SWDIO', x: 19, y: 23, w: 0.5, h: 0.5, layer: 1 },
      { id: 'xp1', designator: 'Y1', padNum: '1', net: 'OSC_IN', x: 29.5, y: 20, w: 0.6, h: 0.6, layer: 1 },
      { id: 'xp2', designator: 'Y1', padNum: '2', net: 'OSC_OUT', x: 30.5, y: 20, w: 0.6, h: 0.6, layer: 1 },
    ],
    traces: [
      { id: 'tbad', net: 'PWM_OUT', layer: 2, x1: 26, y1: 20, x2: 34, y2: 20, w: 0.2 },
    ],
    vias: [],
    copperRegions: [],
    keepouts: [],
    outlineBbox: [0, 0, 40, 30],
    stackupOrder: [1, 2],
    drc: { executed: true, count: 0 },
  });
  assert.ok(v24Res.findings.some(f => f.ruleId === 'LED-01' && f.severity === 'P0'), 'LED-01 must flag resistorless power-to-GND LED as P0');
  const net01 = v24Res.findings.filter(f => f.ruleId === 'NET-01');
  assert.ok(net01.some(f => f.severity === 'P1' && f.nets[0] === 'USB_D_P' && f.title.includes('USB_DP')), 'NET-01 must flag USB_D_P vs USB_DP typo as P1');
  assert.ok(net01.some(f => f.severity === 'INFO' && f.nets[0] === 'I2C3_SDA'), 'I2C3_SDA vs I2C1_SDA must NOT be treated as a typo');
  assert.ok(net01.some(f => f.severity === 'INFO' && f.nets[0] === 'SWDIO'), 'unpaired SWDIO must downgrade to INFO');
  assert.ok(v24Res.findings.some(f => f.ruleId === 'MCU-02' && f.severity === 'P1' && f.nets[0] === 'NRST'), 'MCU-02 must flag floating NRST');
  assert.ok(v24Res.findings.some(f => f.ruleId === 'THM-01' && f.severity === 'P1' && f.target.includes('U1.29')), 'THM-01 must flag un-viad GND EPAD');
  assert.ok(v24Res.findings.some(f => f.ruleId === 'HS-09' && f.severity === 'P1' && f.nets.includes('PWM_OUT')), 'HS-09 must flag PWM_OUT passing under Y1');

  // 23. v0.25.0: deterministic auto-fixes for THM-01 thermal via array, HS-05 45° chamfer, HS-06 stub deletion & AI prompt
  const fixBoard25 = {
    name: 'v25_fix',
    components: [{ id: 'u45', designator: 'U45', name: 'CP2102', role: 'ic', x: 10, y: 10, layer: 1 }],
    pads: [
      { id: 'ep1', designator: 'U45', padNum: '29', net: 'GND', x: 10, y: 10, w: 3.2, h: 3.2, layer: 1, hole: 0 },
      { id: 'sp1', designator: 'U45', padNum: '1', net: 'USB_DP', x: 20, y: 20, w: 0.6, h: 0.6, layer: 1, hole: 0 },
    ],
    traces: [
      { id: 'h1', net: 'CLK_FAST', layer: 1, x1: 20, y1: 5, x2: 24, y2: 5, w: 0.2 },
      { id: 'h2', net: 'CLK_FAST', layer: 1, x1: 24, y1: 5, x2: 24, y2: 9, w: 0.2 },
      { id: 'sb1', net: 'USB_DP', layer: 1, x1: 20, y1: 20, x2: 23, y2: 20, w: 0.2 },
      { id: 'sb2', net: 'USB_DP', layer: 1, x1: 23, y1: 20, x2: 25, y2: 20, w: 0.2 },
    ],
    vias: [], copperRegions: [], keepouts: [], outlineBbox: [0, 0, 35, 30], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  };
  const r25 = M.buildAuditResult(fixBoard25);
  assert.ok(r25.findings.some(f => f.ruleId === 'THM-01'));
  assert.ok(r25.findings.some(f => f.ruleId === 'HS-05'));
  assert.ok(r25.findings.some(f => f.ruleId === 'HS-06'));
  const tSpots = M.buildThermalViaSpots({ x: 10, y: 10, w: 3.2, h: 3.2, layer: 1, net: 'GND' }, fixBoard25, 5);
  assert.strictEqual(tSpots.length, 5, '3.2x3.2 EPAD must fit 5 thermal vias');
  let vidSeq = 0, lidSeq = 0;
  const f25CreatedVias = [], f25CreatedLines = [], f25DeletedLines = [];
  const mockFix25 = {
    pcb_Drc: { check: async () => true },
    pcb_PrimitiveVia: {
      create: async (net, x, y) => { const id = 'tv' + (++vidSeq); f25CreatedVias.push({ id, net, x, y }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { ids.forEach(id => { const i = f25CreatedVias.findIndex(v => v.id === id); if (i >= 0) f25CreatedVias.splice(i, 1); }); },
    },
    pcb_PrimitiveLine: {
      create: async (net, layer, x1, y1, x2, y2) => { const id = 'nl' + (++lidSeq); f25CreatedLines.push({ id, net, layer, x1, y1, x2, y2 }); return { getState_PrimitiveId: () => id }; },
      delete: async (ids) => { f25DeletedLines.push(...ids); },
    },
    pcb_PrimitivePour: { rebuildAllCopperRegions: async () => true },
  };
  const ai25 = M.renderAiFixPrompt(r25, fixBoard25);
  assert.ok(ai25.includes('THM-01') && ai25.includes('HS-05') && ai25.includes('HS-06') && ai25.includes('pcb_PrimitiveLine.delete'));
  const tx25 = await M.applyPreviewFixes(r25, fixBoard25, mockFix25);
  assert.strictEqual(f25CreatedVias.length, 5, 'THM-01 must auto-place 5 thermal vias');
  assert.ok(tx25.actions.some(a => a.includes('散热过孔')));
  assert.ok(tx25.actions.some(a => a.includes('45°倒角')) && f25CreatedLines.length === 3, 'HS-05 must chamfer corner into 3 lines');
  assert.ok(tx25.actions.some(a => a.includes('清理残桩')) && f25DeletedLines.includes('sb2'), 'HS-06 must delete dangling stub sb2');
  // Rollback cleans everything back cleanly
  await M.rollbackPreviewFixes(tx25, mockFix25);
  assert.strictEqual(f25CreatedVias.length, 0, 'rollback must remove all thermal vias');

  // 24. v0.26.0: V4.1.140 mixed-case net normalization + 135° chamfered serpentine (zero HS-05 regression) + engineer waivers
  const caseRes = M.buildAuditResult({
    name: 'v4140_mixed_case',
    components: [
      { id: 'u1', designator: 'U1', name: 'LM324', role: 'ic', x: 10, y: 10, layer: 1 },
      { id: 'c1', designator: 'C1', name: '100nF', role: 'capacitor', x: 11, y: 10, layer: 1 },
    ],
    pads: [
      { id: 'p1', designator: 'U1', padNum: '4', net: 'power_VCC', x: 10, y: 10, w: 0.6, h: 0.6, layer: 1 },
      { id: 'p2', designator: 'C1', padNum: '1', net: 'power_VCC', x: 11, y: 10, w: 0.6, h: 0.6, layer: 1 },
      { id: 'p3', designator: 'C1', padNum: '2', net: 'power_GND', x: 12, y: 10, w: 0.6, h: 0.6, layer: 1 },
    ],
    traces: [
      { id: 't1', net: 'POWER_VCC', layer: 1, x1: 10, y1: 10, x2: 11, y2: 10, w: 0.4 },
    ],
    vias: [{ id: 'v1', net: 'POWER_GND', x: 12, y: 10, d: 0.6, hd: 0.3 }],
    copperRegions: [], keepouts: [], outlineBbox: [0, 0, 30, 20], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
  });
  assert.strictEqual(caseRes.stats.nets, 2, 'V4.1.140 mixed-case power_VCC/POWER_VCC must normalize to 2 nets, got ' + caseRes.stats.nets);

  // 135° chamfered serpentine must NEVER trigger HS-05 90° bend!
  const serpBoard = {
    name: 'serp_135',
    components: [], pads: [], vias: [], copperRegions: [], keepouts: [],
    outlineBbox: [0, 0, 50, 30], stackupOrder: [1, 2], drc: { executed: true, count: 0 },
    traces: [
      { id: 'sp1', net: 'PCIE_TX0_P', layer: 1, x1: 5, y1: 10, x2: 20, y2: 10, w: 0.15 },
      { id: 'sn1', net: 'PCIE_TX0_N', layer: 1, x1: 5, y1: 12, x2: 23, y2: 12, w: 0.15 },
    ],
  };
  const bump = M.buildSerpentineBump(serpBoard.traces[0], 1.5, 4.0, -1, serpBoard, 0.18);
  assert.ok(bump && bump.addedMm >= 1.1, '45° trapezoid bump must add >=1.1mm, got ' + JSON.stringify(bump));
  const afterSerp = M.buildAuditResult(Object.assign({}, serpBoard, {
    traces: [serpBoard.traces[1]].concat(bump.segs.map((s, i) => ({ id: 'ns' + i, net: 'PCIE_TX0_P', layer: 1, x1: s[0], y1: s[1], x2: s[2], y2: s[3], w: 0.15 }))),
  }));
  assert.strictEqual(afterSerp.findings.filter(f => f.ruleId === 'HS-05').length, 0, '135° serpentine must produce 0 HS-05 bend findings');

  // Engineer waivers recalculate score/verdict, hide from AI fix prompt, and disclose transparently in Markdown
  const wKey = M.findingKey(r25.findings.find(f => f.ruleId === 'THM-01'));
  const waivedRes = M.applyWaivers(r25, { [wKey]: true });
  assert.strictEqual(waivedRes.waivedCount, 1);
  assert.ok(waivedRes.score > r25.score, 'waiving a P1 finding must raise score');
  const waivedAi = M.renderAiFixPrompt(waivedRes, fixBoard25);
  assert.ok(!waivedAi.includes('THM-01') && waivedAi.includes('已排除 1 项工程师豁免'), 'AI fix prompt must exclude waived THM-01 and note waiver count');
  const waivedMd = M.renderMarkdownReport(waivedRes);
  assert.ok(waivedMd.includes('工程师豁免项（1 项') && waivedMd.includes('THM-01'), 'Markdown report must transparently audit waived findings');

  // 25. v0.27.0: LCSC BOM 配单 CSV export (auto-select verified drop_in_basic, never blindly swap review_alt)
  const lcscCsv = M.renderLcscOrderCsv({
    items: [
      {
        designators: ['R1', 'R2'], qty: 2, pkg: '0603', displayName: '10k 1%', currentSupplierId: 'C999999',
        status: 'drop_in_basic',
        swapCandidate: { supplierId: 'C25804', mpn: '0603WAF1002T5E', pkg: '0603', mfr: 'UNI-ROYAL', specDiff: { warnings: [] } },
      },
      {
        designators: ['C10'], qty: 1, pkg: '0805', displayName: '10uF 50V', currentSupplierId: 'C85858',
        current: { supplierId: 'C85858', mpn: 'CL21B106KBFNNNE', mfr: 'SAMSUNG' },
        status: 'review_alt',
        advisoryAlts: [{ supplierId: 'C15850', mpn: 'CL21A106KAYNNNE', specDiff: { warnings: ['耐压降额 50V→25V'] } }],
      },
      {
        designators: ['C1'], qty: 4, pkg: '0603', displayName: '100nF', currentSupplierId: 'C14663',
        current: { supplierId: 'C14663', mpn: 'CC0603KRX7R9BB104', mfr: 'YAGEO' },
        status: 'basic_ok',
      },
      {
        designators: ['U9'], qty: 1, pkg: 'QFN-16', displayName: 'CUSTOM_IC', currentSupplierId: '',
        status: 'not_found',
      },
    ],
  });
  assert.ok(lcscCsv.startsWith('\uFEFF'), 'LCSC CSV must start with UTF-8 BOM');
  const lcscLines = lcscCsv.slice(1).split('\r\n');
  assert.strictEqual(lcscLines.length, 5, 'header + 4 BOM rows');
  assert.ok(lcscLines[0].includes('商品编号') && lcscLines[0].includes('单套用量') && lcscLines[0].includes('位号'));
  assert.ok(lcscLines[1].includes('"C25804"') && lcscLines[1].includes('基础库直替') && lcscLines[1].includes('原:C999999'), 'drop_in_basic must export verified Basic Part C-code');
  assert.ok(lcscLines[2].includes('"C85858"') && lcscLines[2].includes('保留原型号') && lcscLines[2].includes('耐压降额 50V→25V'), 'review_alt must keep original C-code and preserve derating warning');
  assert.ok(lcscLines[3].includes('"C14663"') && lcscLines[3].includes('"4"'));
  assert.ok(lcscLines[4].includes('未命中立创系统库'));

  // 26. v0.28.0: PWR-02 / PWR-03 / DFM-03 / JLC-01/02/03 + JLC-02/03 auto-fix & rollback + offline interactive HTML bench
  const v28ViaState = new Map([['v_tiny', { hd: 0.20 / M.MIL_TO_MM, d: 0.35 / M.MIL_TO_MM }]]);
  const v28LineState = new Map([['t_thin', 0.10 / M.MIL_TO_MM]]);
  const v28Eda = {
    pcb_Drc: { check: async () => true },
    pcb_PrimitiveVia: {
      modify: async (id, opts) => {
        const st = v28ViaState.get(id);
        if (st) {
          if (opts.holeDiameter != null) st.hd = opts.holeDiameter;
          if (opts.diameter != null) st.d = opts.diameter;
        }
        return true;
      },
      create: async () => ({ getState_PrimitiveId: () => 'v_new' }),
      delete: async () => true,
    },
    pcb_PrimitiveLine: {
      modify: async (id, opts) => { if (opts.lineWidth != null) v28LineState.set(id, opts.lineWidth); return true; },
      create: async () => ({ getState_PrimitiveId: () => 'l_new' }),
      delete: async () => true,
    },
    pcb_PrimitivePour: { rebuildAllCopperRegions: async () => true },
    pcb_SelectControl: { doSelectPrimitives: async () => true, clearSelected: async () => true },
    pcb_Net: { unhighlightAllNets: async () => true },
  };
  const v28Board = {
    name: 'v28_jlc_and_bench</script>',
    components: [
      { id: 'u1', designator: 'U1', name: 'AMS1117-3.3', role: 'regulator', x: 30, y: 30, layer: 1 },
      { id: 'c1', designator: 'C1', name: '10uF', footprint: 'C0805', role: 'capacitor', x: 25, y: 30, layer: 1 },
      { id: 'c2', designator: 'C2', name: '100uF', footprint: 'CAP-SMD_D6.3X5.4', role: 'capacitor', x: 40, y: 30, layer: 1 },
      { id: 'c3', designator: 'C3', name: '47uF', footprint: 'CAP-SMD_D6.3X5.4', role: 'capacitor', x: 50, y: 30, layer: 1 },
      { id: 'c4', designator: 'C4', name: '100nF', footprint: 'C0805', role: 'capacitor', x: 0.6, y: 40, layer: 1 },
    ],
    pads: [
      { id: 'pu3', designator: 'U1', padNum: '3', net: '5V', x: 29, y: 30, w: 1.0, h: 1.0, layer: 1 },
      { id: 'pu2', designator: 'U1', padNum: '2', net: '3V3', x: 31, y: 30, w: 1.0, h: 1.0, layer: 1 },
      { id: 'pu1', designator: 'U1', padNum: '1', net: 'GND', x: 30, y: 29, w: 1.0, h: 1.0, layer: 1 },
      { id: 'pc1a', designator: 'C1', padNum: '1', net: '5V', x: 25, y: 30, w: 0.8, h: 0.8, layer: 1 },
      { id: 'pc1b', designator: 'C1', padNum: '2', net: 'GND', x: 26, y: 30, w: 0.8, h: 0.8, layer: 1 },
      { id: 'pc2a', designator: 'C2', padNum: '1', net: 'GND', x: 39, y: 30, w: 1.2, h: 1.2, layer: 1 },
      { id: 'pc2b', designator: 'C2', padNum: '2', net: '5V', x: 41, y: 30, w: 1.2, h: 1.2, layer: 1 },
      { id: 'pc3a', designator: 'C3', padNum: '1', net: 'GND', x: 49, y: 30, w: 1.2, h: 1.2, layer: 1 },
      { id: 'pc3b', designator: 'C3', padNum: '2', net: '-12V', x: 51, y: 30, w: 1.2, h: 1.2, layer: 1 },
      { id: 'pc4a', designator: 'C4', padNum: '1', net: '5V', x: 0.6, y: 40, w: 1.0, h: 1.0, layer: 1 },
      { id: 'pc4b', designator: 'C4', padNum: '2', net: 'GND', x: 2.0, y: 40, w: 1.0, h: 1.0, layer: 1 },
    ],
    traces: [{ id: 't_thin', net: 'SIG_A', layer: 1, x1: 20, y1: 10, x2: 30, y2: 10, w: 0.10 }],
    vias: [{ id: 'v_tiny', net: 'SIG_A', x: 20, y: 10, hd: 0.20, d: 0.35 }],
    copperRegions: [], keepouts: [], outlineBbox: [0, 0, 102.5, 80], stackupOrder: [1, 2],
    drc: { executed: true, count: 0, summaries: [] },
  };
  const r28 = M.buildAuditResult(v28Board);
  assert.ok(r28.findings.some(f => f.ruleId === 'PWR-02' && f.severity === 'P0' && f.nets.includes('3V3')), 'missing LDO output cap must trigger PWR-02 P0');
  assert.ok(r28.findings.some(f => f.ruleId === 'PWR-03' && f.severity === 'P0' && f.title.includes('C2')), 'reversed polarized cap C2 must trigger PWR-03 P0');
  assert.ok(!r28.findings.some(f => f.ruleId === 'PWR-03' && f.title.includes('C3')), 'negative rail cap C3 must NOT false-trigger PWR-03');
  assert.ok(r28.findings.some(f => f.ruleId === 'DFM-03' && f.target.includes('C4')), 'MLCC C4 near edge must trigger DFM-03');
  assert.ok(r28.findings.some(f => f.ruleId === 'JLC-01' && f.severity === 'INFO' && f.title.includes('2.5')));
  assert.ok(r28.findings.some(f => f.ruleId === 'JLC-02' && f.severity === 'P1'));
  assert.ok(r28.findings.some(f => f.ruleId === 'JLC-03' && f.severity === 'P1'));
  const tx28 = await M.applyPreviewFixes(r28, v28Board, v28Eda);
  assert.strictEqual(tx28.modifiedVias.length, 1, 'JLC-02 must upgrade undersized via');
  assert.ok(Math.abs(v28ViaState.get('v_tiny').hd * M.MIL_TO_MM - 0.30) < 0.01 && Math.abs(v28ViaState.get('v_tiny').d * M.MIL_TO_MM - 0.50) < 0.01);
  assert.strictEqual(tx28.modifiedLines.length, 1, 'JLC-03 must widen thin trace');
  assert.ok(Math.abs(v28LineState.get('t_thin') * M.MIL_TO_MM - 0.15) < 0.01);
  await M.rollbackPreviewFixes(tx28, v28Eda);
  assert.ok(Math.abs(v28ViaState.get('v_tiny').hd * M.MIL_TO_MM - 0.20) < 0.01 && Math.abs(v28LineState.get('t_thin') * M.MIL_TO_MM - 0.10) < 0.01, 'rollback must restore exact original via & trace dims');
  const htmlBench = M.renderBringupHtml(v28Board, M.buildBringupPlan(v28Board, r28), r28, { 'S0-1': { st: 'PASS', val: 'OL' } });
  assert.ok(htmlBench.includes('<!doctype html>') && htmlBench.includes('<svg') && htmlBench.includes('离线点测与排障工作台'));
  assert.ok(!htmlBench.includes('v28_jlc_and_bench</script>'), 'renderBringupHtml must escape </script> in embedded JSON');
  const mScr = htmlBench.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(mScr && mScr[1].length > 500, 'offline HTML must embed valid interactive JS');
  new (require('vm').Script)(mScr[1]);

  assert.strictEqual(await M.commitPreviewFixes(mockEda), true);
  assert.strictEqual(state.saved, 1, 'commit must save once');
  console.log('NODE_ENGINE_OK score=' + bad.score + ' tx_vias=' + tx.createdViaIds.length + ' tx_moves=' + tx.movedComponents.length);
})().catch(e => { console.error(e); process.exit(1); });
"""
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(script)
            tmp_js = Path(tf.name)
        try:
            proc = subprocess.run(
                [node, str(tmp_js), str(ENGINE_JS)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=15,
            )
        finally:
            tmp_js.unlink(missing_ok=True)
        self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        self.assertIn("NODE_ENGINE_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
