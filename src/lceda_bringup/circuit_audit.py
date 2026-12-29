"""电路防呆体检引擎：覆盖电源树、5 大通信接口、MCU 启动脚、非金属化孔与测试点覆盖率。"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from .highspeed_audit import run_highspeed_audit
from .models import BoardProject, Component

_GND_RE = re.compile(r"(^|[_+\-])(GND|PGND|AGND|DGND|VSS|GNDA|GNDD|COM)\d*($|[_+\-])", re.IGNORECASE)
_POWER_RE = re.compile(
    r"(^|[_+\-])(VBUS|VIN|VSYS|VBAT|VCC|VDD|VDDIO|VDDA|DVDD|AVDD|3V3|3\.3V|V3P3|5V|V5|12V|24V|1V8|2V5|2V8|1V2)\w*$",
    re.IGNORECASE,
)
_I2C_RE = re.compile(r"(^|[_-])(I2C\d*_|IIC\d*_)?(SDA|SCL)\d*($|[_-])", re.IGNORECASE)
_UART_RE = re.compile(r"(^|[_-])(UART\d*|USART\d*|DEBUG|TTL|RS232)?[_-]?(TXD?|RXD?)\d*($|[_-])", re.IGNORECASE)
_DIFF_OR_HS_RE = re.compile(
    r"([_-](DP|DN|P|N)|[+-]$|^(DDI|DP|HDMI|PCIE|EXP_|SATA|LAN\d*_|ETH\d*_|RGMII|SGMII|MIPI|LVDS|CSI|DSI|USB\d*_(TX|RX)))",
    re.IGNORECASE,
)
_SPI_RE = re.compile(r"(^|[_-])(SPI\d*|QSPI\d*|FLASH|LCD|SD)?[_-]?(MOSI|MISO|SCLK|SCK)\d*($|[_-])", re.IGNORECASE)
_CAN_LOGIC_RE = re.compile(r"(^|[_-])(FD)?CAN\d*[_-]?(TXD?|RXD?)\d*($|[_-])", re.IGNORECASE)
_USB_CC_RE = re.compile(r"(^|[_-])(USB|TYPEC|USBC)?[_-]?(CC[12])$", re.IGNORECASE)
_BOOT_RE = re.compile(r"(^|[_-])(BOOT\d*|STRAPPING)\d*$", re.IGNORECASE)
_NON_MCU_BOOT_RE = re.compile(r"(BUCK|BOOST|DCDC|SW|DRV|GATE|BST|PWR|TPS|MP\d|XL\d|LM\d|SY\d)[_-]?BOOT", re.IGNORECASE)
_RESET_RE = re.compile(r"^(?:MCU_|STM_|ESP_|SYS_|CPU_)?(NRST|NRESET|RST_N|RESET_N|CHIP_EN|CHIP_PU)$", re.IGNORECASE)
_LED_SKIP_META_RE = re.compile(r"WS2812|SK6812|APA102|RGB.?IC|BUILTIN|内置电阻|\b(5V|12V|24V)\b", re.IGNORECASE)
_POL_CAP_RE = re.compile(
    r"(?:^|[\s_\-/])(CP\d*|CAP-?POL|CAP-?SMD|CAP-?TH|ELEC|ALUM|TANT|SMD-?EC|CASE-?[ABCD]|EIA-?[ABCD]|3216-?18|3528-?21|6032-?28|7343-?31|D\d+(?:\.\d+)?X\d|Ø\d)|电解|钽电容|铝电解|有极性",
    re.IGNORECASE,
)
_NEG_RAIL_RE = re.compile(r"(^|[_+-])(VEE|AVSS|DVSS|NEG|VNEG)|^-\d|[_-]-\d", re.IGNORECASE)
_POS_PIN_RE = re.compile(r"^(1|\+|A|POS|P)$", re.IGNORECASE)
_NEG_PIN_RE = re.compile(r"^(2|-|K|C|NEG|N)$", re.IGNORECASE)
_MLCC_FP_RE = re.compile(r"(?:^|[^0-9])(0402|0603|0805|1206|1210)(?:[^0-9]|$)")
_CRIT_SINGLE_NET_RE = re.compile(
    r"(^|[_-])(I2C\d*|IIC\d*|SDA|SCL|SPI\d*|MOSI|MISO|SCK|SCLK|UART\d*|USART\d*|TXD?|RXD?|USB|DP|DM|D[+-]|CC[12]|CAN|RS485|485|SWDIO|SWCLK|SWO|JTAG|NRST|NRESET|RST_N|BOOT\d*|VBUS|3V3|3\.3V|V3P3|5V|12V|24V|1V8|VBAT|VSYS|XTAL|OSC|HSE|LSE)([_-]|\d|$)",
    re.IGNORECASE,
)
_SKIP_SINGLE_NET_RE = re.compile(r"^(NC|DNC|N\.C\.|FREE|UNUSED|SPARE|TEST|TP|ANT|\$)", re.IGNORECASE)


def _is_likely_typo_twin(a: str, b: str) -> bool:
    """判定两个归一化网络名是否为单字符拼写错误双生网（排除仅总线编号数字不同的网，如 I2C1 vs I2C3）。"""
    if a == b:
        return True
    if len(a) < 5 or len(b) < 5 or abs(len(a) - len(b)) > 1:
        return False
    i = j = diffs = 0
    diff_digit_only = False
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        diffs += 1
        if diffs > 1:
            return False
        if len(a) == len(b):
            if a[i].isdigit() and b[j].isdigit():
                diff_digit_only = True
            i += 1
            j += 1
        elif len(a) > len(b):
            i += 1
        else:
            j += 1
    if i < len(a) or j < len(b):
        diffs += 1
    return diffs == 1 and not diff_digit_only


_NON_POWER_PREFIX_RE = re.compile(
    r"^(ADC|SENS|LEVEL|DET|SIG|MEAS|MON|MONITOR|CTRL|PWM|LED|BTN|KEY|FB|EN|PG|PWRGD|PGOOD|SENSE|OVP|UVP|OCP|COMP|SS|SW|LX|BST|SYNC|MODE|VREF|REF|ISET|VSET|ALERT|FAULT)_",
    re.IGNORECASE,
)
_NON_POWER_SUFFIX_RE = re.compile(
    r"[_-](EN|FB|PG|PGD|PWRGD|PGOOD|OVERRIDE|OK|SENSE|SENS|MONITOR|MON|SEL|CTL|CTRL|DET|STAT|ALERT|FAULT|LX|BST|COMP|SS|LIM|ISEN|VSEN|REF|ADJ|TRIM|DRV|GATE|PWM|INT|IRQ|RST|RESET|DIS|SHDN|ON|OFF|FLAG|P|N)\d*$",
    re.IGNORECASE,
)
_DOMAIN_SUFFIXED_SIGNAL_RE = re.compile(
    r"(^|[_-])(I2C\d*|IIC\d*|SDA|SCL|SPI\d*|MOSI|MISO|SCK|SCLK|UART\d*|USART\d*|TXD?|RXD?|GPO|GPIO\d*|INT\d*|IRQ\d*|SYNC|TRIG|ACK|READY|BUSY|CS\d*|NSS|RST|NRST|RESET|PWM|LED|BUZZ|KEY|BTN|SWDIO|SWCLK|JTAG|CAN|LIN|ADC|SENS|STAT|CTRL|CTL|FLAG|DET|MONITOR|DMA|DIR|STEP)[_-](?:1V2|1V8|2V5|2V8|3V3|3\.3V|V3P3|5V|V5|12V|24V)$",
    re.IGNORECASE,
)


def is_gnd_net(net: str) -> bool:
    return bool(net and _GND_RE.search(net))


def is_power_net(net: str) -> bool:
    if (
        not net
        or is_gnd_net(net)
        or _NON_POWER_PREFIX_RE.search(net)
        or _NON_POWER_SUFFIX_RE.search(net)
        or _DOMAIN_SUFFIXED_SIGNAL_RE.search(net)
    ):
        return False
    return bool(_POWER_RE.search(net))


def infer_nominal_voltage(net: str) -> Optional[float]:
    """根据电源网络命名推断标称电压（V），用于生成上电测试预期范围。"""
    u = net.upper()
    if re.search(r"24V", u):
        return 24.0
    if re.search(r"12V", u):
        return 12.0
    if re.search(r"VBUS|5V|V5", u):
        return 5.0
    if re.search(r"VBAT", u):
        return 3.7
    if re.search(r"3V3|3\.3V|V3P3", u):
        return 3.3
    if re.search(r"2V8", u):
        return 2.8
    if re.search(r"2V5", u):
        return 2.5
    if re.search(r"1V8", u):
        return 1.8
    if re.search(r"1V2", u):
        return 1.2
    return None


def discover_power_tree(project: BoardProject) -> Dict[str, Any]:
    """自动识别所有电源轨、稳压/保护链路（如 VBUS → F1 → +5V → U4 AMS1117 → +3V3）及去耦电容数量。"""
    all_nets = project.all_nets()
    power_nets = sorted(n for n in all_nets if is_power_net(n))
    gnd_nets = sorted(n for n in all_nets if is_gnd_net(n))
    comp_map = project.component_by_designator()
    comp_nets = project.component_nets()

    rails: List[Dict[str, Any]] = []
    for pnet in power_nets:
        decoupling_caps: List[str] = []
        connected_ics: List[str] = []
        testpoints: List[str] = []
        for des, nets in sorted(comp_nets.items()):
            if pnet not in nets:
                continue
            comp = comp_map.get(des)
            if not comp:
                continue
            if comp.role == "capacitor" and any(is_gnd_net(x) for x in nets):
                decoupling_caps.append(des)
            elif comp.role == "testpoint":
                testpoints.append(des)
            elif comp.role in ("ic", "regulator"):
                connected_ics.append(comp.display_label())

        probe = project.best_probe_pad(pnet)
        rails.append({
            "net": pnet,
            "nominal_v": infer_nominal_voltage(pnet),
            "decoupling_caps": decoupling_caps,
            "connected_ics": connected_ics[:12],
            "dedicated_testpoints": testpoints,
            "recommended_probe_pad": probe.to_dict() if probe else None,
        })

    # 追踪跨接两条电源轨的稳压器 / 保险丝 / 磁珠链路
    links: List[Dict[str, Any]] = []
    for des, nets in sorted(comp_nets.items()):
        comp = comp_map.get(des)
        if not comp or comp.role not in ("regulator", "protection", "inductor"):
            continue
        touched_pwr = sorted(n for n in nets if is_power_net(n))
        if len(touched_pwr) >= 2:
            # 按推断电压从高到低排序作为上下游方向
            ordered = sorted(
                touched_pwr,
                key=lambda x: (-(infer_nominal_voltage(x) or 0.0), 0 if "VBUS" in x.upper() or "VIN" in x.upper() else 1, x),
            )
            links.append({
                "component": comp.display_label(),
                "designator": des,
                "role": comp.role,
                "from_net": ordered[0],
                "to_net": ordered[-1],
                "all_power_nets": ordered,
            })

    return {
        "gnd_nets": gnd_nets,
        "power_rails": rails,
        "power_links": links,
    }


def _find_diff_pairs(all_nets: Set[str]) -> List[Dict[str, str]]:
    upper_map = {n.upper(): n for n in all_nets if n}
    pairs: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str]] = set()

    def _add(proto: str, p: str, n_cands: List[str]) -> None:
        for cand in n_cands:
            real_n = upper_map.get(cand.upper())
            if real_n and real_n != p:
                key = tuple(sorted((p, real_n)))
                if key not in seen:
                    seen.add(key)
                    pairs.append({"protocol": proto, "net_p": p, "net_n": real_n})
                return

    for net in sorted(all_nets):
        if _CAN_LOGIC_RE.search(net):
            continue
        m = re.match(r"^(.*USB.*?)D([_-]?)P(\d*)$", net, re.IGNORECASE)
        if m:
            _add("USB", net, [f"{m.group(1)}D{m.group(2)}M{m.group(3)}", f"{m.group(1)}D{m.group(2)}N{m.group(3)}"])
            continue
        m = re.match(r"^D([_-]?)P(\d*)$", net, re.IGNORECASE)
        if m:
            _add("USB", net, [f"D{m.group(1)}M{m.group(2)}", f"D{m.group(1)}N{m.group(2)}"])
            continue
        m = re.match(r"^(.*USB.*?)D\+(\d*)$", net, re.IGNORECASE)
        if m:
            _add("USB", net, [f"{m.group(1)}D-{m.group(2)}"])
            continue
        m = re.match(r"^D\+(\d*)$", net, re.IGNORECASE)
        if m:
            _add("USB", net, [f"D-{m.group(1)}"])
            continue
        m = re.match(r"^(.*CAN\d*[_-]?)H(\d*)$", net, re.IGNORECASE)
        if m:
            _add("CAN", net, [f"{m.group(1)}L{m.group(2)}"])
            continue
        m = re.match(r"^(.*(?:RS)?485\d*[_-]?)A(\d*)$", net, re.IGNORECASE)
        if m:
            _add("RS485", net, [f"{m.group(1)}B{m.group(2)}"])
            continue
    return pairs


def run_circuit_audit(project: BoardProject, include_highspeed: bool = True) -> Dict[str, Any]:
    """执行打样前与上电前电路防呆体检，返回结构化 findings 与评分摘要。"""
    all_nets = project.all_nets()
    comp_map = project.component_by_designator()
    comp_nets = project.component_nets()
    net_len = project.net_trace_length_mm()
    net_vias = project.net_via_count()

    power_tree = discover_power_tree(project)
    findings: List[Dict[str, Any]] = []

    resistors = {d: ns for d, ns in comp_nets.items() if comp_map.get(d) and comp_map[d].role == "resistor"}
    capacitors = {d: ns for d, ns in comp_nets.items() if comp_map.get(d) and comp_map[d].role == "capacitor"}

    # 1. MECH-01: 非金属化独立安装孔误绑电气网络（防止飞针表重复行或工艺冲突）
    for pad in project.pads:
        if pad.designator == "BOARD" and not pad.plated and pad.net:
            findings.append({
                "rule_id": "MECH-01",
                "severity": "P1",
                "category": "mechanical",
                "net": pad.net,
                "target": f"BOARD.{pad.pad_num} @ ({round(pad.x_mm, 2)}, {round(pad.y_mm, 2)})mm",
                "message": f"非金属化安装孔 {pad.pad_num} 误绑定了电气网络 {pad.net}，建议清空其网络属性",
                "advisory": False,
            })

    # 2. PWR-01: 电源轨去耦电容核查
    for rail in power_tree["power_rails"]:
        pnet = rail["net"]
        if rail["connected_ics"] and not rail["decoupling_caps"]:
            findings.append({
                "rule_id": "PWR-01",
                "severity": "P1",
                "category": "power",
                "net": pnet,
                "target": ", ".join(rail["connected_ics"][:4]),
                "message": f"电源轨 {pnet} 连接了有源器件但未检测到对地去耦电容，建议就近补加 100 nF 退耦电容",
                "advisory": True,
            })

    # 3. IF-01: USB / CAN / RS485 差分对等长与过孔对称
    diff_pairs = _find_diff_pairs(all_nets)
    for pair in diff_pairs:
        proto, np_n, nn_n = pair["protocol"], pair["net_p"], pair["net_n"]
        lp, ln = round(net_len.get(np_n, 0.0), 3), round(net_len.get(nn_n, 0.0), 3)
        vp, vn = net_vias.get(np_n, 0), net_vias.get(nn_n, 0)
        skew = round(abs(lp - ln), 3)
        limit = 2.0 if proto == "USB" else 5.0
        if (lp > 0 or ln > 0) and (skew > limit or vp != vn):
            reasons = []
            if skew > limit:
                reasons.append(f"等长偏差 {skew} mm > {limit} mm")
            if vp != vn:
                reasons.append(f"换层过孔不对称（{vp} vs {vn}）")
            findings.append({
                "rule_id": "IF-01",
                "severity": "P1",
                "category": "interface",
                "net": f"{np_n}/{nn_n}",
                "target": f"{proto} 差分对",
                "message": f"{proto} 差分对 {np_n}/{nn_n}：" + "；".join(reasons),
                "advisory": False,
            })

    # 4. IF-02: I2C（SDA/SCL）上拉电阻及真实解码阻值核验（兼容 ≤100 Ω 串联阻尼电阻一跳追踪）
    i2c_nets = sorted(n for n in all_nets if _I2C_RE.search(n))
    for net in i2c_nets:
        search_nets = {net}
        for des, rnets in sorted(resistors.items()):
            rcomp = comp_map[des]
            if net in rnets and rcomp.ohm is not None and 0.0 < rcomp.ohm <= 100.0:
                for x in rnets:
                    if x != net and not is_power_net(x) and not is_gnd_net(x):
                        search_nets.add(x)
        pullups: List[Component] = []
        seen_pu: Set[str] = set()
        for des, rnets in sorted(resistors.items()):
            if des in seen_pu:
                continue
            matched_n = next((sn for sn in search_nets if sn in rnets), None)
            if matched_n and any(is_power_net(x) for x in rnets if x != matched_n):
                seen_pu.add(des)
                pullups.append(comp_map[des])
        if not pullups:
            findings.append({
                "rule_id": "IF-02",
                "severity": "P1",
                "category": "interface",
                "net": net,
                "target": net,
                "message": f"I2C 网络 {net} 未检测到板载上拉电阻，请确认外接模块已自带上拉或补充 4.7 kΩ 上拉至 3.3 V",
                "advisory": True,
            })
        else:
            for r in pullups:
                if r.ohm is not None and not (500.0 <= r.ohm <= 50_000.0):
                    findings.append({
                        "rule_id": "IF-02",
                        "severity": "P1",
                        "category": "interface",
                        "net": net,
                        "target": r.display_label(),
                        "message": f"I2C 上拉电阻 {r.display_label()} 解析阻值 {r.ohm:.0f} Ω 偏离常规 1k~10kΩ 区间",
                        "advisory": True,
                    })

    # 5. IF-03: CAN / RS485 差分总线 120 Ω 终端电阻核验（兼容分裂端接）
    for pair in diff_pairs:
        if pair["protocol"] not in ("CAN", "RS485"):
            continue
        proto, np_n, nn_n = pair["protocol"], pair["net_p"], pair["net_n"]
        direct = [comp_map[d] for d, ns in resistors.items() if np_n in ns and nn_n in ns]
        # 分裂端接检测：各经电阻连到中间网络，中间网络接电容到 GND
        p_mids = {m for d, ns in resistors.items() if np_n in ns for m in ns if m != np_n and not is_gnd_net(m) and not is_power_net(m)}
        n_mids = {m for d, ns in resistors.items() if nn_n in ns for m in ns if m != nn_n and not is_gnd_net(m) and not is_power_net(m)}
        split_mids = [m for m in (p_mids & n_mids) if any(m in cns and any(is_gnd_net(g) for g in cns) for cns in capacitors.values())]
        if not direct and not split_mids:
            findings.append({
                "rule_id": "IF-03",
                "severity": "P1",
                "category": "interface",
                "net": f"{np_n}/{nn_n}",
                "target": f"{proto} 总线",
                "message": f"{proto} 总线 {np_n}/{nn_n} 未检测到 120 Ω 终端电阻（或分裂端接），若为总线末端请补加或预留焊盘",
                "advisory": True,
            })
        for r in direct:
            if r.ohm is not None and not (90.0 <= r.ohm <= 150.0):
                findings.append({
                    "rule_id": "IF-03",
                    "severity": "P1",
                    "category": "interface",
                    "net": f"{np_n}/{nn_n}",
                    "target": r.display_label(),
                    "message": f"{proto} 端接电阻 {r.display_label()} 解析阻值 {r.ohm:.0f} Ω 偏离标准 120 Ω",
                    "advisory": True,
                })

    # 6. IF-04: USB Type-C CC1/CC2 独立 5.1 kΩ 下拉核验
    cc_nets = sorted(n for n in all_nets if _USB_CC_RE.search(n))
    cc_res_map: Dict[str, Set[str]] = {}
    for net in cc_nets:
        pds = [comp_map[d] for d, ns in sorted(resistors.items()) if net in ns and any(is_gnd_net(x) for x in ns)]
        pd_ics = [d for d, ns in comp_nets.items() if net in ns and comp_map.get(d) and comp_map[d].role == "ic"]
        cc_res_map[net] = {r.designator for r in pds}
        if not pds and not pd_ics:
            findings.append({
                "rule_id": "IF-04",
                "severity": "P0",
                "category": "interface",
                "net": net,
                "target": net,
                "message": f"Type-C {net} 缺失独立 5.1 kΩ 下拉电阻到 GND（且无 PD 芯片），使用双头 C-to-C 线时将输出 0 V",
                "advisory": False,
            })
        for r in pds:
            if r.ohm is not None and not (4_500.0 <= r.ohm <= 5_600.0):
                findings.append({
                    "rule_id": "IF-04",
                    "severity": "P1",
                    "category": "interface",
                    "net": net,
                    "target": r.display_label(),
                    "message": f"Type-C {net} 下拉电阻 {r.display_label()} 解析阻值 {r.ohm:.0f} Ω 偏离标准 5.1 kΩ",
                    "advisory": True,
                })
    if len(cc_nets) >= 2:
        shared = sorted(cc_res_map.get(cc_nets[0], set()) & cc_res_map.get(cc_nets[1], set()))
        if shared:
            findings.append({
                "rule_id": "IF-04",
                "severity": "P0",
                "category": "interface",
                "net": f"{cc_nets[0]}/{cc_nets[1]}",
                "target": ", ".join(shared),
                "message": f"Type-C {cc_nets[0]} 与 {cc_nets[1]} 严禁共用单颗下拉电阻 {shared}，必须各自独立接 5.1 kΩ 到 GND",
                "advisory": False,
            })

    # 7. MCU-01: BOOT0 / NRST 启动与复位引脚防悬空检查
    for net in sorted(all_nets):
        if _BOOT_RE.search(net) and not _NON_MCU_BOOT_RE.search(net):
            has_bias = any(net in ns for ns in resistors.values())
            if not has_bias:
                findings.append({
                    "rule_id": "MCU-01",
                    "severity": "P1",
                    "category": "mcu_boot",
                    "net": net,
                    "target": net,
                    "message": f"MCU 启动脚 {net} 未检测到上下拉偏置电阻，悬空可能导致偶发无法正常启动",
                    "advisory": True,
                })

    # 7.5 XTAL-01: 无源晶振负载电容缺失与距主控过远检查（AI 画板高频翻车点）
    for comp in project.components:
        if comp.role != "crystal":
            continue
        x_nets = sorted(
            n for n in comp_nets.get(comp.designator, ())
            if n and not is_gnd_net(n) and not is_power_net(n)
        )
        if not x_nets:
            continue
        missing_caps = [
            xn for xn in x_nets
            if not any(xn in cns and any(is_gnd_net(g) for g in cns) for cns in capacitors.values())
        ]
        if missing_caps:
            findings.append({
                "rule_id": "XTAL-01",
                "severity": "P1",
                "category": "clock",
                "net": "/".join(missing_caps),
                "target": comp.display_label(),
                "message": f"晶振 {comp.display_label()} 引脚网络 {'/'.join(missing_caps)} 未检测到对地负载电容（若芯片未内置负载电容，请按 CL 公式补齐两颗 C0G/NP0 电容）",
                "advisory": True,
            })
        worst_dist = 0.0
        worst_pair = ""
        for xn in x_nets:
            x_pads = [p for p in project.pads if p.designator == comp.designator and p.net == xn]
            ic_pads = [
                p for p in project.pads
                if p.net == xn and comp_map.get(p.designator) and comp_map[p.designator].role == "ic"
            ]
            if x_pads and ic_pads:
                d_min = min(((xp.x_mm - ip.x_mm) ** 2 + (xp.y_mm - ip.y_mm) ** 2) ** 0.5 for xp in x_pads for ip in ic_pads)
                if d_min > worst_dist:
                    worst_dist = d_min
                    worst_pair = xn
        if worst_dist > 8.0:
            findings.append({
                "rule_id": "XTAL-01",
                "severity": "P1",
                "category": "clock",
                "net": worst_pair,
                "target": comp.display_label(),
                "message": f"晶振 {comp.display_label()} 距主控最近时钟焊盘达 {worst_dist:.2f} mm（> 8.0 mm），寄生电容与时钟 EMI 偏大，建议紧贴 MCU 摆放",
                "advisory": True,
            })

    # 7.6 POUR-01 / STACK-01: 未重建实铜边界与内层叠层不一致检查
    pour_layers = sorted({r.layer_id for r in project.copper_regions if r.kind == "pour"})
    poured_layers = {r.layer_id for r in project.copper_regions if r.kind == "poured"}
    unpoured_layers = [lid for lid in pour_layers if lid not in poured_layers]
    if unpoured_layers:
        names = [project.layers.get(lid, f"L{lid}") for lid in unpoured_layers]
        findings.append({
            "rule_id": "POUR-01",
            "severity": "P1",
            "category": "stackup",
            "net": "",
            "target": ", ".join(names),
            "message": f"铜层 {', '.join(names)} 存在未重建的铺铜边界（POURED=0），导出 Gerber 或参考地连续性可能失效，请在编辑器执行全部重建覆铜",
            "advisory": True,
        })
    if project.stackup_order:
        stack_set = set(project.stackup_order)
        inner_used = sorted({
            r.layer_id for r in project.copper_regions
            if 15 <= r.layer_id <= 46 and r.layer_id not in stack_set
        } | {
            t.layer_id for t in project.traces
            if 15 <= t.layer_id <= 46 and t.layer_id not in stack_set
        })
        if inner_used:
            inames = [project.layers.get(lid, f"L{lid}") for lid in inner_used]
            findings.append({
                "rule_id": "STACK-01",
                "severity": "P1",
                "category": "stackup",
                "net": "",
                "target": ", ".join(inames),
                "message": f"内层 {', '.join(inames)} 存在铺铜或走线，但物理叠层 LAYER_PHYS 仅声明 {project.stackup_order}，请核对板层数量与叠层配置",
                "advisory": True,
            })

    # 7.7 POUR-02: 浮空孤岛地铜皮（面积 ≥ 4 mm²，无 GND 焊盘/过孔/走线连接）
    gnd_vias = [(v.x_mm, v.y_mm) for v in project.vias if is_gnd_net(v.net)]
    gnd_pads = [(p.x_mm, p.y_mm, p.layer_id) for p in project.pads if is_gnd_net(p.net)]
    gnd_trace_pts = [(t.start_mm[0], t.start_mm[1], t.layer_id) for t in project.traces if is_gnd_net(t.net)] + \
                    [(t.end_mm[0], t.end_mm[1], t.layer_id) for t in project.traces if is_gnd_net(t.net)]
    dead_islands = []
    for reg in project.copper_regions:
        if reg.kind != "poured" or not is_gnd_net(reg.net):
            continue
        area = (reg.bbox_mm[2] - reg.bbox_mm[0]) * (reg.bbox_mm[3] - reg.bbox_mm[1])
        if area < 4.0:
            continue
        if any(reg.contains_point(x, y) for x, y in gnd_vias):
            continue
        if any((lid == reg.layer_id or lid == 12) and reg.contains_point(x, y) for x, y, lid in gnd_pads):
            continue
        if any(lid == reg.layer_id and reg.contains_point(x, y) for x, y, lid in gnd_trace_pts):
            continue
        dead_islands.append((reg, area))
    for reg, area in sorted(dead_islands, key=lambda x: -x[1])[:4]:
        cx = round((reg.bbox_mm[0] + reg.bbox_mm[2]) / 2.0, 2)
        cy = round((reg.bbox_mm[1] + reg.bbox_mm[3]) / 2.0, 2)
        lname = project.layers.get(reg.layer_id, f"L{reg.layer_id}")
        findings.append({
            "rule_id": "POUR-02",
            "severity": "P1",
            "category": "stackup",
            "net": reg.net,
            "target": f"{lname} @ ({cx}, {cy}) mm",
            "message": f"浮空孤岛地铜皮 {lname}（包络约 {area:.1f} mm²）未见 GND 过孔/焊盘/走线接地，可能产生寄生耦合或天线效应，建议打缝合地孔或移除碎铜",
            "advisory": True,
        })

    # 7.8 LED-01: 2 脚普通 LED 直连电源轨与 GND（缺限流电阻，P0 致命）
    pads_by_des: Dict[str, List[Any]] = defaultdict(list)
    for p in project.pads:
        if p.designator and p.designator != "BOARD":
            pads_by_des[p.designator].append(p)

    for comp in project.components:
        if comp.role != "led":
            continue
        meta = f"{comp.part_number} {comp.value} {comp.footprint_name} {' '.join(comp.tags)}"
        if _LED_SKIP_META_RE.search(meta):
            continue
        cpads = pads_by_des.get(comp.designator, [])
        cnets = sorted({p.net for p in cpads if p.net})
        if len(cpads) > 2 or len(cnets) != 2:
            continue
        p_net = next((n for n in cnets if is_power_net(n)), "")
        g_net = next((n for n in cnets if is_gnd_net(n)), "")
        if p_net and g_net:
            findings.append({
                "rule_id": "LED-01",
                "severity": "P0",
                "category": "power",
                "net": f"{p_net}/{g_net}",
                "target": comp.display_label(),
                "message": f"LED {comp.display_label()} 直连 {p_net} 与 {g_net} 且未串联限流电阻，上电必过流烧毁，请串联 330Ω~2.2kΩ 限流电阻",
                "advisory": False,
                "location": {"x_mm": round(comp.x_mm, 3), "y_mm": round(comp.y_mm, 3), "layer_id": comp.layer_id},
            })

    # 7.9 NET-01: 关键命名网络仅连接 1 个焊盘且命中单字符拼写双生网（防重命名拼错断开，原生 DRC 易漏报）
    net_pad_map: Dict[str, List[Any]] = defaultdict(list)
    for p in project.pads:
        des = p.designator or ""
        if not des or des == "BOARD" or re.match(r"^(MH|H|MNT|FID|HOLE)\d*$", des, re.IGNORECASE) or not p.net:
            continue
        net_pad_map[p.net].append(p)
    multi_pad_nets = [n for n, ps in net_pad_map.items() if len(ps) >= 2]
    single_pad_named_nets: List[str] = []
    typo_hits: List[Tuple[str, Any, str]] = []
    for net, ps in sorted(net_pad_map.items()):
        if len(ps) != 1 or _SKIP_SINGLE_NET_RE.match(net) or is_gnd_net(net) or not _CRIT_SINGLE_NET_RE.search(net):
            continue
        p0 = ps[0]
        if re.match(r"^TP\d*", p0.designator or "", re.IGNORECASE):
            continue
        nk = re.sub(r"[^A-Z0-9]", "", net.upper())
        twin = next(
            (m for m in multi_pad_nets if m != net and _is_likely_typo_twin(nk, re.sub(r"[^A-Z0-9]", "", m.upper()))),
            "",
        )
        if twin:
            typo_hits.append((net, p0, twin))
        else:
            single_pad_named_nets.append(net)
    for net, p0, twin in typo_hits[:4]:
        findings.append({
            "rule_id": "NET-01",
            "severity": "P1",
            "category": "interface",
            "net": net,
            "target": f"{net} @ {p0.designator}.{p0.pad_num}",
            "message": f"关键网络 {net} 全板仅接 {p0.designator}.{p0.pad_num}，疑似与同板网络 {twin} 拼写不一致导致断路（原生 DRC 不会报错）",
            "advisory": True,
            "location": {"x_mm": round(p0.x_mm, 3), "y_mm": round(p0.y_mm, 3), "layer_id": p0.layer_id},
        })

    # 7.10 MCU-02: 主控复位脚（NRST / CHIP_EN / CHIP_PU）悬空无外部上拉与 RC 去耦电容
    resistors_all = [c for c in project.components if c.role == "resistor"]
    capacitors_all = [c for c in project.components if c.role == "capacitor"]
    for net in sorted(all_nets):
        if not _RESET_RE.match(net):
            continue
        on_ic = any(comp_map.get(des) and comp_map[des].role == "ic" and net in nets for des, nets in comp_nets.items())
        if not on_ic:
            continue
        has_pullup = any(
            net in comp_nets.get(r.designator, set()) and any(is_power_net(x) for x in comp_nets.get(r.designator, set()))
            for r in resistors_all
        )
        has_gnd_cap = any(
            net in comp_nets.get(cp.designator, set()) and any(is_gnd_net(x) for x in comp_nets.get(cp.designator, set()))
            for cp in capacitors_all
        )
        if not has_pullup and not has_gnd_cap:
            findings.append({
                "rule_id": "MCU-02",
                "severity": "P1",
                "category": "mcu",
                "net": net,
                "target": net,
                "message": f"主控复位脚 {net} 既无外部上拉电阻也无对地 RC 去耦电容，抗扰/ESD 能力弱易随机复位，建议补 10kΩ 上拉与 100nF 对地电容",
                "advisory": True,
            })

    # 7.11 THM-01: IC/稳压器大面积 SMD GND 散热焊盘（≥ 4.0 mm²）缺少接地散热过孔
    thm_seen: Set[Tuple[str, str]] = set()
    for p in project.pads:
        if p.hole_mm > 0 or p.layer_id not in (1, 2) or not is_gnd_net(p.net):
            continue
        area = p.width_mm * p.height_mm
        if area < 4.0:
            continue
        comp = comp_map.get(p.designator)
        if not comp or comp.role not in ("ic", "regulator"):
            continue
        tkey = (p.designator, p.pad_num)
        if tkey in thm_seen:
            continue
        hw = p.width_mm * 0.5 + 0.35
        hh = p.height_mm * 0.5 + 0.35
        if not any(abs(vx - p.x_mm) <= hw and abs(vy - p.y_mm) <= hh for vx, vy in gnd_vias):
            thm_seen.add(tkey)
            findings.append({
                "rule_id": "THM-01",
                "severity": "P1",
                "category": "power",
                "net": p.net,
                "target": f"{p.designator}.{p.pad_num or 'EP'}",
                "message": f"散热焊盘 {p.designator}.{p.pad_num or 'EP'}（{p.width_mm:.1f}×{p.height_mm:.1f} mm）未打接地散热过孔，芯片带载发热易过温或回流阻抗偏大",
                "advisory": True,
                "location": {"x_mm": round(p.x_mm, 3), "y_mm": round(p.y_mm, 3), "layer_id": p.layer_id},
            })

    # 7.12 PWR-02: LDO / DC-DC 稳压器受控输出电源轨完全缺失对地滤波电容（P0 致命；输入轨交由 PWR-01 评估避免重复）
    pwr02_seen: Set[Tuple[str, str]] = set()
    for comp in project.components:
        if comp.role != "regulator":
            continue
        rnets = sorted(n for n in comp_nets.get(comp.designator, set()) if is_power_net(n))
        if len(rnets) < 2:
            continue
        vmap = [(n, infer_nominal_voltage(n)) for n in rnets]
        known_vs = [v for _, v in vmap if v is not None]
        max_v = max(known_vs) if known_vs else None
        out_rails = (
            [n for n, v in vmap if v is not None and v < max_v - 0.1]
            if max_v is not None
            else [n for n in rnets if not re.match(r"^(?:VBUS|VIN|VBAT|VSYS)(?:[_-]|$)", n, re.IGNORECASE)]
        )
        for pn in out_rails:
            pkey = (comp.designator, pn)
            if pkey in pwr02_seen:
                continue
            has_cap = any(
                pn in comp_nets.get(cp.designator, set()) and any(is_gnd_net(g) for g in comp_nets.get(cp.designator, set()))
                for cp in capacitors_all
            )
            if not has_cap:
                pwr02_seen.add(pkey)
                findings.append({
                    "rule_id": "PWR-02",
                    "severity": "P0",
                    "category": "power",
                    "net": pn,
                    "target": f"{comp.display_label()} ({pn})",
                    "message": f"稳压器 {comp.display_label()} 输出轨 {pn} 完全缺失对地滤波电容，上电易自激震荡或过冲烧芯片，请就近补加 10µF+100nF 滤波电容",
                    "advisory": False,
                    "location": {"x_mm": round(comp.x_mm, 3), "y_mm": round(comp.y_mm, 3), "layer_id": comp.layer_id},
                })

    # 7.13 PWR-03: 有极性电容（铝电解/钽电容）正负极疑似反接（P0 致命，自动排除负压轨）
    for comp in capacitors_all:
        meta = f"{comp.footprint_name} {comp.part_number} {comp.value} {' '.join(comp.tags)}"
        if not _POL_CAP_RE.search(meta):
            continue
        cpads = pads_by_des.get(comp.designator, [])
        if len(cpads) != 2:
            continue
        pos_p = next((p for p in cpads if _POS_PIN_RE.match((p.pad_num or "").strip())), None)
        neg_p = next((p for p in cpads if _NEG_PIN_RE.match((p.pad_num or "").strip())), None)
        if pos_p and neg_p and is_gnd_net(pos_p.net) and is_power_net(neg_p.net) and not _NEG_RAIL_RE.search(neg_p.net):
            findings.append({
                "rule_id": "PWR-03",
                "severity": "P0",
                "category": "power",
                "net": f"{neg_p.net}/{pos_p.net}",
                "target": comp.display_label(),
                "message": f"极性电容 {comp.display_label()} 正负极疑似反接（+接 {pos_p.net}，-接 {neg_p.net}），上电极易发热鼓包甚至炸裂",
                "advisory": False,
                "location": {"x_mm": round(comp.x_mm, 3), "y_mm": round(comp.y_mm, 3), "layer_id": comp.layer_id},
            })

    # 7.14 DFM-03 & JLC-01: 脆性 MLCC 距板边过近 + 100×100 mm 免费券红线
    if project.outline:
        ox0, oy0, ox1, oy1 = (
            project.outline.min_x_mm,
            project.outline.min_y_mm,
            project.outline.max_x_mm,
            project.outline.max_y_mm,
        )
        bw, bh = ox1 - ox0, oy1 - oy0
        if bw >= 15.0 and bh >= 15.0:
            mlcc_edge_hits: List[Tuple[float, Component]] = []
            for comp in capacitors_all:
                m_fp = _MLCC_FP_RE.search(comp.footprint_name or "")
                if not m_fp:
                    continue
                thresh = 0.35 if m_fp.group(1) == "0402" else 0.45
                worst_clr = float("inf")
                for p in pads_by_des.get(comp.designator, []):
                    if p.hole_mm > 0 or p.layer_id == 12:
                        continue
                    hw, hh = (p.width_mm or 0.5) * 0.5, (p.height_mm or 0.5) * 0.5
                    clr = min((p.x_mm - hw) - ox0, ox1 - (p.x_mm + hw), (p.y_mm - hh) - oy0, oy1 - (p.y_mm + hh))
                    if clr >= -0.25 and clr < worst_clr:
                        worst_clr = clr
                if worst_clr < thresh:
                    mlcc_edge_hits.append((max(0.0, round(worst_clr, 2)), comp))
            mlcc_edge_hits.sort(key=lambda x: x[0])
            if mlcc_edge_hits:
                c0_clr, c0 = mlcc_edge_hits[0]
                names = "、".join(f"{c.designator}({clr}mm)" for clr, c in mlcc_edge_hits[:4])
                findings.append({
                    "rule_id": "DFM-03",
                    "severity": "P1",
                    "category": "dfm",
                    "net": "",
                    "target": names,
                    "message": f"{len(mlcc_edge_hits)} 颗 MLCC 陶瓷电容距板边过近（最近 {c0.designator} 仅 {c0_clr} mm），V-Cut 分板/拧壳易内裂短路，建议内移 ≥ 0.6 mm",
                    "advisory": True,
                    "location": {"x_mm": round(c0.x_mm, 3), "y_mm": round(c0.y_mm, 3), "layer_id": c0.layer_id},
                })
        if bw > 100.2 or bh > 100.2:
            over_max = round(max(bw - 100.0, bh - 100.0), 2)
            near_free = bw <= 120.0 and bh <= 120.0
            findings.append({
                "rule_id": "JLC-01",
                "severity": "INFO",
                "category": "dfm",
                "net": "",
                "target": f"{bw:.1f}×{bh:.1f} mm",
                "message": (
                    f"板框 {bw:.1f}×{bh:.1f} mm 仅超嘉立创 100×100 mm 免费券上限 {over_max} mm，略缩边框即可享免费打样"
                    if near_free
                    else f"板框尺寸 {bw:.1f}×{bh:.1f} mm（超出 100×100 mm 免费券上限，下单按面积计费）"
                ),
                "advisory": True,
            })

    # 7.15 JLC-02 / JLC-03: 嘉立创经济工艺过孔尺寸与最小线宽门槛
    has_inner_cu = any(15 <= t.layer_id <= 46 for t in project.traces) or any(15 <= r.layer_id <= 46 for r in project.copper_regions)
    est_layers = max(2, len(project.stackup_order) if len(project.stackup_order) >= 4 else (4 if has_inner_cu else 2))
    jlc_min_drill = 0.19 if est_layers >= 4 else 0.29
    jlc_min_dia = 0.34 if est_layers >= 4 else 0.44
    bad_vias = [v for v in project.vias if (0 < v.hole_mm < jlc_min_drill) or (0 < v.diameter_mm < jlc_min_dia)]
    if bad_vias:
        v0 = bad_vias[0]
        min_hd = min((v.hole_mm for v in bad_vias if v.hole_mm > 0), default=0.0)
        min_d = min((v.diameter_mm for v in bad_vias if v.diameter_mm > 0), default=0.0)
        findings.append({
            "rule_id": "JLC-02",
            "severity": "P1",
            "category": "dfm",
            "net": v0.net,
            "target": f"{len(bad_vias)} 颗过孔",
            "message": f"{len(bad_vias)} 颗过孔低于嘉立创 {est_layers} 层经济工艺门槛（最小 {min_hd:.2f}/{min_d:.2f} mm），易触发特种工艺加价",
            "advisory": True,
            "location": {"x_mm": round(v0.x_mm, 3), "y_mm": round(v0.y_mm, 3), "layer_id": 12},
        })
    jlc_min_trace = 0.088 if est_layers >= 4 else 0.124
    thin_jlc_lines = [t for t in project.traces if not t.is_arc and 0 < t.width_mm < jlc_min_trace]
    if thin_jlc_lines:
        t0 = thin_jlc_lines[0]
        min_w = min(t.width_mm for t in thin_jlc_lines)
        findings.append({
            "rule_id": "JLC-03",
            "severity": "P1",
            "category": "dfm",
            "net": t0.net,
            "target": f"{len(thin_jlc_lines)} 段细线",
            "message": f"{len(thin_jlc_lines)} 段走线细于嘉立创 {est_layers} 层经济工艺最小线宽（最细 {min_w:.3f} mm），易失去免费/经济价并增加断线风险",
            "advisory": True,
            "location": {"x_mm": round((t0.start_mm[0] + t0.end_mm[0]) / 2, 3), "y_mm": round((t0.start_mm[1] + t0.end_mm[1]) / 2, 3), "layer_id": t0.layer_id},
        })

    # 8. DFT-01: 关键电源轨专用测试点覆盖率统计（信息级提示）
    rails_without_tp = [r["net"] for r in power_tree["power_rails"] if not r["dedicated_testpoints"]]

    # 9. HS-01 ~ HS-08: 高速 SI/EMI/PI 与 AI 画板盲区几何审计
    hs_summary: Dict[str, Any] = {}
    if include_highspeed:
        hs_findings, hs_summary = run_highspeed_audit(project, power_tree, diff_pairs)
        findings.extend(hs_findings)

    uart_nets = sorted(
        n for n in all_nets
        if _UART_RE.search(n) and not _CAN_LOGIC_RE.search(n) and not _DIFF_OR_HS_RE.search(n)
    )
    spi_nets = sorted(n for n in all_nets if _SPI_RE.search(n))
    crystals = [c.display_label() for c in project.components if c.role == "crystal"]

    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    p1_count = sum(1 for f in findings if f["severity"] == "P1")
    all_diff_labels = [f"{p['protocol']}:{p['net_p']}/{p['net_n']}" for p in diff_pairs] + hs_summary.get("extended_diff_pairs", [])

    return {
        "project": project.summary(),
        "power_tree": power_tree,
        "interfaces_detected": {
            "diff_pairs": all_diff_labels,
            "i2c": i2c_nets,
            "spi": spi_nets,
            "uart": uart_nets,
            "usb_cc": cc_nets,
            "crystals": crystals,
        },
        "dft_coverage": {
            "power_rail_count": len(power_tree["power_rails"]),
            "power_rails_with_tp": len(power_tree["power_rails"]) - len(rails_without_tp),
            "rails_missing_dedicated_tp": rails_without_tp,
            "single_pad_named_nets": single_pad_named_nets[:8],
        },
        "highspeed": hs_summary,
        "summary": {
            "total_findings": len(findings),
            "p0_blocking": p0_count,
            "p1_review": p1_count,
            "hs_findings": hs_summary.get("reported_findings", 0),
            "passed_no_p0": p0_count == 0,
        },
        "findings": findings,
    }
