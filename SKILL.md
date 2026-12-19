---
name: lceda-bringup
description: 嘉立创 EDA 专业版（.eprj3 / .epcb2 / .epru / .epro2）硬件打样前电路防呆体检、3 阶段防冒烟上电点测工单、故障现象网表反查与 2D 交互式点位高亮看板技能。当用户需要检查板卡电路防呆隐患、规划新板首电万用表点测步骤、或根据“3V3 短路 / 没电压 / USB 无法识别 / I2C 无响应 / 不启动”等故障现象定位嫌疑器件和焊盘坐标时激活。
---

# LCEDA-Bringup 硬件上电调试与电路防呆 Skill

本 Skill 封装纯 Python 零第三方依赖工具 `lceda-bringup`，所有焊盘坐标、器件阻值、电源树与嫌疑器件排序均由确定性网表解析得出，严禁 AI 凭空猜测位号或坐标。

## 适用场景

1. **打样前电路语义防呆体检**：检查电源去耦、USB Type-C `CC1/CC2` 独立 5.1 kΩ 下拉、I2C 上拉阻值、CAN/RS485 120 Ω 终端电阻、差分对等长/过孔对称、MCU `BOOT0`/启动脚偏置、非金属化安装孔误绑网络及测试点覆盖率。
2. **回板首次上电防冒烟点测（Bring-up）**：自动输出「Stage 0 断电蜂鸣档测短路 → Stage 1 限流上电逐级测电压 → Stage 2 时钟与通信接口核验」工单，并给出每条电源轨最顺手的表笔焊盘与全局 `(x, y) mm` 坐标。
3. **硬件故障现象反向追踪**：当用户反馈如 `3V3 短路`、`+5V 没电压`、`USB 无法识别`、`I2C 无响应`、`串口乱码/不启动` 或询问某个网络/器件（如 `U4`）时，沿网表自动反推上游供电链与按概率排序的嫌疑器件。
4. **2D 交互式点位高亮网页看板**：一键生成单文件零依赖 HTML/SVG 板图，点击工单或故障步骤即可实时高亮红黑表笔测点与嫌疑器件位置。

## 标准执行命令

> 运行时以本仓库根目录为工作目录，设置 `PYTHONPATH=src`（无需 `pip install` 任何第三方库；Windows PowerShell 用 `$env:PYTHONPATH='src'`）。

```bash
# 1. 工程概况与电源树自动识别
PYTHONPATH=src python -m lceda_bringup inspect <project_path>

# 2. 打样/上电前电路防呆体检（返回码 2 表示存在 P0 致命隐患）
PYTHONPATH=src python -m lceda_bringup audit <project_path>

# 3. 生成 3 阶段防冒烟上电点测工单（md / json）
PYTHONPATH=src python -m lceda_bringup plan <project_path> --format md

# 4. 故障现象网表反向追踪（支持中文症状、英文关键词、网络名或位号）
PYTHONPATH=src python -m lceda_bringup trace <project_path> "3V3 短路" --format md

# 5. 生成 2D 交互式点测与故障高亮网页看板（可选 --symptom 预高亮并 --open 打开浏览器）
PYTHONPATH=src python -m lceda_bringup view <project_path> -o bringup_viewer.html --symptom "3V3 短路"

# 6. DFT 可测性物理间隙评估与 1:1 Pogo-Pin 针床测试底板 .eprj3 生成
PYTHONPATH=src python -m lceda_bringup dft <project_path>
PYTHONPATH=src python -m lceda_bringup fixture <project_path> -o ./fixture_out

# 7. 本机嘉立创专业版原生严格 DRC 门禁与联合门禁（Fail-Closed）
PYTHONPATH=src python -m lceda_bringup doctor
PYTHONPATH=src python -m lceda_bringup drc <project_path>
PYTHONPATH=src python -m lceda_bringup gate <project_path>

# 8. 直接联动本机嘉立创专业版原生画布（净化图层、高亮网络、定位器件、导出 PNG / 3D .obj）
PYTHONPATH=src python -m lceda_bringup live <project_path> --symptom "3V3 短路" --zoom focus --snapshot live.png
# 加 --keep-open 可保留嘉立创可视化窗口供人工继续点测

# 9. 作为标准 MCP Server 挂载至 AI 宿主（JSON-RPC 2.0 Stdio，暴露 8 个工具）
PYTHONPATH=src python -m lceda_bringup mcp
```

## AI 助手回复硬性规范

1. **必须先运行命令再下结论**：不得跳过 `inspect / audit / plan / trace` 直接臆测电路问题或器件位号。
2. **坐标与阻值必须忠实引用工具实测输出**：向用户指示万用表点测位置时，明确给出 `位号.引脚号 @ (x, y) mm` 及 GND 参考焊盘。
3. **P0 致命项优先阻断提醒**：若 `audit` 输出包含 P0 告警（如 Type-C `CC1/CC2` 缺 5.1 kΩ 下拉或共用单颗电阻），必须先醒目提示整改再进行上电步骤。
4. **安全首电原则**：给出任何短路或通电排查建议时，必须先提醒「断电蜂鸣档确认无短路 → 限流电源小电流上电」，防止烧毁主控芯片。
