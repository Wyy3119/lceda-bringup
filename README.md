# LCEDA-Bringup — 嘉立创 `.eprj3` 硬件上电调试与电路防呆套件

> **#嘉立创EDA AI生态热身赛** · 工具生态赛道（100% 原创开源项目 · MIT 协议）

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-Zero-2EA44F?style=flat-square)](#快速开始)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)

## 为什么做这个工具？

画完 PCB 通过嘉立创自带 DRC，**并不等于板子焊完一通电就能正常跑起来**。日常做板子和硬件测试时，最折磨人、也最容易烧芯片的恰恰是 **「画完板 → 打样前电路核验 → 焊完上电点测（Bring-up）→ 故障定位」** 这一段：

1. **DRC 查不出的电路级翻车坑**：I2C 忘加 4.7 kΩ 上拉、USB Type-C `CC1/CC2` 漏接或误共用单颗 5.1 kΩ 电阻（插双头 C 线输出 0 V）、CAN/RS485 忘留 120 Ω 终端电阻、电源轨与通信线没留测试焊盘/测试点、STM32 `BOOT0`/`NRST` 或 ESP32 Strapping 引脚配置疏忽；
2. **新板首电怕冒烟**：刚焊好的板子直接插电容易烧主控，但人工翻图纸找“哪两个焊盘量 3.3 V 对地阻值最顺手”又慢又容易点错；
3. **出故障对着图纸干瞪眼**：上电发现“3.3 V 短路”或“I2C 读不到数据”，需要顺着网表找出整条链路上所有相关的电阻、电容和 IC 引脚逐个用万用表排查。

**`lceda-bringup`** 直接以嘉立创 EDA 专业版 **`.eprj3` 工程目录**（同时兼容 `.epro2` 归档）与原生 **`lceda-pro` CLI** 为起点，零第三方 Python 依赖，提供从打样前体检到上电排错的完整工具链：

- 🔍 **打样前电路与接口防呆体检（`audit`）**：自动识别电源树、5 大常用通信接口（UART / I2C / SPI / USB-C / CAN & RS485）、MCU 关键启动脚及测试点覆盖率；
- ⚡ **一键生成上电防冒烟 Bring-up 点测工单（`plan`）**：自动生成分阶段实测清单（Stage 0 外观与断电蜂鸣档测短路 → Stage 1 上电测电源轨电压 → Stage 2 时钟与外设接口核对），并自动推荐每条电源轨最易下表笔的物理焊盘与坐标；
- 🧭 **交互式 2D 点测与故障反查网页看板（规划中 / M2）**：鼠标点击工单步骤或输入“3V3 短路 / I2C 无响应”，板图实时高亮关联焊盘与按排查优先级排序的嫌疑器件；
- 🤖 **原生 CLI 联动 + 标准 MCP Server（规划中 / M3）**：支持调用 `lceda-pro` CLI 执行原生 DRC 门禁，同时暴露标准 MCP 工具供 AI 编程助手（及可选 Gemini API）做自然语言故障解读。

---

## 项目架构

```text
lceda-bringup/
├── src/lceda_bringup/
│   ├── project_loader.py   # 零依赖 .eprj3 / .epcb2 / .epro2 工程解析与网表模型
│   ├── circuit_audit.py    # 电源轨、5 大通信接口、MCU 启动脚与测试点体检引擎
│   ├── bringup_plan.py     # 分阶段上电防冒烟点测工单与最佳表笔焊盘推荐
│   ├── fault_tracer.py     # [M2] 故障现象 → 网表嫌疑器件链路反查引擎
│   ├── board_viewer.py     # [M2] 零依赖交互式 2D PCB 点测与高亮排错网页生成器
│   ├── drc_runner.py       # [M3] 嘉立创 lceda-pro CLI 原生无头 DRC 门禁封装
│   ├── mcp_server.py       # [M3] 标准 MCP Server（无缝接入 AI Agent / 大模型）
│   └── cli.py              # 统一命令行入口 `lceda-bringup`
├── cases/                  # 可公开复现的 .eprj3 演示工程与验收基线（>= 3 例）
├── tests/                  # 自动化单元测试（unittest）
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

# 2. 运行全部单元测试
python -m unittest discover -s tests -v

# 3. 对 .eprj3 工程目录或 .epro2 工程包运行电路体检
PYTHONPATH=src python -m lceda_bringup audit <path/to/project.eprj3>

# 4. 生成分阶段上电防冒烟点测工单（Markdown / JSON）
PYTHONPATH=src python -m lceda_bringup plan <path/to/project.eprj3> --format md
```

---

## 迭代路线图与验收状态

详细量化指标与实时验收进度见 [ACCEPTANCE.md](ACCEPTANCE.md)：

- **M1（当前）**：工程骨架、`.eprj3` / `.epcb2` / `.epro2` 零依赖解析器、电源/接口/MCU 启动脚/测试点体检引擎、分阶段 Bring-up 点测工单生成器与核心单元测试；
- **M2**：故障现象反向追踪引擎（`fault_tracer.py`）+ 交互式 2D SVG/HTML 焊盘点测与故障高亮网页看板（`board_viewer.py`）；
- **M3**：`lceda-pro` CLI 原生严格 DRC 门禁联动 + 标准 MCP Server + 可选 Gemini 自然语言故障解读；
- **M4**：3 套完全公开、可一键复现的典型 `.eprj3` 演示案例（STM32 传感器板 / ESP32 Type-C 底板 / 工业 CAN-RS485 控制板）+ 实机演示视频。

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，全部源码由作者在 **2026 年 12 月 18 日起全新立项独立编写**。
