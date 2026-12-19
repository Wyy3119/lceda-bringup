# 复杂公开/官方示例板跨工程盲测报告（`v0.6.1`）

> 目的：验证 `lceda-bringup` 在**未参与开发的陌生真实工程**（共 **9 套**：从 2 器件无源 FPC 排线板到 **1,060 器件 / 6,529 焊盘 / 32,427 走线 / 6,646 过孔**的 H610 电脑主板完整版）上的解析稳定性、误报/召回率、DFT 物理间隙求解精度、1:1 针床 `.eprj3` 回读误差与端到端性能。
>
> 合规说明：本报告仅记录公开开源/官方示例工程的**脱敏实测统计指标**，不在仓库内再分发任何第三方原始 `.eprj3` / `.epro2` 工程包。

## 一、9 板跨工程总览对比表（修复后终测）

### A. 复杂公开开源板压测（新增 5 套，`v0.6.1`）

| 工程与公开来源 | 板框尺寸 (mm) | 器件 / 焊盘 / 走线 / 过孔 / 网络 | 层数 | `parse_errors` | `P0 / P1` | DFT 评分 | 1:1 针床 / 最大偏移 | 2D 看板体积 | 解析 / 全链路耗时 |
|---|---|---|---:|---:|---:|---:|---|---:|---|
| **H610 电脑主板完整版**（`easyeda/easyeda-viewer`, Apache-2.0） | `179.95 × 224.87` | `1,060 / 6,529 / 32,427 / 6,646 / 1,046` | `119` | **`0`** | **`0 / 0`** | `57.6` | `53p` / `0.00015 mm` | `5,084.7 KB` | `5,047 ms` / **`8,719 ms`** |
| **星轨钟 144-LED**（`budoyh/Astra-Orbit-Clock`） | `146.00 × 146.00`（圆） | `355 / 1,000 / 2,292 / 548 / 325` | `60` | **`0`** | **`0 / 0`** | `84.5` | `11p` / `0.00017 mm` | `575.6 KB` | `375 ms` / **`860 ms`** |
| **立创·ESP32S31 开发板**（`easyeda/easyeda-viewer`, Apache-2.0） | `38.00 × 38.70` | `291 / 939 / 3,850 / 613 / 207` | `64` | **`0`** | **`0 / 2`** | `54.8` | `42p` / `0.00016 mm` | `765.4 KB` | `500 ms` / **`1,063 ms`** |
| **CH32H417 200MHz 逻辑分析仪**（`Calvariaa/CH32H417_Logic_Analyzer_Mini`, GPL-3.0） | `33.38 × 33.38` | `90 / 376 / 1,086 / 250 / 75` | `63` | **`0`** | **`0 / 0`** | `72.5` | `8p` / `0.00015 mm` | `288.2 KB` | `234 ms` / **`484 ms`** |
| **瑞萨 RA6E2 多板工程**（`easyeda/easyeda-viewer`, Apache-2.0） | `53.34 × 22.86` | `35 / 175 / 485 / 113 / 46` | `119` | **`0`** | **`0 / 1`** | `90.0` | `7p` / `0.00016 mm` | `186.9 KB` | `187 ms` / **`375 ms`** |

### B. 首批官方/公开示例板盲测（4 套，`v0.6.0`）

| 工程类别（示例名） | 板框尺寸 (mm) | 器件 / 焊盘 / 走线 / 过孔 / 网络 | `parse_errors` | `P0 / P1` | DFT 评分 | 1:1 针床探针 / 最大偏移 | 2D 看板体积 | 解析 / 全链路耗时 |
|---|---|---|---:|---:|---:|---|---:|---|
| **高密度电机控制板**（`FOC_LL_Board2.eprj3`） | `62.00 × 42.00` | `133 / 491 / 1,352 / 432 / 94` | **`0`** | `0 / 0` | `65.0` | `20p` / `0.00015 mm` | `368.9 KB` | `156 ms` / **`468 ms`** |
| **3D 外壳控制主板**（`enclosure3d.epro2`） | 见工程 | `42 / 145 / 239 / 24 / 28` | **`0`** | `0 / 0` | `90.0` | `6p` / `0.00015 mm` | `146.3 KB` | `422 ms` / **`563 ms`** |
| **快速上手运放板**（`quickstart.epro2`） | 见工程 | `33 / 83 / 98 / 0 / 17` | **`0`** | `0 / 2` | `90.0` | `3p` / `0.00011 mm` | `124.7 KB` | `171 ms` / **`265 ms`** |
| **无源 16 路 FPC 板**（`fpc_stiffener.epro2`） | 见工程 | `2 / 36 / 16 / 0 / 16` | **`0`** | `0 / 0` | `50.0` | `8p` / `0.00008 mm` | `76.3 KB` | `<1 ms` / **`47 ms`** |

> 全链路包含：`load_project` → `run_circuit_audit` → `generate_bringup_plan` → `trace_fault` → `analyze_dft_accessibility` → `generate_pogo_fixture_eprj3`（含回读闭环校验）→ `render_board_viewer_html`（生成完整离线交互 HTML）。

## 二、`v0.6.1` 压测捕抓并根治的 7 项真实缺陷（修复前 vs 修复后）

| 缺陷 | 触发工程 | 修复前现象 | 根因与修复方案 | 修复后实测结果 |
|---|---|---|---|---|
| **1. 高速差分线误归入 UART** | `H610`、`CH32H417_LA` | `H610` `uart` 混入 `76` 条 `DDI2_* / EXP_A_* / LAN1_*`（共 78 条）；`CH32H417_LA` 混入 `8` 条 `RX1_N/P ~ TX2_N/P` | [circuit_audit.py](../../src/lceda_bringup/circuit_audit.py) 新增 `_DIFF_OR_HS_RE` 排除差分/高速通道后缀与前缀 | `H610` 仅剩 `['RXD', 'TXD']`；`CH32H417_LA` 精准保留真实调试口 `['TX1']`（`U1.53 → H2.2`） |
| **2. 电源控制/反馈信号误判电源轨** | `H610` | `FB_VCCSM`、`VDDQ_EN` 误报 `2` 条 `P1/PWR-01`；`+VCC1P8_PROC_PGD`、`VCCST_OVERRIDE` 混入电源轨（共 `47` 条） | 扩充 `_NON_POWER_PREFIX_RE` 与 `_NON_POWER_SUFFIX_RE`（`EN/FB/PG/PGD/OVERRIDE` 等），并保留 `*_SW` 负载开关电源轨 | `H610` 电源轨收敛至 `38` 条、`P0=0 / P1=0`；`ESP32S31` 全部 `18` 条电源轨（含 `3V3_EXT_SW` 等）完整保留 |
| **3. `USB` 子串优先级盖过 `U\d+` 芯片位号** | `ESP32S31` | `U17`（`FUSB303BTMX`）被误判为 `connector`，引发 **`2` 条虚假 `P0/IF-04`**（`OTG_CC1/CC2`） | [project_loader.py](../../src/lceda_bringup/project_loader.py) 将 `^(U\|IC)\d+` 提升至 `"USB"` 连接器关键词匹配之前 | `U17` 正确判为 `ic`，`ESP32S31` 虚假 `P0` 清零（`P0=0 / P1=2`） |
| **4. 器件描述词劫持角色分类** | `ESP32S31` | `Q6(2N7002DW)`、`U20(TPS22917DBVR)`、`L6(BLM18KG601SN1D)` 因规格描述含“导通电阻/直流电阻”误判为 `resistor`；`U1(RX8130CE)` 误入 `crystals` | `load_project()` 仅将分类 `tags`（不拼接 `description`）传入 `classify_component_role()` | `Q6 → other`、`U20 → ic`、`L6 → inductor`，`crystals` 精准收敛为 `['X1(40MHz)']` |
| **5. 英文 LCSC 分类标签未识别** | `H610` | `PR61/PR28/MR120`（`['Resistors', 'Chip Resistor']`）、`AC28`（`['Capacitors']`）、`AFB12`（`['Ferrite Beads']`）、`PU10`（`['栅极驱动IC']`）误落为 `other` | `classify_component_role()` 补齐中英双语分类词（`RESISTOR`/`CAPACITOR`/`INDUCTOR`/`FERRITE BEAD`/`电源芯片`/`驱动IC`/`接口芯片`/`GATE DRIVER`） | `PR61/PR28/MR120` 正确判为 `resistor`（`H610` 8 条 `RT9624/GT/VSM01` 自举电阻误报清零 → `P0=0 / P1=0`） |
| **6. 圆形板框 `CIRCLE` 与国巨 `RC*` 料号未解析** | `Astra_Orbit_Clock`、`ESP32S31` | 圆形板框返回 `0.00 × 0.00 mm`；`RC0201JR-074K7L` 等贴片电阻阻值返回 `None` | `_extract_poly_bounds_mm()` 支持 `["CIRCLE", cx, cy, r]`；`decode_resistance_ohm()` 新增国巨 `RC\d{4}...` 规则 | 星轨钟板框精准还原 **`146.00 × 146.00 mm`**；`RC0201JR-074K7L → 4700 Ω`、`RC0201FR-070RL → 0 Ω` |
| **7. 千器件级主板 DFT/针床 $O(N^2)$ 瓶颈** | `H610` | `load=4,687 ms`，`total=46,484 ms`（非加载计算耗时 **`41.80 s`**，占总耗时 ~90%） | [dft_fixture.py](../../src/lceda_bringup/dft_fixture.py) 引入 2D 网格空间索引 `_PadSpatialIndex`（按环外扩早停 + `(edge_d, center_d)` 确定性决胜），并复用 `audit` / `sidx` / `ranked_cache` | `H610` `load=5,047 ms`，`total=8,719 ms`（非加载耗时降至 **`3.67 s`**，**非加载提速 `11.4×` / 整链路提速 `5.33×`**），随机稠密焊盘与暴力法 100% 数值一致 |

## 三、逐板实测发现与已知边界

### 1. H610 电脑主板完整版（1,060 器件 / 6,529 焊盘 / 32,427 走线 / 6,646 过孔）
- 零解析错误提取 119 层完整网表与 `179.95 × 224.87 mm` ATX/mATX 级板框，`P0=0 / P1=0`。
- 识别出 `38` 条真实电源轨、`3` 颗晶振（`Y1 38.4 MHz`、`X1 32.768 kHz`、`LY2 25 MHz`）、SPI 与 UART；DFT `54/54` 关键网络可达（高密度主板仅 `17/54` 满足严格安全铜隙、`22/54` 适合底层针床，综合分 `57.6`），生成 `53` 探针 1:1 测试底板 `.eprj3` 最大误差 **`0.00015 mm`**。
- **已知边界（诚实记录）**：`v0.6.1` 时差分对识别聚焦 `USB / CAN / RS485`；在 **`v0.7.0`** 中已扩展至 `PCIe / DDI / DP / HDMI / SATA / LAN / MIPI / LVDS / DDR` 并新增 `HS-01 ~ HS-08` 高速 SI/EMI/PI 审计包，下节展示真实 5 板实测数据。

## 四、`v0.7.0` 高速 SI / EMI / PI 与 AI 画板盲区压测结果（`HS-01 ~ HS-08`）

针对业界公认“AI 画板 DRC 能过但高频物理翻车”的 8 大盲区，新增 [highspeed_audit.py](../../src/lceda_bringup/highspeed_audit.py) 与第 4 套公开反面教材 [`cases/04_ai_highspeed_pitfalls`](../../cases/04_ai_highspeed_pitfalls)（一次触发 **`8/8`** 类高速风险），并在全部 5 块复杂真实公开 `.epro2` 上实弹复测（补齐 `ARC` 圆弧离散、`POUR`/`POURED`/`FILL`/`REGION` 铜皮解析与 `LAYER_PHYS` 叠层顺序）：

| 工程 | 走线（含圆弧） | 铜皮/禁布区 | 物理叠层 | 介质配置 | 扩展差分对 | 跨分割检查 | `P0 / P1 (HS)` | `HS-01..08` 检出总数 | 加载 / 审计耗时 |
|---|---:|---:|---|---|---:|---:|---|---|---|
| **H610 电脑主板完整版** | `32,427` | `1,484` | `[1,15,16,17,18,2]` | `False` | **`59`** | ✅ 已启用 | `0 / 60 (60)` | `9 / 28 / 0 / 60 / 11 / 68 / 322 / 0` | `4,899.5 ms` / **`3,273.3 ms`** |
| **立创·ESP32S31 开发板** | `3,893` | `275` | `[1,15,16,17,18,2]` | `False` | `2` | ✅ 已启用 | `0 / 9 (7)` | `0 / 0 / 1 / 1 / 1 / 0 / 4 / 0` | `869.6 ms` / **`42.2 ms`** |
| **瑞萨 RA6E2 多板工程** | `1,182` | `60` | `[]` | `False` | `0` | ✅ 已启用 | `0 / 11 (10)` | `0 / 0 / 0 / 1 / 0 / 1 / 10 / 0` | `181.8 ms` / **`7.4 ms`** |
| **CH32H417 逻辑分析仪** | `2,671` | `36` | `[1,15,16,2]` | `False` | `0` | ⏭ 无邻近地层 | `0 / 1 (1)` | `0 / 0 / 0 / 0 / 0 / 0 / 0 / 1` | `251.7 ms` / **`9.5 ms`** |
| **星轨钟 144-LED** | `2,292` | `27` | `[1,2]` | **`True`** | `0` | ✅ 已启用 | `0 / 19 (19)` | `0 / 60 / 0 / 0 / 1 / 1 / 131 / 1` | `391.8 ms` / **`74.8 ms`** |

> 关键说明：
> - **诚实阻抗边界**：仅在工程实际配置了介电常数与介质厚度（如星轨钟 `dielectric_configured=True`）时标明具备介质叠层输入，其余工程明确标为 `geometry_continuity_only`，**绝不编造虚假 50Ω/90Ω/100Ω 数值**。
> - **性能优化**：`CopperRegion.ring_bboxes` 预缓存 + `10 mm` 区域网格 + `HS-04` `3W` 边界外扩修正 + 12% 实质 GND 平面门槛，使 `H610` 1,484 个多边形的审计耗时从 `53.94 s` 压至 **`3.27 s`**（**`16.5×` 提速**）。

## 五、复现方式

在仓库根目录执行：

```bash
python -m unittest discover -s tests -v
PYTHONPATH=src python scripts/run_cases_demo.py
PYTHONPATH=src python -c "
from pathlib import Path
from lceda_bringup import load_project, run_circuit_audit, analyze_dft_accessibility
p = load_project(Path('path/to/any_project.eprj3_or_epro2'))
print(p.summary())
print(run_circuit_audit(p)['summary'])
print(analyze_dft_accessibility(p)['summary'])
"
```
