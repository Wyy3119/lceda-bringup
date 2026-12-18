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
| **A6** | `lceda-pro` CLI 原生 DRC 门禁联动 | 封装本机 `lceda-pro` CLI（`doctor` → `open --headless` → `invoke PCB_Drc.check` → `session close --destroy`），执行原生严格 DRC 并在失败/缺失时 Fail-Closed 非零阻断 | ✅ 已通过（M3） | `drc_runner.py` 本机实测 `lceda-bringup doctor` 命中 `lceda-pro.exe`（`ready`），联合门禁与会话回收单测全通过 |
| **A7** | 标准 MCP Server、DFT 针床底板与多模型对接 | 零依赖 JSON-RPC 2.0 Stdio MCP Server（7 工具）、DFT 间隙求解与 1:1 Pogo-Pin 测试底板 `.eprj3` 零偏移生成、多厂商大模型（Gemini/GLM/Qwen/DeepSeek）统一适配 | ✅ 已通过（M3） | `mcp_server.py` 真实管道实测 + `dft_fixture.py` 实板生成 16 探针 1:1 针床 `.eprj3` 且回读坐标偏移 `0.000 mm`（`zero_offset_verified=true`）；全量 15/15 单测通过 |
| **A8** | ≥ 3 个可公开复现的 `.eprj3` 案例与演示视频 | 仓库内置至少 3 套独立 `.eprj3` 测试案例，任一环境 `git clone` 后均可一键复现全部指标，并附操作演示视频 | ⚪ 计划中（M4） | — |

## 二、验收记录日志

- **2026-12-18（M1 达成）**：完成全新项目立项、MIT 协议、原生 `.eprj3/.epro2` 零依赖加载器（含 `DEVICE` 角色与 EIA 阻值料号解码）、电路防呆体检引擎、3 阶段防冒烟点测工单 CLI 与首轮单元测试（4/4 通过，A1~A3 达标）。
- **2026-12-18（M2 达成）**：上线故障现象反向追踪引擎（`fault_tracer.py`）、零依赖单文件 2D 交互式点测与排错网页看板（`board_viewer.py`）、`trace`/`view` CLI 命令与即装即用的 `SKILL.md`，全量单元测试达 **10/10 通过**，实板验证与浏览器渲染验收通过（A4~A5 达标）。
- **2026-12-18（M3 达成）**：上线官方 `lceda-pro` CLI 原生无头严格 DRC 门禁与联合门禁（`drc_runner.py`）、高密度板 DFT 物理间隙求解器与 1:1 Pogo-Pin 针床测试底板 `.eprj3` 自动生成器（`dft_fixture.py`，含防碰撞换点与 0.000 mm 闭环回读校验）、标准 JSON-RPC 2.0 Stdio MCP Server（`mcp_server.py`，暴露 7 工具）及多厂商大模型适配器（`llm_client.py`）；全量单元测试达 **15/15 通过**（A6~A7 达标）。
