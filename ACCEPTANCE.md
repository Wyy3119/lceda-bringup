# 目标验收表（ACCEPTANCE.md）

> 项目：**LCEDA-Bringup**（`Wyy3119/lceda-bringup`） · 赛道：**工具生态赛道** · 话题：`#嘉立创EDA AI生态热身赛`

## 一、核心工程验收指标

| 编号 | 验收维度 | 量化目标与验证方式 | 当前状态 | 实测依据 |
|---|---|---|---|---|
| **A1** | 原生 `.eprj3` / `.epro2` 零依赖解析 | 支持嘉立创 `.eprj3` 目录与 `.epro2` 归档，精确提取板框、器件、焊盘全局坐标（含底层镜像旋转）、走线、过孔与网表，`parse_errors == 0` | ✅ 已通过（M1） | `tests/test_core.py` 原生 `.eprj3` 单测 + 真实 72 器件工程 `parse_errors=0`，自动解码 `DEVICE` 角色与 EIA 阻值料号 |
| **A2** | 电路与 5 大接口防呆体检 | 覆盖电源轨短路风险、I2C 上拉、Type-C `CC1/CC2` 独立 5.1 kΩ 下拉、USB/CAN/RS485 差分等长与过孔对称、CAN/485 120 Ω 端接、MCU 启动脚（`BOOT0`/`NRST`/Strapping）及测试点覆盖率；正常板 0 误报，缺陷板 100% 召回 | ✅ 已通过（M1） | `IF-01~04 / PWR-01 / MCU-01 / MECH-01` 单测全覆盖；正常实板 0 误报，合成缺陷板 6/6 精准触发 |
| **A3** | 分阶段上电防冒烟点测工单 | 自动生成 Stage 0（断电蜂鸣档测短路）→ Stage 1（上电测电源轨电压）→ Stage 2（晶振与通信接口核对）工单，并为每条电源轨推荐最佳物理表笔焊盘坐标 | ✅ 已通过（M1） | `lceda-bringup plan` 自动识别 `VBUS → F1 → +5V → U4(AMS1117-3.3) → +3V3` 电源树并输出 3 阶段 Markdown/JSON 工单 |
| **A4** | 故障现象反向链路追踪 | 输入如 `3V3 短路`、`3.3V 没电压`、`I2C 无响应`、`USB 无法识别` 或位号/网名，沿网表与电源树追踪关联器件与焊盘坐标并按维修优先级排序 | ✅ 已通过（M2） | `fault_tracer.py` + `tests/test_m2_viewer_and_tracer.py` 全通过；实板反查 `3V3 短路` 精准按 `C1→C11→C12→...→U4` 排序，反查 `3.3V 没电压` 完整溯源 `VBUS → F1 → +5V → U4 → +3V3` 与 `R3/R4(5.1kΩ)` |
| **A5** | 交互式 2D 点测与排错网页看板 | 零依赖单文件 HTML/SVG，支持点击工单步骤或输入故障关键词在 PCB 板图上实时高亮目标焊盘、红黑表笔落点与嫌疑器件序号 | ✅ 已通过（M2） | `board_viewer.py` + `lceda-bringup view` 实测生成零外链离线看板，支持缩放平移、图层开关、红黑表笔自动避让标注与离线症状搜索 |
| **A6** | `lceda-pro` CLI 原生 DRC 门禁联动 | 封装本机 `lceda-pro` CLI（`doctor` → `open --headless` → 水合轮询 + `openDocument` + `invoke PCB_Drc.check` → `session close --destroy true`），兼容 `.eprj3`/`.eprj2`/`.epro2`，失败/缺失时 Fail-Closed 阻断 | ✅ 已通过（M3 真机实测） | 本机 `lceda-pro.exe` V4.1.78 真机实弹验证：`lceda-bringup drc` 自动封装 `.epro2` 打开完整 49 网络并通过原生严格 DRC（`passed=true, exit_code=0`），会话无残留销毁 |
| **A7** | 标准 MCP Server、DFT 针床底板与多模型对接 | 零依赖 JSON-RPC 2.0 Stdio MCP Server（7 工具）、DFT 间隙求解与 1:1 Pogo-Pin 测试底板 `.eprj3` 零偏移生成、多厂商大模型（Gemini/GLM/Qwen/DeepSeek）统一适配 | ✅ 已通过（真机 + 4 厂商在线实测） | 16 探针 1:1 针床 `.eprj3` 经真机 `lceda-pro.exe` V4.1.78 实弹打开原生渲染（`compCount=16 / padCount=24 / netCount=16 / drcPassed=true`，最大偏移 `0.00012 mm`）；4 家全球/国产模型厂商同批次同任务实测全部 **4/4** 真实位号命中；全量 **21/21** 单测通过 |
| **A8** | ≥ 3 个可公开复现的 `.eprj3` 案例与演示视频 | 仓库内置至少 3 套独立 `.eprj3` 测试案例，任一环境 `git clone` 后均可一键复现全部指标，并附操作演示视频 | 🟡 案例与 4 厂商实测已就绪（待补录演示视频） | `cases/` 已内置 3 套原创 V4.1 `.eprj3` 案例与一键复现脚本 `scripts/run_cases_demo.py`，经真机 `lceda-pro` 打开校验与 3 块官方示例板盲测加固；全量 **21/21** 单测通过 |

## 二、多模型厂商同任务兼容性实测记录（2026-12-18 22:23）

- **复现命令**：`PYTHONPATH=src python scripts/benchmark_models.py --providers gemini,zhipu,qwen,deepseek`
- **统一测试工程**：`cases/02_esp32_typec_pitfalls/esp32_typec_pitfalls.eprj3`
- **统一故障任务**：`USB 无法识别`
- **本地确定性引擎基准嫌疑位号**：`R1`, `J1`, `U1`, `U2`（均附带精确焊盘坐标、阻值与规则 ID `IF-04` / `PWR-01`）

| 模型厂商 | 实测模型 | 实测状态 | 耗时 (s) | 真实位号命中 | 实测结论摘要 |
|---|---|---|---:|---|---|
| **Google (Gemini)** | `gemini-3.5-flash-lite` | ✅ 通过 | `8.52` | **`4/4`** (`R1, J1, U1, U2`) | 精准点出 `J1` 各引脚坐标、`R1` 共用 CC 下拉缺陷（改两颗独立 5.1 kΩ 接 GND 参考 `J2.2`）、`U1` 补 100 nF 退耦与 `U2` Pin4/5 核查，零幻觉位号 |
| **智谱 AI (GLM)** | `glm-4-flash` | ✅ 通过 | `7.36` | **`4/4`** (`R1, J1, U1, U2`) | 完整给出断电防冒烟步骤并命中全部 4 个真实位号与器件型号（`0603WAF5101T5E` / `TYPE-C-6P-SMD` / `AMS1117-3.3` / `ESP32-S3-WROOM`），零幻觉位号 |
| **阿里通义千问 (Qwen)** | `qwen-plus` | ✅ 通过 | `13.78` | **`4/4`** (`R1, J1, U1, U2`) | 按 P0 优先级首步直击 `R1` 引脚 `1A/1B` 共用 CC1/CC2 致命错并给出独立飞线方案，同时核验 `J1.5/J1.6 ↔ U2.4/U2.5` 导通与 `VBUS/U1` 电压，零幻觉位号 |
| **DeepSeek** | `deepseek-chat` | ✅ 通过 | **`2.06`** | **`4/4`** (`R1, J1, U1, U2`) | 2.06 s 极速输出 4 步可落地排障单，精准引用规则 `IF-04`/`PWR-01` 与全部实测坐标（`R1`、`J2.2`、`J1.2~6`、`U2.4/5`、`U1.3`），零幻觉位号 |

> 结论：本地确定性引擎已完成全部 `.eprj3` 网表解析、阻值解码、规则审计与焊盘坐标计算，大模型仅作为可选自然语言解读层；4 家厂商在同工程同任务下均实现 **100%（4/4）真实位号命中、零幻觉位号编造**。

## 三、验收记录日志

- **2026-12-18（M1 达成）**：完成全新项目立项、MIT 协议、原生 `.eprj3/.epro2` 零依赖加载器（含 `DEVICE` 角色与 EIA 阻值料号解码）、电路防呆体检引擎、3 阶段防冒烟点测工单 CLI 与首轮单元测试（4/4 通过，A1~A3 达标）。
- **2026-12-18（M2 达成）**：上线故障现象反向追踪引擎（`fault_tracer.py`）、零依赖单文件 2D 交互式点测与排错网页看板（`board_viewer.py`）、`trace`/`view` CLI 命令与即装即用的 `SKILL.md`，全量单元测试达 **10/10 通过**，实板验证与浏览器渲染验收通过（A4~A5 达标）。
- **2026-12-18（M3 达成与真机实弹加固）**：上线官方 `lceda-pro` CLI 原生无头严格 DRC 门禁与联合门禁（`drc_runner.py`）、高密度板 DFT 物理间隙求解器与 1:1 Pogo-Pin 针床测试底板 `.eprj3` 自动生成器（`dft_fixture.py`）、标准 JSON-RPC 2.0 Stdio MCP Server（`mcp_server.py`，暴露 7 工具）及多厂商大模型适配器（`llm_client.py`）；经本机 `lceda-pro.exe` V4.1.78 真机实弹验收：`.epro2` 直接无头 DRC（49 网络、`passed=true`）与 1:1 针床 `.eprj3` 真机原生渲染（16 探针器件 / 24 焊盘 / 16 网络、`drcPassed=true`、最大坐标偏移 `0.00012 mm`）全部闭环通过，全量单元测试 **15/15 通过**（A6~A7 达标）。
- **2026-12-18（跨板盲测加固 + M4 公开案例落盘）**：使用 3 块全新陌生官方示例板（模拟运放板 / 3D 外壳控制板 / 16 路无源 FPC 排线板）完成跨工程盲测，补齐 `Component → ATTR.Device → DEVICE.META.attributes.Footprint` 二级封装解析、无源排线板 DFT 回退与原生 DRC 分组计数汇总；同时在 `cases/` 落盘 3 套 100% 原创公开可复现 `.eprj3` 案例（案例 01 经真机 `lceda-pro` 验证 `19 器件 / 56 焊盘 / 13 网络` 100% 吻合）与一键复现脚本 `scripts/run_cases_demo.py`。
- **2026-12-18（4 厂商多模型同任务在线实测全绿）**：升级 Gemini 默认模型至 `gemini-3.5-flash-lite` 并增加 `429/502/503/504` 自动退避重试与错误详情回显；使用 `scripts/benchmark_models.py` 在 `cases/02_esp32_typec_pitfalls`（`USB 无法识别`）上完成 **Google (Gemini) / 智谱 AI (GLM) / 阿里通义千问 (Qwen) / DeepSeek** 四家厂商同批次在线实测，全部 **✅ 通过** 且实现 **`4/4` 真实位号零幻觉命中**，全量单元测试 **21/21 通过**（仅待补录操作演示视频即可完成 A8 终验）。
