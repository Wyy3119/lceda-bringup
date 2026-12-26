# 更新日志（CHANGELOG）

## v0.23.0（2026-12-26）
- **BOM 关键电气参数抽取与直替/平替对比**：直接从嘉立创 `eda.lib_Device` 官方 `otherProperty` 提取 `Voltage Rating` / `Tolerance` / `Temperature Coefficient` / `Power` / `CPU Maximum Speed` / `Program Storage Size` / `RAM Size` / `Voltage - Supply` / `Number of I/O`，卡片与导出 CSV 同步展示参数差异，并自动高亮 **`最低供电电压收窄`（如 `STM32F103C8T6 2V~3.6V → GD32F103C8T6 2.6V~3.6V`）** 与 **电容耐压降低** 提醒。
- **电容防降额兼容英文属性**：`parseVoltageV()` 优先读取 `otherProperty['Voltage Rating']`，再回退中文描述正则。
- **BOM 系统库并发预取（`concurrency = 6`）**：基于官方 `searchByProperties` 接口并发预取所有已知 `C` 编号及常用基础库候选，大幅缩短大板扫描耗时（零未文档化接口）。
- **扩展市场合规**：新增并随 `.eext` 打包 `CHANGELOG.md`。

## v0.22.0（2026-12-25）
- **BOM 降本闭环修复**：保存后自动重读画布刷新 `lastBoard`；新增分类筛选胶囊、实时核验进度、`刷新` 按钮、同封装基础库「一键批量试换」（保留 `primitiveLock`）；合单提示支持 `0.1uF/100nF` 归一化；阻容归一化补齐 `4K7` / `5R1` / `0.47uF` / `0.047uF`。
- **点测 & 故障反查升级**：Stage 0/1 新增实测值录入自动判 `过/挂`、顶部进度条、`清空记录`、折叠式上电前告警、Stage 2 `定位 + 过/挂`（晶振点挂直跳反查）；黑笔 GND 跳过整板铺铜泛白；Markdown 导出同步包含实测进度。
- **AI 修复脚本修正**：`POUR-02` 使用实际孤岛网络名（如 `AGND`/`PGND`）。

## v0.21.0（2026-12-23）
- 新增画布原生 **「点测 & 故障反查」** 标签页（与开源 `eext-interactive-html-bom` 互补）。

## v0.20.0（2026-12-23）
- 移除实验性强制补 100nF 电容按钮，保留严格 DFM 防压盘/防扎堆过孔护卫与 `DFM-02` 只读检查。

## v0.19.0（2026-12-23）
- 新增 `isViaSpotDfmClean()`、`findNearbyBlockers()` 与 `DFM-02` 同网过孔压盘/重叠检测。

## v0.18.0（2026-12-23）
- `POUR-02` 改用鞋带公式真实面积与热焊盘抠洞识别；新增电容耐压防降额护卫；`XTAL-01` 精确到单引脚；`POUR-02` 自动切层定位。

## v0.17.0（2026-12-23）
- 修复 `pcb_PrimitivePoured` `10 mil` 单位与 `'R'` 板框 Y 方向；严格隔离运放与比较器（`TL072 ≠ LM393`）；内置 49 颗实机核验常用阻容/LED 基础库直替索引（运行时二次复查）；新增 `SCH-01` 游离原理图提醒；完成 11 块公开工程回归报告。
