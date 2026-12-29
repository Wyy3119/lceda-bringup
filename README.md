# LCEDA-Bringup — 嘉立创 `.eprj3` 硬件上电调试与电路防呆套件

> **#嘉立创EDA AI生态热身赛** · 工具生态赛道（100% 原创开源项目 · MIT 协议） · [演示视频（抖音）](https://www.douyin.com/video/7720880205228707098) · [真实 AI/开源板盲测报告](docs/benchmarks/real_rev1_blind_test.md)

## 原生插件：下单前照妖镜（`.eext`，`v0.28.0` 零环境即装即用）

**「DRC 通过 ≠ 焊出来能用！」** 除命令行与 MCP Server 外，`lceda-bringup` 现已内置嘉立创 EDA 专业版原生插件 **[`extension/dist/lceda-bringup-mirror_v0.28.0.eext`](extension/dist/lceda-bringup-mirror_v0.28.0.eext)**（纯本地运行、零 Python/服务器依赖，含 `CHANGELOG.md` 满足 [扩展市场上架规范](docs/MARKETPLACE_PUBLISH.md)）：

- 打开嘉立创 EDA 专业版 → **高级 → 扩展管理器 → 导入扩展** → 选择 `lceda-bringup-mirror_v0.28.0.eext` 启用；
- 顶部三大闭环入口：**① 体检 & 试修**（毫秒级对照原生严格 DRC 与照妖镜评分，覆盖 **`PWR-02` 稳压器输出缺滤波电容、`PWR-03` 极性电容反接、`DFM-03` MLCC 距板边易掰裂、`JLC-01/02/03` 嘉立创免费/经济工艺红线（`100×100 mm` 板框 / `0.30/0.45 mm` 过孔 / `5 mil` 线宽）** 及 `LED-01`、`NET-01`、`MCU-02`、`THM-01`、`HS-01~09` 全规则，与 Python CLI/MCP 完全对齐；「试修」支持 **`JLC-02/03` 经济工艺过孔放大与超细线加粗（公开违规板实机原生严格 DRC `13 → 7`）、`THM-01` 散热焊盘打孔阵列、`HS-05` 45° 倒角、`HS-06` 残桩清理、`HS-01` 135° 蛇形等长**、`POUR-02`、`HS-02`、`HS-08`，顶部实时展示**试修前后评分与 `P0/P1` 涨幅横幅**，每步 DRC 护卫可保存/回退；支持每卡片**「忽略」工程师豁免白名单**与可执行「AI 修复」脚本，兼容 `V4.1.140+` 混合大小写网络名）；**② 降本**（直连嘉立创系统库实时识别 `Basic` / `Extended` / 未入库，并发预取提速 `3.3–3.9×`，展示**主频/Flash/RAM/供电范围/耐压/精度/温漂差异**并提醒最低电压收窄与耐压降额，支持分类筛选与搜索、合单提示、**一键批量试换安全基础库**、一键导出**可直接上传立创商城的「立创配单 CSV」**与「降本分析 CSV」，零假价格）；**③ 点测**（与成熟开源 iBOM 焊接清单互补，专注 **防冒烟 3 阶段上电点测单** + **实测阻值/电压录入自动判 `过/挂`** + **故障症状反查嫌疑器件**，点击红/黑表笔落点直达画布并避免 GND 铺铜泛白，并支持**一键导出单文件「离线 2D 交互点测工作台 HTML」**，脱离嘉立创在电脑/平板/手机焊台直接缩放查表笔与反查故障）；
- `v0.17.0 ~ v0.28.0` 已在 **69 块公开开源/AI `.eprj3`/`.epro2` 工程**上完成盲测与真机验证（`volti` 一键试修 **`52 → 70 (+18)`**、`case2-violations` `JLC-02/03` 试修原生 DRC **`13 → 7`** 且 100% 精确回退、`Bridgeguard` 命中 `TP4056 VBAT` 缺输出滤波电容 `PWR-02`、`C08B` 命中仅超免费券 `5.2 mm` 的 `JLC-01`、`PWR-03`/`DFM-03` 69 板 0 误报），详见 [11 块工程 BOM 降本与几何回归报告](docs/benchmarks/real_bom_costdown_v0.17.0.md)、[v0.15.0 历史试修报告](docs/benchmarks/real_board_repair_v0.15.0.md) 与 [60+ 块盲测报告](docs/benchmarks/real_rev1_blind_test.md)。

### 原生 `.eext` 插件三大闭环与离线 2D 焊台实拍（均采自公开开源 `.eprj3` 真机实测）

| ① 体检 & 协调试修（`Volti` 实机 `52 → 70 (+18)`） | ② BOM 降本 & 立创配单 CSV（`OpenEMG` 实时系统库） | ③ 防冒烟点测 & 故障反查（`aht20-node` `3V3 短路`） |
| :---: | :---: | :---: |
| ![Native Ext AutoFix Volti](docs/images/ext_autofix_volti.png) | ![Native Ext BOM OpenEMG](docs/images/ext_bom_openemg.png) | ![Native Ext Bringup AHT20](docs/images/ext_bringup_aht20.png) |

| 插件一键导出的单文件「离线 2D 交互点测工作台 HTML」（仅 ~55 KB · 焊台浏览器脱离嘉立创直接缩放反查） |
| :---: |
| ![Offline Interactive HTML Workbench](docs/images/ext_offline_bench_aht20.png) |

[![CI](https://github.com/Wyy3119/lceda-bringup/actions/workflows/ci.yml/badge.svg)](https://github.com/Wyy3119/lceda-bringup/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-Zero-2EA44F?style=flat-square)](#快速开始)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

## 实机效果预览

| 交互式 2D 上电工单与实测验收单（`v0.6.1`） | 故障现象反查 + 红表笔定位（`P0/IF-04`） |
| :---: | :---: |
| ![2D Bring-up Plan & Logger](docs/images/viewer_2d_plan.png) | ![2D Fault Trace](docs/images/viewer_2d_trace.png) |

| 嘉立创专业版真机 · 140 器件开发板辅助层净化高亮 | 嘉立创专业版真机 · `+5V` 主干原生定位特写 |
| :---: | :---: |
| ![Live LCEDA Pro 140-comp](docs/images/live_eda_140comp.png) | ![Live LCEDA Pro Zoom](docs/images/live_eda_zoom.png) |

![10 Model Vendors Benchmark](docs/images/benchmark_10_vendors.png)

## 为什么做这个工具？

画完 PCB 通过嘉立创自带 DRC，**并不等于板子焊完一通电就能正常跑起来**。日常做板子和硬件测试时，最折磨人、也最容易烧芯片的恰恰是 **「画完板 → 打样前电路核验 → 焊完上电点测（Bring-up）→ 故障定位」** 这一段：

1. **DRC 查不出的电路级翻车坑**：I2C 忘加 4.7 kΩ 上拉、USB Type-C `CC1/CC2` 漏接或误共用单颗 5.1 kΩ 电阻（插双头 C 线输出 0 V）、CAN/RS485 忘留 120 Ω 终端电阻、电源轨与通信线没留测试焊盘/测试点、STM32 `BOOT0`/`NRST` 或 ESP32 Strapping 引脚配置疏忽；
2. **新板首电怕冒烟**：刚焊好的板子直接插电容易烧主控，但人工翻图纸找“哪两个焊盘量 3.3 V 对地阻值最顺手”又慢又容易点错；
3. **出故障对着图纸干瞪眼**：上电发现“3.3 V 短路”或“I2C 读不到数据”，需要顺着网表找出整条链路上所有相关的电阻、电容和 IC 引脚逐个用万用表排查。

**`lceda-bringup`** 直接以嘉立创 EDA 专业版 **`.eprj3` 工程目录**（同时兼容 `.epro2` 归档）与原生 **`lceda-pro` CLI** 为起点，零第三方 Python 依赖，提供从打样前体检到上电排错的完整工具链：

- 🔍 **打样前电路防呆 + 高速 SI/EMI/AI 盲区体检（`audit`）**：除电源树、5 大通信接口与 MCU 启动脚外，覆盖 **`LED-01 / NET-01 / MCU-02 / THM-01`** 与 **`HS-01 ~ HS-09`** 纯几何高速审计（专治“AI 画板 DRC 通过但高频翻车”：`PCIe/DDI/HDMI/LAN/MIPI/DDR` 差分扩域、换层回流地孔、去耦物理距离、`3W` 串扰、直角/线宽突变、悬挂 `Stub`、参考地平面跨分割、板边安全边距/细电源线与晶振下穿线），可在 2D 看板一键标出全部高速风险位置；
- ⚡ **一键生成上电防冒烟 Bring-up 点测工单（`plan`）**：自动生成分阶段实测清单（Stage 0 外观与断电蜂鸣档测短路 → Stage 1 上电测电源轨电压 → Stage 2 时钟与外设接口核对），并自动推荐每条电源轨最易下表笔的物理焊盘与坐标；
- 🧭 **故障现象反向链路追踪（`trace`）**：输入“3V3 短路”“3.3V 没电压”“I2C 无响应”“USB 无法识别”或任意位号/网名，沿电源树与网表自动反推上下游供电链路、推荐表笔坐标与按维修概率排序的嫌疑器件；
- 🗺️ **交互式 2D 点测与实测验收看板（`view`）**：零外部 CDN 依赖生成单文件 HTML/SVG 板图，点击工单步骤或输入故障关键词实时高亮目标网络走线、红黑表笔落点与嫌疑器件编号；**支持原地录入阻值/电压实测值（自动判定 `PASS / FAIL`，`FAIL` 一键跳转故障反查）、本地自动保存与一键导出 Markdown/JSON 调试报告**；
- 📐 **DFT 可测性间隙求解 & 1:1 针床底板 `.eprj3` 生成（`dft` / `fixture`）**：计算所有关键电源/通信测点的边缘铜隙与中心距，自动避开细脚与探针碰撞，1:1 生成零偏移 Pogo-Pin 测试架底板 `.eprj3` 工程与引脚映射表并执行回读闭环自检；
- 🤖 **原生画布联动 + CLI 门禁 + 标准 MCP Server + 多模型兼容（`doctor` / `drc` / `gate` / `live` / `mcp` / `explain`）**：直接联动本机嘉立创专业版 `lceda-pro` CLI 执行无头严格 DRC（Fail-Closed），支持自动隐藏 3D 外壳/机械等辅助层、原生高亮故障网络、选中并缩放定位嫌疑器件、导出高清画布 PNG 与真实 3D `.obj`/`.step` 模型；内置标准 Stdio MCP Server（8 工具）与 `SKILL.md`，已实测通过 **10 家**大模型厂商同任务验证。

---

## 项目架构

```text
lceda-bringup/
├── src/lceda_bringup/
│   ├── project_loader.py   # 零依赖 .eprj3 / .epcb2 / .epro2 工程解析与网表模型
│   ├── circuit_audit.py    # 电源轨、5 大通信接口、MCU 启动脚与测试点体检引擎
│   ├── highspeed_audit.py  # 高速 SI/EMI/PI 与 AI 画板盲区几何审计引擎（HS-01 ~ HS-09）
│   ├── bringup_plan.py     # 分阶段上电防冒烟点测工单与最佳表笔焊盘推荐
│   ├── fault_tracer.py     # 故障现象 → 电源树/网表嫌疑器件反向追踪引擎
│   ├── board_viewer.py     # 零依赖交互式 2D PCB 点测与故障高亮网页生成器
│   ├── dft_fixture.py      # DFT 物理间隙求解器 + 1:1 Pogo-Pin 测试底板 .eprj3 生成器
│   ├── drc_runner.py       # 嘉立创 lceda-pro CLI 原生无头严格 DRC 门禁封装（Fail-Closed）
│   ├── live_eda.py         # 嘉立创原生画布联动（净化图层/高亮网络/器件定位/导出 PNG 与 3D）
│   ├── mcp_server.py       # 标准 JSON-RPC 2.0 Stdio MCP Server（8 工具）
│   ├── llm_client.py       # 零依赖多模型厂商适配器（10 家厂商）
│   └── cli.py              # 统一命令行入口 `lceda-bringup`
├── SKILL.md                # AI Coding Agent 即装即用技能定义文件
├── cases/                  # 4 套完全公开原创 .eprj3 演示工程与验收说明
│   ├── 01_stm32_sensor_node/
│   ├── 02_esp32_typec_pitfalls/
│   ├── 03_industrial_can_rs485/
│   └── 04_ai_highspeed_pitfalls/
├── scripts/
│   ├── build_public_cases.py  # 原创公开 .eprj3 演示工程生成器
│   ├── run_cases_demo.py      # 评委/开发者一键批跑全套案例演示脚本
│   └── benchmark_models.py    # 多模型厂商（10 家厂商）同任务兼容评测脚本
├── tests/                  # 自动化单元测试（35/35 unittest，含 JS 引擎回归）
├── ACCEPTANCE.md           # 赛事目标验收表与阶段实测记录
└── pyproject.toml
```

---

## 快速开始

> 仅需 **Python 3.10+**，无任何第三方依赖（`git clone` 后立即可跑）。

```bash
# 1. 克隆仓库
git clone https://github.com/Wyy3119/lceda-bringup.git
cd lceda-bringup

# 2. 运行全部单元测试（35/35 通过）
python -m unittest discover -s tests -v

# 2.5 一键批跑仓库内置 4 套公开 .eprj3 案例（产出工单/反查报告/2D 看板/1:1 针床 .eprj3）
PYTHONPATH=src python scripts/run_cases_demo.py

# 3. 对 .eprj3 工程目录或 .epro2 工程包运行电路体检
PYTHONPATH=src python -m lceda_bringup audit <path/to/project.eprj3>

# 4. 生成分阶段上电防冒烟点测工单（Markdown / JSON）
PYTHONPATH=src python -m lceda_bringup plan <path/to/project.eprj3> --format md

# 5. 输入故障现象反查嫌疑器件链路与推荐测点
PYTHONPATH=src python -m lceda_bringup trace <path/to/project.eprj3> "3V3 短路" --format md

# 6. 生成单文件离线 2D 交互式点测与故障高亮网页看板（加 --open 自动浏览器打开）
PYTHONPATH=src python -m lceda_bringup view <path/to/project.eprj3> --symptom "3V3 短路" -o bringup_viewer.html --open

# 7. DFT 可测性物理间隙评估与 1:1 Pogo-Pin 针床测试底板 .eprj3 生成
PYTHONPATH=src python -m lceda_bringup dft <path/to/project.eprj3>
PYTHONPATH=src python -m lceda_bringup fixture <path/to/project.eprj3> -o ./fixture_out

# 8. 本机嘉立创专业版原生严格 DRC 门禁、联合门禁与真实画布联动（Fail-Closed）
PYTHONPATH=src python -m lceda_bringup doctor
PYTHONPATH=src python -m lceda_bringup gate <path/to/project.eprj3>
PYTHONPATH=src python -m lceda_bringup live <path/to/project.eprj3> --symptom "3V3 短路" --zoom focus --snapshot live.png

# 9. 作为标准 MCP Server 挂载至 AI 宿主（JSON-RPC 2.0 Stdio，8 工具）
PYTHONPATH=src python -m lceda_bringup mcp
```

### AI 宿主 MCP 一键接入配置示例（Cursor / Claude Code / Antigravity / WorkBuddy）

```json
{
  "mcpServers": {
    "lceda-bringup": {
      "command": "python",
      "args": ["-m", "lceda_bringup", "mcp"],
      "env": {
        "PYTHONPATH": "/path/to/lceda-bringup/src"
      }
    }
  }
}
```

---

## 多模型厂商同任务兼容性实测（10/10 全通过 · 单版本复现日志已落盘）

在公开缺陷板 [`cases/02_esp32_typec_pitfalls`](cases/02_esp32_typec_pitfalls) 上执行同一排障任务（`USB 无法识别`，基准嫌疑位号 `R1, J1, U1, U2`）。以下为 **`v0.7.0`（`f3ce5fe`，2026-12-20）同版本一次性批跑**结果，完整脱敏原始 JSON 见 [docs/benchmarks/model_compat_v0.7.0.json](docs/benchmarks/model_compat_v0.7.0.json)（详表见 [ACCEPTANCE.md](ACCEPTANCE.md)）：

| 模型厂商 | 实测模型 | 接入方式 | 状态 | 耗时 (s) | 真实位号命中 |
|---|---|---|---:|---:|---|
| Google (Gemini) | `gemini-3.5-flash-lite` | 官方直连 | ✅ 通过 | `3.23` | **`4/4`** (`R1, J1, U1, U2`) |
| 智谱 AI (GLM) | `glm-4-flash` | 官方直连 | ✅ 通过 | `7.66` | **`4/4`** (`R1, J1, U1, U2`) |
| 阿里通义千问 (Qwen) | `qwen-plus` | 官方直连 | ✅ 通过 | `15.20` | **`4/4`** (`R1, J1, U1, U2`) |
| DeepSeek | `deepseek-chat` | 官方直连 | ✅ 通过 | **`1.69`** | **`4/4`** (`R1, J1, U1, U2`) |
| 讯飞星火 (Spark) | `spark-x2.6-4b` | 官方直连（讯飞星辰 MaaS） | ✅ 通过 | `3.44` | `3/4` (`R1, J1, U1`) |
| 腾讯混元 (Hunyuan) | `hy4-flash` | 官方平台（腾讯云 TokenHub） | ✅ 通过 | `3.34` | **`4/4`** (`R1, J1, U1, U2`) |
| 月之暗面 (Kimi) | `kimi-k3` | 腾讯云 TokenHub 兼容网关 | ✅ 通过 | `9.77` | **`4/4`** (`R1, J1, U1, U2`) |
| MiniMax | `minimax-m3` | 腾讯云 TokenHub 兼容网关 | ✅ 通过 | `2.97` | **`4/4`** (`R1, J1, U1, U2`) |
| 阶跃星辰 (StepFun) | `step-5` | 腾讯云 TokenHub 兼容网关 | ✅ 通过 | `11.14` | **`4/4`** (`R1, J1, U1, U2`) |
| 小米 (MiMo) | `mimo-v2.6-flash` | 腾讯云 TokenHub 兼容网关 | ✅ 通过 | `12.77` | **`4/4`** (`R1, J1, U1, U2`) |

---

## 迭代路线图与验收状态

详细量化指标与实时验收进度见 [ACCEPTANCE.md](ACCEPTANCE.md)：

- **M1（✅ 已完成）**：工程骨架、`.eprj3` / `.epcb2` / `.epro2` 零依赖解析器、电源/接口/MCU 启动脚/测试点体检引擎、分阶段 Bring-up 点测工单生成器与核心单元测试；
- **M2（✅ 已完成）**：故障现象反向追踪引擎（`fault_tracer.py`）+ 交互式 2D SVG/HTML 焊盘点测与故障高亮网页看板（`board_viewer.py`）+ `trace`/`view` CLI + `SKILL.md`；
- **M3（✅ 已完成并经真机实测）**：`lceda-pro` CLI 原生严格 DRC 门禁（`drc_runner.py`）+ DFT 物理间隙求解与 1:1 Pogo-Pin 针床 `.eprj3` 生成器（`dft_fixture.py`）+ 标准 Stdio MCP Server（`mcp_server.py`）+ 多厂商模型适配（`llm_client.py`）；
- **M4（✅ 已完成并发布演示视频）**：已内置 4 套 100% 原创公开 `.eprj3` 演示案例与一键复现脚本（含 `v0.7.0` 新增高速 SI/EMI/AI 盲区反面教材 `04_ai_highspeed_pitfalls`），完成 **9 块公开/官方工程跨板压测**（含 **1,060 器件 / 6,529 焊盘 / 32,427 走线** 的 H610 电脑主板完整版，非加载全链路提速 **11.4×**、高速审计提速 **16.5×**，`parse_errors=0`，详见 [docs/benchmarks/public_blind_test_report.md](docs/benchmarks/public_blind_test_report.md)）、**10 家大模型厂商同任务全绿实测**及 GitHub Actions CI（31/31 单测通过）；1080p 演示视频已公开发布于[抖音](https://www.douyin.com/video/7720880205228707098)。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，全部源码由作者在 **2026 年 12 月 18 日起全新立项独立编写**。
