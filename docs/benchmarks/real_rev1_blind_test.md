# 真实开源与 AI 画板工程盲测报告（`v0.9.0`）

> 目的：不再只靠合成测试板，而是对 **GitHub 上公开的真实 AI 画板工程、官方 AI CLI 示例、带文档化硬件 Bug / 多版本迭代的 EasyEDA Pro 工程**（共 **32 块公开 `.epro2`/`.eprj3` + 5 块压测主板 = 37 块**）做盲测，**如实记录命中、误报修复与已知边界**。
>
> 合规说明：本报告仅记录脱敏实测统计与公开仓库来源链接，不在仓库内提交或再分发任何第三方原始 `.epro2` / `.eprj3` 二进制文件。

## 一、核心真实 AI 画板与 Bug 工程盲测总表（`v0.8.3` → `v0.9.0`）

| 工程与公开来源 | 背景 / 许可 | 规模（器件 / 走线 / 过孔 / 铜区） | `v0.8.3` 告警 | `v0.9.0` 告警 | 真实发现 / 误报修复 / 诚实边界 |
|---|---|---|---|---|---|
| **`easyeda/using-easyeda-cli-to-design-pcb-with-ai`** (`prompt-badge-4layer.eprj3`) | **官方 EasyEDA AI CLI 生成 4 层板**（无许可声明） | `295 / 2,475 / 380 / 182` | `P0=0, P1=15` (`HS-02:1, HS-06:2, HS-07:10, HS-08:2`) | **`P0=0, P1=14`** (`STACK-01:1, HS-02:1, HS-07:10, HS-08:2`) | ✅ **命中真坑**：`STACK-01` 抓出 `Inner1/Inner2` 有实铺铜但 `LAYER_PHYS` 仍停留在 `[1, 2]` 2 层叠层；`HS-08` 抓出 `5V (12.3 mm)` / `VBUS (3.4 mm)` 线宽仅 `0.20 mm`<br>🛠 **修复误报**：同步 JS `v0.8.2` 短线防呆后，2 条 `OSC_OUT` 假 `HS-06` 残桩归零 |
| **`hx23840/S3-PX4-FC`** (`S3-PX4-FC-V016-R2.epro2`) | **Codex + GPT-6 Astra 设计的 ESP32-S3 飞控**（NOASSERTION） | `81 / 805 / 154 / 11` | `P0=0, P1=9` (`HS-05:9`) | **`P0=0, P1=10`** (`STACK-01:1, HS-05:9`) | ✅ **命中真坑**：即使迭代到 `V016 R2`，仍检出 **`STACK-01`**（`Inner1/Inner2` 实铜 + 走线，但 `LAYER_PHYS` 仅声明 `[1, 2]`）与 **9 处 `USB_DP/DM` 90°/91° 直角拐弯**<br>✅ `CC1/CC2`、`I2C`、`FC_BOOT`、USB 等长（`0.002 mm` / `0.178 mm`）均 0 误报 |
| **`gjjjjjjjjjy/easyboard`** (`ch340-3v3-mini.eprj3`) | **AI Agent 闭环生成板**（Apache-2.0，验收文档标 DRC 0） | `10 / 114 / 32 / 18` | `P0=0, P1=6` | **`P0=0, P1=6`** (`IF-01:1, HS-02:1, HS-07:4`) | ✅ **命中真坑**：`DRC 0` 掩盖了 `USB_DP/USB_DN` **等长偏差 `4.803 mm > 2.0 mm` + 过孔不对称 (`0 vs 2`)**、`USB_DN` 换层孔 `4.67 mm` 无地孔及 4 处参考地缺失 |
| **`gjjjjjjjjjy/easyboard`** (`ch340-3v3-ttl::PCB1.epcb2`) | **AI Agent 闭环生成板**（Apache-2.0） | `12 / 164 / 32 / 16` | 多板未指定报错 | **`P0=0, P1=11`** (`IF-01:1, HS-02:2, HS-07:8`) | ✅ **命中真坑**：`USB_DP/USB_DN` **等长偏差 `11.65 mm` + 过孔不对称 (`4 vs 3`)** |
| **`gjjjjjjjjjy/easyboard`** (`th-node-qwiic::PCB1.epcb2` / `aht20-node` / `rs485-3v3`) | AI Agent 生成板（Apache-2.0） | `14~31 c` | `P0=0, P1=0` | **`P0=0, P1=0`** | ✅ 简单板保持零误报 |
| **`gotthardp/entrylens`** (`ProPrj_Entrylens_2026-11-04.epro2`) | **Claude Code 辅助 LoRaWAN + ToF 4 层板**（review 后定版） | `77 / 368 / 152 / 31` | `P0=0, P1=13` (**含 9 条假 `PWR-01`**) | **`P0=0, P1=4`** (`HS-03:1, HS-07:2, HS-08:1`) | 🛠 **修复误报**：带电压域后缀的逻辑线（`I2C_SCL_1V8`、`TOF_INT_3V3`、`NFC_GPO_3V3` 等）与 `5V_MONITOR` 曾误判电源轨，修复后 **9 条假 `PWR-01` 全部清零**。<br>ℹ️ 注：review 前版本 `2026-09-28.epro2` 托管于 Git LFS，未拉取实体对比 |
| **`makoshan/OpenEMG`** (`OpenEMG-MAIN-V1.0B.eprj3`) | 开源多通道肌电主板（MIT，首件定版） | `139 / 983 / 267 / 46` | `P0=0, P1=13` (**含 2 条假 `IF-02`**) | **`P0=0, P1=11`** (`HS-01:1, HS-02:6, HS-07:4`) | 🛠 **修复误报**：`IMU_SDA`/`IMU_SCL` 经 `R39/R40 (22 Ω)` 串联阻尼电阻接 `R37/R38 (4.7 kΩ)` 上拉；增加 1 跳 `≤100 Ω` 追踪后 **2 条假 `IF-02` 清零** |
| **`xunjra/USB-Hub-2.0`** (`USB Hub.eprj3`) | SL2.1A 四口 USB 2.0 Hub（待实测） | `20 / 214 / 7 / 2` | `P0=0, P1=0` (**漏检 5 对差分**) | **`P0=0, P1=7`** (`XTAL-01:2, HS-07:5`) | ✅ **补齐漏报**：`DP/DM`, `DP1/DM1..DP4/DM4` 无 `USB` 前缀，现已全部识别（实测等长 `0.000~0.142 mm`，良好）；新增 **`XTAL-01`** 提示 `X1(12MHz)` 无外置负载电容（SL2.1A 内置，建议复核手册）且距 `U1.15` 达 **`8.92 mm`** |
| **`jzwsbdem/Balance-Car`** (`FinalCar.epcb2`, Issue #1) | STM32 平衡车底板（**已知真实 Bug：蓝牙 `TX↔TX, RX↔RX`**） | `31 / 328 / 28 / 5` | `P0=0, P1=4` (**含 3 条电机假差分**) | **`P0=0, P1=1`** (`HS-02:1`) | 🛠 **修复误报**：直流电机线 `M1+/M1-`、`M2+/M2-` 不再误判高速差分对。<br>❌ **诚实漏报（边界）**：Issue #1 蓝牙排母 `BLUETOOTH` 为通用 `2.54-1*6P母`，`.epcb2` 不含管脚功能名，纯 PCB 几何/网表无法可靠判断外部模块 `TX/RX` 接反 |
| **`pStrikeZ/RhythKeyPro`** (`A0.epro2` / `A1.epro2`) | 音游控制器（CC BY-NC-SA 4.0） | `77 / 937` → `74 / 964` | `P0=0, P1=0` | **`P0=0, P1=0`** | A0→A1 仅移除 `D1/D2/D3`（`KO1~KO3`），两版均 0 误报 |
| **`BaLuoBiYa/EthBridge_Hardware`** (`EthBridge.eprj3`) | 多协议工业网桥（GPL-3.0） | `215 / 1,784 / 339 / 90` | `P0=0, P1=37` | **`P0=0, P1=37`** (`IF-02:2, HS-02:10, HS-04:5, HS-05:4, HS-07:12, HS-08:4`) | 复杂 4 层工业板稳定解析（`parse_errors=0`，`372 ms`） |

> 其余 `OpenEMG` 子板（共 16 块 `.epro2`）及 5 块压测主板（`H610` / `ESP32S31` / `RA6E2` / `CH32H417_LA` / `Astra_Orbit_Clock`）同步复测通过；`RA6E2` 新增 2 条真实 **`XTAL-01`** 提示（`X1 32.768kHz` 距 MCU `8.61 mm`、`X2 20MHz` 距 MCU `9.09 mm`）。

## 二、本次盲测直接驱动的 7 项引擎升级（Python + `.eext` JS 双端同步）

1. **`is_power_net()` 收紧**：排除电压域后缀逻辑线（`I2C_SCL_1V8`、`TOF_INT_3V3` 等）与 `_MONITOR` 后缀。
2. **`_find_diff_pairs()` 扩展裸 `DP/DM`**：识别无 `USB` 前缀的 `DP/DM`、`DP1/DM1..DP4/DM4`、`D+/D-`。
3. **`find_extended_diff_pairs()` 去噪**：排除电机/电池/LED/电源/端子（`M1+/M1-`、`BAT+/BAT-` 等）误入高速差分。
4. **`IF-02` 一跳串联电阻追踪**：支持穿过 `≤ 100 Ω` 串联阻尼电阻识别远端 I²C 上拉。
5. **同步 `HS-06` 短线防呆至 Python**：纳入 `< 0.05 mm` 焊盘入口微短线并检查 T 型支路，消除 `prompt-badge-4layer` 等假残桩。
6. **新增 `XTAL-01`（无源晶振）**：提醒外置负载电容缺失（附内置电容豁免提示）与距主控 `> 8.0 mm`。
7. **新增 `POUR-01` / `STACK-01`**：拦截未重建实铜（`POUR` 有框但 `POURED=0`）与内层有数据但 `LAYER_PHYS` 仍为 2 层叠层的典型 AI 脚本缺陷（在 **2 个独立 AI 4 层板** 上均真实命中）。

## 四、`v0.10.0` 扩充扫描（新增 7 仓库 / 25+ 板）、原生 DRC 反差与真机闭环实测

### A. 嘉立创专业版 `V4.1.128` 原生严格 DRC vs 照妖镜 `engine.js v0.10.0` 正面对比

| 公开真实 AI 板 | 嘉立创原生严格 DRC（实机） | `engine.js v0.10.0` | 原生 DRC 未报、照妖镜拦下的真坑 |
|---|---:|---:|---|
| **`gjjjjjjjjjy/easyboard` (`ch340-3v3-mini.eprj3`)** | **`0 项违规`（passed）** | **`76 / 100 · 黄灯`**（`23.0 ms`） | `IF-01`（`USB_DP/DN` 偏差 `4.803 mm` + 过孔 `0 vs 2`）、`HS-02`（回流地孔 `4.67 mm`）、`HS-07 × 2` |
| **`easyeda/using-easyeda-cli-to-design-pcb-with-ai` (`prompt-badge-4layer.eprj3`)** | **`1 项`**（仅 `Import Changes` 网表未同步） | **`44 / 100 · 黄灯`**（`7.7 ms`） | `STACK-01`（`Inner1/2` 有铜但叠层 `[1, 2]`）、`POUR-02 × 3`（最高 `53.5 mm²` 孤岛地铜皮）、`HS-08`（`5V 0.20 mm`）、`HS-02`、`HS-07 × 4` |
| **`makoshan/OpenEMG` (`OpenEMG-MAIN-V1.0B.eprj3`, 首件定版)** | — | **`88 / 100 · 绿灯`**（`5.9 ms`） | 正常定版板稳定给绿灯 |
| **`hx23840/S3-PX4-FC` (`S3-PX4-FC-V016-R2.epro2`, Codex+GPT-6 Astra)** | — | **`82 / 100 · 黄灯`**（`7.0 ms`） | `STACK-01` + `USB_DP/DM` 90°/91° 直角拐弯 |
| **`gotthardp/entrylens` (`ProPrj_Entrylens_2026-11-04.epro2`, Claude Code)** | — | **`82 / 100 · 黄灯`**（`2.8 ms`） | `HS-03`（`C17↔U4.6 12.6 mm`）、`HS-07`（`SPI_MISO`）、`HS-08`（`+5V 0.20 mm`） |

### B. 扩展 P0 检索（再扫 `RoboLink`、`Volti`、`SHA-TE`、`jlc-pcb-fit-agent`、`dfm-guard`、`Wirelss-Power-Pad`、`wish-eda`）

- **`liyufuxin/dfm-guard`（`Bridgeguard 555 Breath LED.eprj3`）**：反查抓出 **`decode_resistance_ohm()` / `decodeOhm()` 严重正则 Bug**——旧版将 `"5.1kΩ"` 解析失败，并将 `"RMC06035.1K5%N"` 误截为 `1K5`（`1500 Ω`）引发假 `IF-04`；修复后 `5.1kΩ` / `RMC06035.1K5%N` / `AC0603DR-07470RL` 均精确解析，`IF-04` 假警归零。
- **`julienchavas/Volti`**：`PCB_Volti_Core.epcb2`（100 器件）检出 `IF-01`（`USB_DP/DN` `3.316 mm` 偏差 + `2 vs 0` 过孔）与 `IF-02`（`I2C_SCL/SDA`）；`PCB_Volti_Ext_Audio.epcb2` 检出 3 块 `POUR-02` 孤岛地铜皮（`32.7 / 30.1 / 14.5 mm²`）；同时修复 `BUCK_BOOT` 电源自举脚误入 MCU `BOOT0` 检查。
- **`jiesou/RoboLink`（`STM32F103 最小系统.epcb2`）**：检出 `XTAL-01`（`X1 12MHz` 距主控 `9.74 mm`）。
- **`1314520alu/SHA-TE-project`（`power-source.epcb2`）**：检出 `IF-03`（`CAN_H/CAN_L` 缺 `120 Ω`）与 `HS-06` 残桩。
- **`BaLuoBiYa/EthBridge_Hardware`**：修复 `ETH_3V3` 电源轨因含 `ETH` 子串误入 `HS-02` 的 Bug。
- **诚实记录**：本次累计扫描 **60+ 块公开 `.epro2` / `.eprj3` / `.epcb2`**，均已由作者在发布前修掉致命 `CC1/CC2` 缺失（实板 `P0 = 0`）；`P0` 阻断场景目前由公开反面教材 `Case 02` 与单测验证，后续若征集到真实社区翻车废板 `Rev 1` 将继续增补盲测。

### C. `ch340-3v3-mini` 副本真机修复闭环验证（`lceda-pro V4.1.128`）

1. **修前基线**：原生严格 `DRC = 0`（`true`），照妖镜 `v0.10.0` 评分 **`76 / 100`（黄灯，`P1=4`）**，输出结构化 `AI 修复指令`；
2. **门禁价值实证**：尝试直接对 `USB_DP` 做 45° 等长绕线时（`skew` 从 `4.803 mm` 降至 `1.745 mm`），原生严格 DRC 当场拦截了与 `USB_DN`/`RXD` 的间距冲突（`19` 项违规），证实「照妖镜 + 严格 DRC」联合门禁能拦住盲目自动改线引入的新短路；
3. **安全修复复测**：在副本 `(4.20, 6.00) mm` 处补入 GND 回流地孔（距 `USB_DN` 换层孔 `1.01 mm`）并保存 → 原生严格 **`DRC = 0`（`true`，`errCount = 0`）**，**`HS-02` 当场清零**（Python `P1`: `6 → 5`；插件评分 **`76 → 82 / 100`**，`P1`: `4 → 3`）。

## 五、诚实局限与已知边界

- **无管脚语义的通用排针反接**（如 `Balance-Car` Issue #1 的 `BLUETOOTH` `2.54-1*6P` 排母 `TX↔TX`）：`.epcb2` 不保存外接模块丝印定义，纯 PCB 检测无法可靠拦截。
- **LFS 托管的历史版本 / 未拉取的早期 PCB**：本次未对 `entrylens` 2026-09-28 旧版做前后 diff。
- **非定量阻抗声明**：`POUR-01` / `STACK-01` / `HS-01~08` 为几何与叠层完整性防呆，不替代电磁场求解器。
