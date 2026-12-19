# 复杂公开/官方示例板跨工程盲测报告（`v0.6.0`）

> 目的：验证 `lceda-bringup` 在**未参与开发的陌生工程**（覆盖 133 器件高密度电机控制板、3D 外壳主板、模拟运放快速上手板与无源 16 路 FPC 排线板）上的解析稳定性、体检误报/召回率、DFT 物理间隙求解、1:1 针床 `.eprj3` 回读精度与端到端耗时。
>
> 说明：本报告仅记录公开/官方示例工程的**脱敏实测统计指标**，不在仓库内再分发第三方原始 `.eprj3` / `.epro2` 工程包。

## 一、总览对比表

| 工程类别（示例名） | 板框尺寸 (mm) | 器件 / 焊盘 / 走线 / 过孔 / 网络 | `parse_errors` | `P0 / P1` | DFT 评分 | 1:1 针床探针 / 最大偏移 | 2D 看板体积 | 解析 / 全链路耗时 |
|---|---|---|---:|---:|---:|---|---:|---|
| **高密度电机控制板**（`FOC_LL_Board2.eprj3`） | `62.00 × 42.00` | `133 / 491 / 1,352 / 432 / 94` | **`0`** | `0 / 0` | `65.0` | `20` 探针 / `0.00015 mm` | `368.9 KB` | `156 ms` / **`468 ms`** |
| **3D 外壳控制主板**（`enclosure3d.epro2`） | 见工程 | `42 / 145 / 239 / 24 / 28` | **`0`** | `0 / 0` | `90.0` | `6` 探针 / `0.00015 mm` | `146.3 KB` | `422 ms` / **`563 ms`** |
| **快速上手运放板**（`quickstart.epro2`） | 见工程 | `33 / 83 / 98 / 0 / 17` | **`0`** | `0 / 2` | `90.0` | `3` 探针 / `0.00011 mm` | `124.7 KB` | `171 ms` / **`265 ms`** |
| **无源 16 路 FPC 板**（`fpc_stiffener.epro2`） | 见工程 | `2 / 36 / 16 / 0 / 16` | **`0`** | `0 / 0` | `50.0` | `8` 探针 / `0.00008 mm` | `76.3 KB` | `<1 ms` / **`47 ms`** |

> 全链路包含：`load_project` → `run_circuit_audit` → `generate_bringup_plan` → `trace_fault` → `analyze_dft_accessibility` → `generate_pogo_fixture_eprj3`（含回读闭环校验）→ `render_board_viewer_html`（生成完整离线交互 HTML）。

## 二、逐板实测发现与工程价值

### 1. 高密度电机控制板（`FOC_LL_Board2.eprj3`，133 器件 / 94 网络 / 264 图层）
- **电源树自动识别（6 条）**：`3V3`、`5V`、`5V_BUCK`、`SWD_5V`、`USB_5V`、`VBAT_IN`。
- **通信与时钟识别**：USB 差分对（`USB_DP / USB_DM`）、双路 I2C（`ENC0_SCL / ENC0_SDA`、`ENC1_SCL / ENC1_SDA`）、UART（`UART_RX / UART_TX`）与 `8 MHz` 晶振（`X1`）。
- **电路审计**：`0 P0 / 0 P1`（正常高密度板 **0 误报**）。
- **症状反查（`3V3 短路`）**：Top 5 嫌疑精准按跨地 MLCC 电容排序：`C12 → C13 → C20 → C21 → C22`。
- **DFT 物理间隙求解**：`20` 个关键网络全部可达（`reachable=20/20`），但在 `62 × 42 mm` 高密度布局下诚实识别出仅 `6/20` 满足严格安全铜隙、`16/20` 适合底层 Pogo-Pin 探针（综合分 `65.0`）；自动生成 20 探针 1:1 测试底板 `.eprj3`，回读最大坐标误差 **`0.00015 mm`**。

### 2. 3D 外壳控制主板（`enclosure3d.epro2`，42 器件 / 28 网络）
- 成功穿透 3D 外壳/辅助结构层完成网表与焊盘坐标提取，`parse_errors=0`，`0 P0 / 0 P1`，`DFT=90.0`，生成 6 探针 1:1 针床最大偏移 **`0.00015 mm`**。

### 3. 快速上手运放板（`quickstart.epro2`，33 器件 / 17 网络）
- **精准抓出 2 条真实设计复核项**：
  - `[P1/PWR-01] VCC`：电源轨 `VCC` 连接了有源器件但未检测到对地去耦电容，建议就近补加 `100 nF` 退耦电容；
  - `[P1/PWR-01] VCC_IN`：电源轨 `VCC_IN` 连接了有源器件但未检测到对地去耦电容，建议就近补加 `100 nF` 退耦电容。
- `DFT=90.0`，生成 3 探针 1:1 针床最大偏移 **`0.00011 mm`**。

### 4. 无源 16 路 FPC 排线板（`fpc_stiffener.epro2`，2 器件 / 16 网络）
- 验证无电源轨/无主控的纯无源排线板不会触发除零或空指针异常，DFT 自动回退选取 8 个关键信号焊盘，最大偏移 **`0.00008 mm`**。

## 三、盲测顺带加固的解析健壮性

- 修复了 [project_loader.py](../../src/lceda_bringup/project_loader.py) 中 `_iter_pcb_source()` 仅按 `.epro2/.zip` 扩展名识别压缩容器的问题：抽离 `_read_pcb_from_zip()` 后，同时兼容 `.eprj3` 目录内或独立传入的 **ZIP 容器化 `.epcb2`** 文件（实测遇到损坏 ZIP 时维持 Fail-Closed 抛出 `BadZipFile`，不静默吞错）。

## 四、复现方式

在仓库根目录执行：

```bash
PYTHONPATH=src python -c "
from pathlib import Path
from lceda_bringup import load_project, run_circuit_audit, analyze_dft_accessibility
p = load_project(Path('path/to/any_project.eprj3_or_epro2'))
print(p.summary())
print(run_circuit_audit(p)['summary'])
print(analyze_dft_accessibility(p)['summary'])
"
```
