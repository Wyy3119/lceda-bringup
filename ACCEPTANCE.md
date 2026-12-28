# 目标验收表（ACCEPTANCE.md）

> 项目：**LCEDA-Bringup**（`Wyy3119/lceda-bringup`） · 赛道：**工具生态赛道** · 话题：`#嘉立创EDA AI生态热身赛`

## 一、核心工程验收指标

| 编号 | 验收维度 | 量化目标与验证方式 | 当前状态 | 实测依据 |
|---|---|---|---|---|
| **A1** | 原生 `.eprj3` / `.epro2` 零依赖解析 | 支持嘉立创 `.eprj3` 目录与 `.epro2` 归档，精确提取板框、器件、焊盘全局坐标（含底层镜像旋转）、走线、过孔与网表，`parse_errors == 0` | ✅ 已通过（M1） | `tests/test_core.py` 原生 `.eprj3` 单测 + 真实 72 器件工程 `parse_errors=0`，自动解码 `DEVICE` 角色与 EIA 阻值料号 |
| **A2** | 电路与 5 大接口防呆体检 | 覆盖电源轨短路风险、I2C 上拉、Type-C `CC1/CC2` 独立 5.1 kΩ 下拉、USB/CAN/RS485 差分等长与过孔对称、CAN/485 120 Ω 端接、MCU 启动脚（`BOOT0`/`NRST`/Strapping）及测试点覆盖率；正常板 0 误报，缺陷板 100% 召回 | ✅ 已通过（M1） | `IF-01~04 / PWR-01 / MCU-01 / MECH-01` 单测全覆盖；正常实板 0 误报，合成缺陷板 6/6 精准触发 |
| **A3** | 分阶段上电防冒烟点测工单 | 自动生成 Stage 0（断电蜂鸣档测短路）→ Stage 1（上电测电源轨电压）→ Stage 2（晶振与通信接口核对）工单，并为每条电源轨推荐最佳物理表笔焊盘坐标 | ✅ 已通过（M1） | `lceda-bringup plan` 自动识别 `VBUS → F1 → +5V → U4(AMS1117-3.3) → +3V3` 电源树并输出 3 阶段 Markdown/JSON 工单 |
| **A4** | 故障现象反向链路追踪 | 输入如 `3V3 短路`、`3.3V 没电压`、`I2C 无响应`、`USB 无法识别` 或位号/网名，沿网表与电源树追踪关联器件与焊盘坐标并按维修优先级排序 | ✅ 已通过（M2） | `fault_tracer.py` + `tests/test_m2_viewer_and_tracer.py` 全通过；实板反查 `3V3 短路` 精准按 `C1→C11→C12→...→U4` 排序，反查 `3.3V 没电压` 完整溯源 `VBUS → F1 → +5V → U4 → +3V3` 与 `R3/R4(5.1kΩ)` |
| **A5** | 交互式 2D 点测与排错网页看板 | 零依赖单文件 HTML/SVG，支持点击工单步骤或输入故障关键词在 PCB 板图上实时高亮目标焊盘、红黑表笔落点与嫌疑器件序号 | ✅ 已通过（M2 + V4 配色升级） | `board_viewer.py` + `lceda-bringup view` 升级为嘉立创专业版 V4 高对比配色与浅色工业工具栏（支持一键深色模式），离线支持缩放平移、图层开关、表笔避让标注与症状搜索 |
| **A6** | `lceda-pro` CLI 原生 DRC 门禁与画布联动 | 封装本机 `lceda-pro` CLI（原生无头严格 DRC + 原生画布图层净化/网络高亮/器件缩放聚焦/PNG 与 3D `.obj` 导出），失败/缺失时 Fail-Closed 阻断 | ✅ 已通过（真机 V4.1.78 实测） | 本机 `lceda-pro.exe` V4.1.78 实弹通过：49 网络 `.epro2` 无头严格 DRC（`passed=true`）；`lceda-bringup live` 在 140 器件官方示例板实测净化辅助层、高亮 `3V3`/`IIC-SDA`、选中 `U1` 导出 `317 KB` 原生快照，并导出真实 `board_A_3d.obj`（17,200 顶点）/`board_B_3d.obj`（63,822 顶点） |
| **A7** | 标准 MCP Server、DFT 针床底板与多模型对接 | 零依赖 JSON-RPC 2.0 Stdio MCP Server（8 工具）、DFT 间隙求解与 1:1 Pogo-Pin 测试底板 `.eprj3` 零偏移生成、多厂商大模型统一适配 | ✅ 已通过（真机 + 10 厂商在线实测） | 16 探针 1:1 针床 `.eprj3` 经真机 `lceda-pro.exe` V4.1.78 实弹打开原生渲染（`compCount=16 / padCount=24 / netCount=16 / drcPassed=true`，最大偏移 `0.00012 mm`）；10 家全球/国产模型厂商同版本（`v0.7.0` / `f3ce5fe`）单次批跑 **10/10** 全通过（9 家命中 **4/4**，Spark 命中 **3/4**，脱敏 JSON 见 [docs/benchmarks/model_compat_v0.7.0.json](docs/benchmarks/model_compat_v0.7.0.json)）；全量 **31/31** 单测通过 |
| **A8** | ≥ 3 个可公开复现的 `.eprj3` 案例与演示视频 | 仓库内置至少 3 套独立 `.eprj3` 测试案例，任一环境 `git clone` 后均可一键复现全部指标，并附操作演示视频 | ✅ 已通过（案例/10 厂商/视频全就绪） | `cases/` 已内置 4 套原创 V4.1 `.eprj3` 案例与一键复现脚本 `scripts/run_cases_demo.py`，经真机 `lceda-pro` 打开校验与 9 块公开/官方工程盲测加固；全量 **35/35** 单测通过；1080p 演示视频已公开发布：[抖音](https://www.douyin.com/video/7720880205228707098) |
| **A9** | 原生 `.eext` 插件三大闭环（`v0.26.0`） | 零依赖直装嘉立创专业版，覆盖 **体检/确定性自动试修/工程师豁免/AI 修复脚本 + BOM 实时降本与参数对比 + 防冒烟点测与故障反查**（与 `eext-interactive-html-bom` 互补），零假价格/零 `C99*` 伪编号 | ✅ 已通过（真机 `V4.1.128` 实测） | `extension/dist/lceda-bringup-mirror_v0.26.0.eext`（含 `CHANGELOG.md`）；`volti` 真机一键试修 **`52 → 70/100`**；`case04` 真机 135° 蛇形等长 + 双 45° 倒角 **`HS-05: 2 → 0`**、5mm 残桩清理、完整回滚；Python/JS 全规则对齐 + `V4.1.140` 大小写网名兼容；`35/35` 单测 |

## 二、多模型厂商同任务兼容性实测记录（`v0.7.0` / `f3ce5fe`，2026-12-20 单次批跑，10/10 全通过）

- **脱敏原始日志**：[docs/benchmarks/model_compat_v0.7.0.json](docs/benchmarks/model_compat_v0.7.0.json)（经 `.env` 全值与密钥正则扫描 0 泄露）
- **复现命令**：`PYTHONPATH=src python scripts/benchmark_models.py --providers gemini,zhipu,qwen,deepseek,spark,hunyuan,kimi,minimax,stepfun,mimo --out-dir demo_out/final_10`
- **统一测试工程**：`cases/02_esp32_typec_pitfalls/esp32_typec_pitfalls.eprj3`
- **统一故障任务**：`USB 无法识别`
- **本地确定性引擎基准嫌疑位号**：`R1`, `J1`, `U1`, `U2`（均附带精确焊盘坐标、阻值与规则 ID `IF-04` / `PWR-01`）

| 模型厂商 | 实测模型 | 实测状态 | 耗时 (s) | 真实位号命中 | 实测结论摘要（2026-12-20 统一批跑） |
|---|---|---|---:|---|---|
| **Google (Gemini)** | `gemini-3.5-flash-lite` | ✅ 通过 | `3.23` | **`4/4`** (`R1, J1, U1, U2`) | 完整报出 `J1.2~6`、`R1 (14.0,14.0)` `1A/1B` 共接缺陷、`U2.4/5` 与 `U1.3` 坐标（末尾因输出上限略有截断，不影响 4/4 位号与核心步骤） |
| **智谱 AI (GLM)** | `glm-4-flash` | ✅ 通过 | `7.66` | **`4/4`** (`R1, J1, U1, U2`) | 完整 5 步断电防冒烟排障，准确覆盖 `R1`/`J1`/`U1`/`U2` 位号与型号 |
| **阿里通义千问 (Qwen)** | `qwen-plus` | ✅ 通过 | `15.20` | **`4/4`** (`R1, J1, U1, U2`) | 按 P0 首步直击 `R1` 共接并给出独立 5.1 kΩ 拆分方案，覆查 `J1.3~6` 与 `U2.4/5`（末尾略有截断） |
| **DeepSeek** | `deepseek-chat` | ✅ 通过 | **`1.69`** | **`4/4`** (`R1, J1, U1, U2`) | `1.69 s` 极速输出 4 步可落地排障单，精准引用 `PWR-01`、`J2.2` 参考地及全部实测坐标 |
| **讯飞星火 (Spark)** | `spark-x2.6-4b` | ✅ 通过 | `3.44` | `3/4` (`R1, J1, U1`) | 官方直连（`enable_thinking: false`）：准确覆盖 `R1` 独立下拉、`J1` 焊盘/`J1.5~6` 与 `U1` 供电，本次未显式提及 `U2` |
| **腾讯混元 (Hunyuan)** | `hy4-flash` | ✅ 通过 | `3.34` | **`4/4`** (`R1, J1, U1, U2`) | 腾讯云 TokenHub（`thinking: disabled`）：完整覆盖 `R1`/`J2.2`/`J1.3~6`/`U2.4~5`/`U1.3` 及 100 nF 退耦建议 |
| **月之暗面 (Kimi)** | `kimi-k3` | ✅ 通过 | `9.77` | **`4/4`** (`R1, J1, U1, U2`) | 腾讯云 TokenHub（`thinking: disabled`, `temperature: 0.6`）：分层输出 `R1`、`J1` 通断判定、`U2.4~5` 与 `U1.3` 测前防短路 |
| **MiniMax** | `minimax-m3` | ✅ 通过 | `2.97` | **`4/4`** (`R1, J1, U1, U2`) | 腾讯云 TokenHub（`thinking: disabled`）：`2.97 s` 极速输出限流防冒烟、`R1` 拆改独立 5.1 kΩ、`J1`/`U1`/`U2` 排查与 100 nF 退耦 |
| **阶跃星辰 (StepFun)** | `step-5` | ✅ 通过 | `11.14` | **`4/4`** (`R1, J1, U1, U2`) | 腾讯云 TokenHub（`thinking: disabled`, `max_tokens: 4096`）：完整 5 步覆盖 `J2.2`、`J1.2~6`、`R1`、`U1.3`、`U2.4~5` |
| **小米 (MiMo)** | `mimo-v2.6-flash` | ✅ 通过 | `12.77` | **`4/4`** (`R1, J1, U1, U2`) | 腾讯云 TokenHub：完整 4 步覆盖 `R1` 改接、`J1.2~6`、`U2.4~5`、`U1.3` 及 `PWR-01` 退耦补电容 |

> 结论：本地确定性引擎已完成全部 `.eprj3` 网表解析、阻值解码、规则审计与焊盘坐标计算，大模型仅作为可选自然语言解读层；在 **同一版本 `v0.7.0`（`f3ce5fe`）**、同一测试工程与同一故障词下，**10 家独立模型厂商全部一次跑通（`ok: true`）**，其中 9 家命中 `4/4` 真实位号、讯飞星火命中 `3/4`（`R1, J1, U1`），脱敏原始输出详见 [docs/benchmarks/model_compat_v0.7.0.json](docs/benchmarks/model_compat_v0.7.0.json)。

## 三、验收记录日志

- **2026-12-18（M1 达成）**：完成全新项目立项、MIT 协议、原生 `.eprj3/.epro2` 零依赖加载器（含 `DEVICE` 角色与 EIA 阻值料号解码）、电路防呆体检引擎、3 阶段防冒烟点测工单 CLI 与首轮单元测试（4/4 通过，A1~A3 达标）。
- **2026-12-18（M2 达成）**：上线故障现象反向追踪引擎（`fault_tracer.py`）、零依赖单文件 2D 交互式点测与排错网页看板（`board_viewer.py`）、`trace`/`view` CLI 命令与即装即用的 `SKILL.md`，全量单元测试达 **10/10 通过**，实板验证与浏览器渲染验收通过（A4~A5 达标）。
- **2026-12-18（M3 达成与真机实弹加固）**：上线官方 `lceda-pro` CLI 原生无头严格 DRC 门禁与联合门禁（`drc_runner.py`）、高密度板 DFT 物理间隙求解器与 1:1 Pogo-Pin 针床测试底板 `.eprj3` 自动生成器（`dft_fixture.py`）、标准 JSON-RPC 2.0 Stdio MCP Server（`mcp_server.py`，暴露 7 工具）及多厂商大模型适配器（`llm_client.py`）；经本机 `lceda-pro.exe` V4.1.78 真机实弹验收：`.epro2` 直接无头 DRC（49 网络、`passed=true`）与 1:1 针床 `.eprj3` 真机原生渲染（16 探针器件 / 24 焊盘 / 16 网络、`drcPassed=true`、最大坐标偏移 `0.00012 mm`）全部闭环通过，全量单元测试 **15/15 通过**（A6~A7 达标）。
- **2026-12-18（跨板盲测加固 + M4 公开案例落盘）**：使用 3 块全新陌生官方示例板（模拟运放板 / 3D 外壳控制板 / 16 路无源 FPC 排线板）完成跨工程盲测，补齐 `Component → ATTR.Device → DEVICE.META.attributes.Footprint` 二级封装解析、无源排线板 DFT 回退与原生 DRC 分组计数汇总；同时在 `cases/` 落盘 3 套 100% 原创公开可复现 `.eprj3` 案例（案例 01 经真机 `lceda-pro` 验证 `19 器件 / 56 焊盘 / 13 网络` 100% 吻合）与一键复现脚本 `scripts/run_cases_demo.py`。
- **2026-12-19（v0.5.0 原生嘉立创画布联动与 3D 模型导出实测达成）**：新增 `live_eda.py`（`lceda-bringup live` 子命令 + MCP 第 8 工具 `lceda_eda_focus`），支持自动净化辅助层（保留核心信号/内层铜皮/丝印/板框/多层过孔）、高亮故障网络、选中并缩放定位嫌疑器件、导出高清 PNG 快照及自动解包 3D `.obj`/`.mtl` 模型；升级 `board_viewer.py` 为嘉立创专业版 V4 高对比配色与浅色工业工具栏；修复 `find_lceda_binary` 显式路径不存在时静默回退的问题。真机 `lceda-pro.exe` V4.1.78 实测导出 140 器件官方示例板原生高亮图（`317 KB`）与真实 3D 模型（`board_A_3d.obj` 17,200 顶点 / `board_B_3d.obj` 63,822 顶点），全量单元测试 **25/25 通过**（0.34 s）。
- **2026-12-19（A8 验收闭环）**：1080p 演示视频已通过审核并在抖音公开发布（`https://www.douyin.com/video/7720880205228707098`，保留 `#嘉立创EDA AI生态热身赛` 话题），A1–A8 全部达标。
- **2026-12-19（第 5 家厂商讯飞星火 Spark 接入实测通过）**：新增 `spark` 预设（`spark-x2.6-4b`），修复推理模型默认耗尽输出预算导致空正文的问题（支持 `extra_payload` + `enable_thinking: false` 与 `finish_reason` 诊断），同工程同任务实测 `4.89 s`、`4/4` 真实位号命中、零幻觉。
- **2026-12-19（第 6–10 家厂商全绿达成 10/10）**：接入腾讯云 TokenHub（`hunyuan` / `kimi` / `minimax` / `stepfun` / `mimo`），新增每预设 `temperature` 与 `thinking: disabled` 适配（修复 `kimi-k3` 仅允许 `temperature=0.6` 与多款推理模型 `finish_reason=length` 截断问题）；5 家新厂商同任务实测全部 **`4/4`** 命中、零幻觉，累计 **10/10** 独立模型厂商全通过。
- **2026-12-19（v0.6.0 闭环调试台、README 图文与 CI 上线）**：2D 看板新增原地实测录数（阻值/电压解析自动判 `PASS/FAIL`、`FAIL` 一键跳转故障反查、`localStorage` 持久化、导出 Markdown/JSON 验收单）；新增 GitHub Actions CI（Python 3.10/3.12 自动跑单测与 3 套公开案例，Run `#50454432683` 21 s 全绿）；`README.md` 补充 5 张纯公开工程实机截图与 10 厂商对比图（`docs/images/`）。
- **2026-12-19（复杂板盲测报告落盘 & ZIP `.epcb2` 兼容性加固）**：新增 [docs/benchmarks/public_blind_test_report.md](docs/benchmarks/public_blind_test_report.md)，记录 4 块陌生公开/官方板全链路实测（最高 **133 器件 / 491 焊盘 / 1,352 走线 / 432 过孔 / 94 网络**，`parse_errors=0`，全链路 `468 ms`，20 探针 1:1 针床最大偏移 `0.00015 mm`）；同时加固 `project_loader.py` 兼容 ZIP 容器化 `.epcb2`，单测扩充至 **26/26 通过**。
- **2026-12-19（v0.6.1 · 9 块真实工程极限压测、7 项缺陷根治与 11.4× 性能提速）**：新增 H610 电脑主板（1,060 器件 / 6,529 焊盘 / 32,427 走线 / 6,646 过孔）、ESP32S31、星轨钟（146 mm 圆形板框）、CH32H417 逻辑分析仪、RA6E2 共 5 套公开 `.epro2` 压测（累计 **9 块陌生真实板全 `parse_errors=0`**，详情见 [docs/benchmarks/public_blind_test_report.md](docs/benchmarks/public_blind_test_report.md)）。顺带捕抓并根治高速差分混入 UART、控制/反馈信号误判电源轨、`USB` 子串误判 `U17` 引发假 `P0`、规格描述词劫持角色、英文 LCSC 分类标签未识别、`CIRCLE` 板框与国巨 `RC*` 料号解析缺失共 6 项准确度缺陷，并引入 2D 网格空间索引 `_PadSpatialIndex` 将 H610 非加载全链路耗时从 `41.80 s` 压至 `3.67 s`（**`11.4×` 提速**，总耗时 `8.72 s`）；回归单测扩充至 **28/28 通过**。
- **2026-12-19（v0.7.0 · 高速 SI/EMI/PI 与 AI 画板盲区审计包 `HS-01 ~ HS-08` + 第 4 套公开反面教材）**：解析器补齐 `ARC` 圆弧、`POUR`/`POURED`（`10 mil` 单位与孔洞环）/`FILL`/`REGION(PROHIBIT)` 与 `LAYER_PHYS` 物理叠层顺序；新增零依赖 [highspeed_audit.py](src/lceda_bringup/highspeed_audit.py) 覆盖 8 大高速/AI 盲区（差分扩域、回流地孔、去耦物理距离、3W 串扰、直角/线宽突变、悬挂 Stub、参考地平面跨分割、板边边距/细电源线），在 2D HTML 看板新增黄色虚线/标靶高速风险叠加与一键全标；新增第 4 套公开案例 `cases/04_ai_highspeed_pitfalls`（`8/8` 规则全命中）。实测 `H610` 自动识别 **`59` 对**高速差分、`1,484` 铜皮区，`audit` 仅 **`3.27 s`**（较初版提速 **`16.5×`**）；诚实区分 `dielectric_configured`（不编造假阻抗值），回归单测扩充至 **31/31 通过**。
- **2026-12-23（v0.17.0 ~ v0.21.0 · 原生 `.eext` 插件三大闭环落地与 11 块公开板实测）**：修复 `pcb_PrimitivePoured` `10 mil` 单位与 `'R'` 板框 Y 方向，严格隔离运放与比较器（`TL072 ≠ LM393`），新增 49 颗经系统库实时复核的基础库阻容/LED 索引、`SCH-01` 游离原理图提醒、`POUR-02` 鞋带公式真实面积与热焊盘抠洞识别、`DFM-02` 同网过孔压盘/重叠检测与电容耐压防降额护卫；按用户反馈移除实验性强制补电容按钮；落地画布原生「点测 & 故障反查」（与开源 `eext-interactive-html-bom` 互补）；详见 [real_bom_costdown_v0.17.0.md](docs/benchmarks/real_bom_costdown_v0.17.0.md)。
- **2026-12-25 ~ 2026-12-26（v0.22.0 ~ v0.24.0 · 调试台完备化、电气参数对比、并发预取与 5 条 DRC 盲区新规）**：`v0.22.0` 修复 BOM 保存后 `lastBoard` 陈旧 Bug、上线分类筛选/实时进度/批量试换、`0.1uF/100nF` 合单、Stage 0/1 实测判读、黑笔 GND 防泛白与 Markdown 实测导出；`v0.23.0` 上线 `otherProperty` 电气参数差异/电压收窄预警与 `concurrency=6` 并发预取（实测 `open-emg` `71.5→18.5s` **`3.9×`**、`volti` `65.0→17.9s` **`3.6×`**、`aht20-node` `4.9→1.5s` **`3.3×`**，`c99Leaks=0`）；`v0.24.0` 新增 **`LED-01`（P0 烧灯）、`NET-01`（双生拼错 `P1` / 单端预留 `INFO`，排除 `I2C1` vs `I2C3`）、`MCU-02`（复位脚悬空）、`THM-01`（散热焊盘无地孔，`volti` 实机检出 `U35.29` 与 `U45.29 CP2102`）、`HS-09`（晶振下穿线）**、`HS-04` 按层分桶扩至 `1500/层`（`eth-bridge` 命中 3 处）与 `体检`/`降本` 搜索框，单测 **`33/33`**（Node 引擎 #1–#22）全绿。
- **2026-12-26（v0.25.0 · 确定性自动「试修」闭环扩容，真机 `volti` **`52 → 70/100`**）**：新增 `THM-01`（散热焊盘 `2–5` 颗 GND 过孔阵列）、`HS-05`（无焊盘拐角自动切 45° 倒角）、`HS-06`（锚定 `≤ 5 mm` 真残桩清理，拦截长主干防误删）并同步至「AI 修复」脚本。真机 `V4.1.128` 实测：`volti` 一键试修 **`52 → 70`**（`U45.29 CP2102` 打 5 孔、`THM-01 2→1`、`U35.29` 避让异网未硬塞、`drcTx:[1,1]` 零新增冲突、回滚清 9 孔）；`04_ai_highspeed_pitfalls` 实测 **`56 → 62`**（`SPI1_SCLK`/`DDR_DQS0_P` 双倒角 + 5mm 残桩删除 + `VBUS` 加粗 `0.50 mm` + `PCIE_TX0_P` 蛇形等长，安全拒删 3 条 `13–23 mm` 主干线）。
- **2026-12-27（v0.26.0 · 工程师豁免白名单、135° 蛇形等长消除 `HS-05` 回归、`V4.1.140` 大小写网名修复与 Python 全规则对齐）**：① `.eext` 上线每卡片「忽略」工程师豁免（本地持久化 + 折叠恢复 + 实时重算评分 + 自动排除于试修/AI 修复 + 报告/体检卡透明披露）；② `buildSerpentineBump()` 重构为 45° 梯形/135° 倒角长号包，真机 `V4.1.128` 复测 `04_ai_highspeed_pitfalls` 实现 **`HS-05: 2 → 0`**（`score: 56 → 62`、`lines: 11 → 19 → 11` 完整回滚）；③ 修复 EasyEDA Pro `V4.1.140` `.epru` 中 `PAD_NET` 混合大小写与 `LINE`/`VIA` 全大写分裂问题（实测 22 网真实板 0 失配）；④ 将 `LED-01`、`NET-01`、`MCU-02`、`THM-01`、`HS-09` 完整同步至 Python CLI/MCP/2D 看板，全量单测 **`35/35`**（Node 引擎 #1–#24）全绿。
