# 公开可复现 `.eprj3` 演示工程集（`cases/`）

本目录包含 **3 套 100% 原创、MIT 开源、严格遵循嘉立创 EDA 专业版 V4.1.78 格式规范的 `.eprj3` 演示工程**（可直接用嘉立创专业版客户端打开，亦可通过 `lceda-bringup` 零依赖全离线一键复现）。

## 案例一览

| 编号 | 工程目录 | 场景定位 | 器件 / 焊盘 / 网络 | 预期体检与演示亮点 |
|---|---|---|---|---|
| **01** | `01_stm32_sensor_node/stm32_sensor_node.eprj3` | 健康标杆 STM32 传感器控制板 | 19 / 56 / 13 | 两级电源树（`VBUS → F1 → +5V → U1 → +3V3`）、独立 5.1 kΩ CC、4.7 kΩ I2C 上拉、10 kΩ BOOT0 下拉、4 颗专用测试点；**`0 P0 / 0 P1` 零误报**，DFT **93.3/100** |
| **02** | `02_esp32_typec_pitfalls/esp32_typec_pitfalls.eprj3` | 典型上电翻车排错板 | 6 / 33 / 12 | 故意埋入 4 类传统几何 DRC 查不出的实战坑：**`P0/IF-04`**（Type-C CC1/CC2 误共用单颗 5.1 kΩ 下拉）、**`P1/IF-02`**（I2C 缺上拉）、**`P1/MCU-01`**（BOOT0 悬空）、**`P1/MECH-01`**（非金属安装孔误绑 GND）；`audit` 以退出码 `2` 阻断 |
| **03** | `03_industrial_can_rs485/industrial_can_rs485.eprj3` | 工业 CAN + RS485 + USB 控制板 | 14 / 46 / 12 | 三级电源树（`+12V → MP1584EN → +5V → AMS1117 → +3V3`）；CAN 总线合规 120 Ω 零误报，精准抓出 **`P1/IF-03`**（RS485 缺 120 Ω 端接）与 **`P1/IF-01`**（USB 差分等长偏斜 + 过孔不对称）；DFT **96.7/100**，12 探针 1:1 针床零偏移 |

## 一键全量复现命令

```bash
# 运行全部自动化单元测试（含本目录 3 套案例断言）
python -m unittest discover -s tests -v

# 一键批跑 3 套案例：电路体检 + 上电工单 + 故障反查 + DFT + 1:1 针床零偏移生成 + 2D 交互式看板
PYTHONPATH=src python scripts/run_cases_demo.py
```

## 单案例常用命令行体验

```bash
# 案例 01：生成 2D 交互式上电调试与短路排错看板并自动打开浏览器
PYTHONPATH=src python -m lceda_bringup view cases/01_stm32_sensor_node --symptom "3V3 短路" -o demo_out/case01_viewer.html --open

# 案例 02：拦截 P0 缺陷并按故障现象“USB 无法识别”反向溯源
PYTHONPATH=src python -m lceda_bringup audit cases/02_esp32_typec_pitfalls
PYTHONPATH=src python -m lceda_bringup trace cases/02_esp32_typec_pitfalls "USB 无法识别"

# 案例 03：DFT 可测性评估并生成 1:1 Pogo-Pin 针床测试底板 .eprj3 工程
PYTHONPATH=src python -m lceda_bringup dft cases/03_industrial_can_rs485
PYTHONPATH=src python -m lceda_bringup fixture cases/03_industrial_can_rs485 -o demo_out/case03_fixture
```
