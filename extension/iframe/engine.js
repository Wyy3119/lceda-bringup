(function (root) {
  'use strict';

  const MIL_TO_MM = 0.0254;
  const VERSION = '0.28.0';

  const RE_GND = /(^|[_+\-])(GND|PGND|AGND|DGND|VSS|GNDA|GNDD|COM)\d*($|[_+\-])/i;
  const RE_POWER = /(^|[_+\-])(VBUS|VIN|VSYS|VBAT|VCC|VDD|VDDIO|VDDA|DVDD|AVDD|3V3|3\.3V|V3P3|5V|V5|12V|24V|1V8|2V5|2V8|1V2)\w*$/i;
  const RE_NON_PWR_PREFIX = /^(ADC|SENS|LEVEL|DET|SIG|MEAS|MON|MONITOR|CTRL|PWM|LED|BTN|KEY|FB|EN|PG|PWRGD|PGOOD|SENSE|OVP|UVP|OCP|COMP|SS|SW|LX|BST|SYNC|MODE|VREF|REF|ISET|VSET|ALERT|FAULT)_/i;
  const RE_NON_PWR_SUFFIX = /[_-](EN|FB|PG|PGD|PWRGD|PGOOD|OVERRIDE|OK|SENSE|SENS|MONITOR|MON|SEL|CTL|CTRL|DET|STAT|ALERT|FAULT|LX|BST|COMP|SS|LIM|ISEN|VSEN|REF|ADJ|TRIM|DRV|GATE|PWM|INT|IRQ|RST|RESET|DIS|SHDN|ON|OFF|FLAG|P|N)\d*$/i;
  const RE_DOMAIN_SIGNAL = /(^|[_-])(I2C\d*|IIC\d*|SDA|SCL|SPI\d*|MOSI|MISO|SCK|SCLK|UART\d*|USART\d*|TXD?|RXD?|GPO|GPIO\d*|INT\d*|IRQ\d*|SYNC|TRIG|ACK|READY|BUSY|CS\d*|NSS|RST|NRST|RESET|PWM|LED|BUZZ|KEY|BTN|SWDIO|SWCLK|JTAG|CAN|LIN|ADC|SENS|STAT|CTRL|CTL|FLAG|DET|MONITOR|DMA|DIR|STEP)[_-](?:1V2|1V8|2V5|2V8|3V3|3\.3V|V3P3|5V|V5|12V|24V)$/i;
  const RE_I2C = /(^|[_-])(I2C\d*_|IIC\d*_)?(SDA|SCL)\d*($|[_-])/i;
  const RE_CAN_LOGIC = /(^|[_-])(FD)?CAN\d*[_-]?(TXD?|RXD?)\d*($|[_-])/i;
  const RE_USB_CC = /(^|[_-])(USB|TYPEC|USBC)?[_-]?(CC[12])$/i;
  const RE_BOOT = /(^|[_-])(BOOT\d*|STRAPPING)\d*$/i;
  const RE_NON_MCU_BOOT = /(BUCK|BOOST|DCDC|SW|DRV|GATE|BST|PWR|TPS|MP\d|XL\d|LM\d|SY\d)[_-]?BOOT/i;
  const RE_MAIN_PWR = /^[+-]?(VBUS|5V|V5|12V|24V|VBAT|VSYS|VIN)(?:[_-](?:IN|MAIN|RAW|FUSED|EXT))?$/i;
  const RE_CLK = /(^|[_-])(CLK|SCLK|SCK|MCLK|BCLK|LRCLK|PCLK|XTAL|OSC|HSE|LSE|REFCLK|DQS|CK)([_-]|\d|$)/i;
  const RE_HS_HINT = /(^|[_-])(DDI|HDMI|PCIE|EXP_|SATA|LAN\d*|ETH\d*|RGMII|SGMII|MIPI|LVDS|CSI|DSI|USB\d*_(?:TX|RX|DP|DM|D[+-])|DDR|DQ\d+|DQS|CLK|SCLK|SCK|XTAL|OSC|QSPI|SDIO|SPI\d*_(?:MOSI|MISO|IO\d))/i;

  function isGndNet(n) {
    return !!(n && RE_GND.test(n));
  }

  function isPowerNet(n) {
    if (!n || isGndNet(n) || RE_NON_PWR_PREFIX.test(n) || RE_NON_PWR_SUFFIX.test(n) || RE_DOMAIN_SIGNAL.test(n)) return false;
    return RE_POWER.test(n);
  }

  function inferRole(comp) {
    const des = String(comp.designator || '').toUpperCase();
    const name = String(comp.name || '');
    const mpn = String(comp.mpn || '');
    const fp = String(comp.footprint || '');
    const tags = String(comp.tags || '');
    const blob = [name, mpn, fp, tags].join(' ').toUpperCase();

    if (/^(TP|TEST|P)\d*/.test(des) && /TP|TEST/.test(des + ' ' + blob)) return 'testpoint';
    if (/^(U|IC)\d+/.test(des)) {
      if (/AMS1117|LM1117|ME6211|RT9013|XC6206|SY8089|MP1584|TPS\d+|LM2596|XL4015|LDO|BUCK|BOOST|REGULATOR|稳压|电源芯片/.test(blob)) return 'regulator';
      return 'ic';
    }
    if (/^Q\d+/.test(des)) return 'transistor';
    if (/^D\d+/.test(des)) return 'diode';
    if (/^L\d+|^FB\d+/.test(des)) return 'inductor';
    if (/^F\d+/.test(des)) return 'protection';
    if (/^(X|Y|OSC)\d+/.test(des)) return 'crystal';
    if (/^(J|P|CN|CON|USB)\d+/.test(des)) return 'connector';
    if (/^(R|PR|RN|MR)\d+/.test(des)) return 'resistor';
    if (/^(C|PC|EC|MC)\d+/.test(des)) return 'capacitor';
    if (/RESISTOR|电阻|CHIP RES/.test(tags.toUpperCase())) return 'resistor';
    if (/CAPACITOR|电容|MLCC/.test(tags.toUpperCase())) return 'capacitor';
    if (/INDUCTOR|FERRITE|电感|磁珠/.test(tags.toUpperCase())) return 'inductor';
    if (/^RC\d{4}[A-Z]{1,2}/.test(mpn.toUpperCase())) return 'resistor';
    return 'other';
  }

  function decodeOhm(raw) {
    if (raw == null) return null;
    const s = String(raw).trim().toUpperCase().replace(/\s+/g, '').replace(/([KMR])(?:Ω|OHMS?)/g, '$1').replace(/OHMS?|Ω/g, '');
    if (!s) return null;
    // Direct numeric with unit
    let m = s.match(/^(\d+(?:\.\d+)?)(K|M|R)?$/);
    if (m) {
      const val = parseFloat(m[1]);
      if (m[2] === 'K') return val * 1000;
      if (m[2] === 'M') return val * 1e6;
      return val;
    }
    // 5K1 / 4R7 / 5R1 style
    m = s.match(/^(\d+)(K|M|R)(\d+)$/);
    if (m) {
      const num = parseFloat(m[1] + '.' + m[3]);
      if (m[2] === 'K') return num * 1000;
      if (m[2] === 'M') return num * 1e6;
      return num;
    }
    // Uni-Royal 0603WAF5101T5E / Yageo RC0603FR-075K1L / 0402WGF4701TCE
    m = s.match(/(?:WAF|WGF|WJF|WFF)(\d{3})(\d)[A-Z]/);
    if (m) {
      return parseInt(m[1], 10) * Math.pow(10, parseInt(m[2], 10));
    }
    m = s.match(/(?:RC|AC|CR)\d{4}[A-Z]{2}-?\d{2}(\d+)(R|K|M)(\d*)/);
    if (m) {
      const base = parseFloat(m[1] + (m[3] ? '.' + m[3] : ''));
      if (m[2] === 'K') return base * 1000;
      if (m[2] === 'M') return base * 1e6;
      return base;
    }
    m = s.match(/RMC\d{4}(\d+(?:\.\d+)?)(K|M|R)/);
    if (m) {
      const base = parseFloat(m[1]);
      if (m[2] === 'K') return base * 1000;
      if (m[2] === 'M') return base * 1e6;
      return base;
    }
    // Bare 3/4 digit EIA value like 472 / 5101
    m = s.match(/^(\d{2,3})(\d)$/);
    if (m && s.length <= 4) {
      return parseInt(m[1], 10) * Math.pow(10, parseInt(m[2], 10));
    }
    return null;
  }

  function decodeCompOhm(comp) {
    for (const field of [comp.value, comp.name, comp.mpn]) {
      const v = decodeOhm(field);
      if (v != null && isFinite(v) && v >= 0 && v <= 1e8) return v;
    }
    return null;
  }

  function dist(x1, y1, x2, y2) {
    return Math.hypot(x2 - x1, y2 - y1);
  }

  function pointToSegDist(px, py, s) {
    const dx = s.x2 - s.x1;
    const dy = s.y2 - s.y1;
    const l2 = dx * dx + dy * dy;
    if (l2 < 1e-12) return Math.hypot(px - s.x1, py - s.y1);
    const t = Math.max(0, Math.min(1, ((px - s.x1) * dx + (py - s.y1) * dy) / l2));
    return Math.hypot(px - (s.x1 + t * dx), py - (s.y1 + t * dy));
  }

  function pointInRing(px, py, ring) {
    if (!ring || ring.length < 3) return false;
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0], yi = ring[i][1];
      const xj = ring[j][0], yj = ring[j][1];
      const inter = ((yi > py) !== (yj > py)) && (px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-15) + xi);
      if (inter) inside = !inside;
    }
    return inside;
  }

  function pointInRegion(px, py, reg) {
    if (!reg.rings || !reg.rings.length) return false;
    const b = reg.bbox;
    if (px < b[0] || px > b[2] || py < b[1] || py > b[3]) return false;
    if (!pointInRing(px, py, reg.rings[0])) return false;
    for (let i = 1; i < reg.rings.length; i++) {
      if (pointInRing(px, py, reg.rings[i])) return false;
    }
    return true;
  }

  function ringAreaMm2(ring) {
    if (!ring || ring.length < 3) return 0;
    let sum = 0;
    for (let i = 0; i < ring.length; i++) {
      const j = (i + 1) % ring.length;
      sum += ring[i][0] * ring[j][1] - ring[j][0] * ring[i][1];
    }
    return Math.abs(sum) * 0.5;
  }

  function regionAreaMm2(reg) {
    if (!reg || !reg.rings || !reg.rings.length) return 0;
    let a = ringAreaMm2(reg.rings[0]);
    for (let i = 1; i < reg.rings.length; i++) a -= ringAreaMm2(reg.rings[i]);
    return Math.max(0, a);
  }

  function pointToRingEdgeDist(px, py, ring) {
    let best = Infinity;
    for (let i = 0; i < ring.length; i++) {
      const j = (i + 1) % ring.length;
      const d = pointToSegDist(px, py, { x1: ring[i][0], y1: ring[i][1], x2: ring[j][0], y2: ring[j][1] });
      if (d < best) best = d;
    }
    return best;
  }

  function isGndElementConnectedToRegion(px, py, reg, maxRimMm) {
    if (!reg || !reg.rings || !reg.rings.length) return false;
    const b = reg.bbox;
    const tol = maxRimMm == null ? 0.50 : maxRimMm;
    if (px < b[0] - tol || px > b[2] + tol || py < b[1] - tol || py > b[3] + tol) return false;
    if (pointInRegion(px, py, reg)) return true;
    // EasyEDA 铺铜会为同网过孔/十字花热焊盘挖出小圆形/八角隔离孔；若 GND 孔/焊盘中心落在该小孔内，仍视为与该铜皮连通！
    if (pointInRing(px, py, reg.rings[0])) {
      for (let i = 1; i < reg.rings.length; i++) {
        const h = reg.rings[i];
        if (!pointInRing(px, py, h)) continue;
        const hb = ringBbox(h);
        if ((hb[2] - hb[0]) <= 2.4 && (hb[3] - hb[1]) <= 2.4) return true;
      }
      if (pointToRingEdgeDist(px, py, reg.rings[0]) <= tol) return true;
    }
    return false;
  }

  function ringBbox(ring) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < ring.length; i++) {
      const x = ring[i][0], y = ring[i][1];
      if (x < x0) x0 = x;
      if (y < y0) y0 = y;
      if (x > x1) x1 = x;
      if (y > y1) y1 = y;
    }
    return [x0, y0, x1, y1];
  }

  function parsePolygonToRing(src, scaleToMm) {
    const scale = scaleToMm || MIL_TO_MM;
    if (!Array.isArray(src) || src.length < 4) return [];
    const pts = [];
    let i = 0;
    let cx = 0, cy = 0;
    if (typeof src[0] === 'number' && typeof src[1] === 'number') {
      cx = src[0];
      cy = src[1];
      pts.push([cx * scale, cy * scale]);
      i = 2;
    }
    while (i < src.length) {
      const tok = src[i];
      if (tok === 'L' || tok === 'M') {
        i++;
        while (i + 1 < src.length && typeof src[i] === 'number' && typeof src[i + 1] === 'number') {
          cx = src[i];
          cy = src[i + 1];
          pts.push([cx * scale, cy * scale]);
          i += 2;
        }
      } else if (tok === 'ARC') {
        // ARC angle ex ey
        if (i + 3 < src.length && typeof src[i + 1] === 'number') {
          const ex = src[i + 2], ey = src[i + 3];
          pts.push([ex * scale, ey * scale]);
          cx = ex;
          cy = ey;
          i += 4;
        } else {
          i++;
        }
      } else if (tok === 'R') {
        // R x y w h [rot]
        if (i + 4 < src.length) {
          const rx = src[i + 1], ry = src[i + 2], rw = src[i + 3], rh = src[i + 4];
          pts.push([rx * scale, ry * scale], [(rx + rw) * scale, ry * scale], [(rx + rw) * scale, (ry - rh) * scale], [rx * scale, (ry - rh) * scale]);
          i += (i + 5 < src.length && typeof src[i + 5] === 'number') ? 6 : 5;
        } else {
          i++;
        }
      } else if (tok === 'CIRCLE') {
        if (i + 3 < src.length) {
          const ccx = src[i + 1], ccy = src[i + 2], cr = Math.abs(src[i + 3]);
          for (let k = 0; k < 24; k++) {
            const ang = (Math.PI * 2 * k) / 24;
            pts.push([(ccx + Math.cos(ang) * cr) * scale, (ccy + Math.sin(ang) * cr) * scale]);
          }
          i += 4;
        } else {
          i++;
        }
      } else if (typeof tok === 'number' && i + 1 < src.length && typeof src[i + 1] === 'number') {
        cx = tok;
        cy = src[i + 1];
        pts.push([cx * scale, cy * scale]);
        i += 2;
      } else {
        i++;
      }
    }
    return pts;
  }

  function findDiffPairs(allNets) {
    const upper = new Map();
    for (const n of allNets) if (n) upper.set(n.toUpperCase(), n);
    const seen = new Set();
    const pairs = [];
    const add = (proto, p, cands, extended) => {
      for (const c of cands) {
        const real = upper.get(c.toUpperCase());
        if (real && real !== p) {
          const key = [p, real].sort().join('\0');
          if (!seen.has(key)) {
            seen.add(key);
            pairs.push({ protocol: proto, netP: p, netN: real, extended: !!extended });
          }
          return true;
        }
      }
      return false;
    };
    const sorted = Array.from(allNets).sort();
    for (const n of sorted) {
      if (!n || RE_CAN_LOGIC.test(n) || isGndNet(n)) continue;
      let m = n.match(/^(.*USB.*?)D([_-]?)P(\d*)$/i);
      if (m) { add('USB', n, [m[1] + 'D' + m[2] + 'M' + m[3], m[1] + 'D' + m[2] + 'N' + m[3]], false); continue; }
      m = n.match(/^D([_-]?)P(\d*)$/i);
      if (m) { add('USB', n, ['D' + m[1] + 'M' + m[2], 'D' + m[1] + 'N' + m[2]], false); continue; }
      m = n.match(/^(.*USB.*?)D\+(\d*)$/i);
      if (m) { add('USB', n, [m[1] + 'D-' + m[2]], false); continue; }
      m = n.match(/^D\+(\d*)$/i);
      if (m) { add('USB', n, ['D-' + m[1]], false); continue; }
      m = n.match(/^(.*CAN\d*[_-]?)H(\d*)$/i);
      if (m) { add('CAN', n, [m[1] + 'L' + m[2]], false); continue; }
      m = n.match(/^(.*(?:RS)?485\d*[_-]?)A(\d*)$/i);
      if (m) { add('RS485', n, [m[1] + 'B' + m[2]], false); continue; }
    }
    const extPatterns = [
      ['PCIE', /^(.*?(?:PCIE|EXP_).*?)(?:_|\b)(DP|P)$/i, (m) => [m[1] + '_' + (m[2].toUpperCase() === 'DP' ? 'DN' : 'N')]],
      ['VIDEO', /^(.*?(?:DDI|HDMI|DP\d|TMDS).*?)_(DP|P)$/i, (m) => [m[1] + '_' + (m[2].toUpperCase() === 'DP' ? 'DN' : 'N')]],
      ['SATA', /^(.*?SATA.*?)_(DP|P)$/i, (m) => [m[1] + '_' + (m[2].toUpperCase() === 'DP' ? 'DN' : 'N')]],
      ['LAN', /^(.*?(?:LAN|ETH|RGMII|SGMII).*?)(?:([_-])(DP|P)|\+)$/i, (m) => [m[3] ? (m[1] + m[2] + (m[3].toUpperCase() === 'DP' ? 'DN' : 'N')) : (m[1] + '-')]],
      ['MIPI', /^(.*?(?:MIPI|CSI|DSI|LVDS).*?)(?:([_-])(DP|P)|\+)$/i, (m) => [m[3] ? (m[1] + m[2] + (m[3].toUpperCase() === 'DP' ? 'DN' : 'N')) : (m[1] + '-')]],
      ['DDR', /^(.*?(?:DQS|DDR.*CK|CK).*?)(?:([_-])(P)|\+)$/i, (m) => [m[3] ? (m[1] + m[2] + 'N') : (m[1] + '-')]],
    ];
    for (const n of sorted) {
      if (!n || isGndNet(n) || /^(\+V|-V|VCC|VDD)/i.test(n)) continue;
      for (const [proto, pat, mk] of extPatterns) {
        const m = n.match(pat);
        if (m && add(proto, n, mk(m), true)) break;
      }
    }
    return pairs;
  }

  function flattenArc(pid, net, layer, x1, y1, x2, y2, arcAngleDeg, widthMm) {
    if (!arcAngleDeg || Math.abs(arcAngleDeg) < 1e-3) {
      return [{ id: pid, net, layer, x1, y1, x2, y2, w: widthMm, isArc: true }];
    }
    const dx = x2 - x1, dy = y2 - y1;
    const chord = Math.hypot(dx, dy);
    if (chord < 1e-6) return [];
    const angRad = (arcAngleDeg * Math.PI) / 180;
    const half = Math.abs(angRad) / 2;
    const sinH = Math.sin(half);
    if (sinH < 1e-6) return [{ id: pid, net, layer, x1, y1, x2, y2, w: widthMm, isArc: true }];
    const radius = chord / (2 * sinH);
    const distMid = radius * Math.cos(half);
    const sign = angRad > 0 ? 1 : -1;
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    const nx = (-dy / chord) * sign, ny = (dx / chord) * sign;
    const cx = mx + nx * distMid, cy = my + ny * distMid;
    const startA = Math.atan2(y1 - cy, x1 - cx);
    const steps = Math.max(4, Math.min(20, Math.ceil(Math.abs(arcAngleDeg) / 15)));
    const out = [];
    let px = x1, py = y1;
    for (let k = 1; k <= steps; k++) {
      const a = startA + (angRad * k) / steps;
      const qx = cx + Math.cos(a) * radius;
      const qy = cy + Math.sin(a) * radius;
      out.push({ id: pid, net, layer, x1: px, y1: py, x2: qx, y2: qy, w: widthMm, isArc: true });
      px = qx;
      py = qy;
    }
    return out;
  }

  function buildAuditResult(board) {
    const t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
    const comps = board.components || [];
    let pads = board.pads || [];
    let traces = board.traces || [];
    let vias = board.vias || [];
    let regions = board.copperRegions || [];
    const keepouts = board.keepouts || [];
    const outlineBbox = board.outlineBbox || null;
    const stackupOrder = board.stackupOrder || [];
    const drc = board.drc || { executed: false, count: null, violations: [] };

    // 兼容 EasyEDA Pro V4.1.140+ 中 PAD_NET 保留混合大小写而 LINE/VIA 存全大写的情况（仅在存在大小写冲突时归一化，零副作用）
    const canonNetMap = new Map();
    let hasCaseMismatch = false;
    const regNet = (n) => {
      if (!n) return;
      const u = n.toUpperCase();
      const prev = canonNetMap.get(u);
      if (prev === undefined) canonNetMap.set(u, n);
      else if (prev !== n) hasCaseMismatch = true;
    };
    for (const p of pads) regNet(p.net);
    for (const tr of traces) regNet(tr.net);
    for (const v of vias) regNet(v.net);
    for (const rg of regions) regNet(rg.net);
    if (hasCaseMismatch) {
      const cn = (n) => (n ? (canonNetMap.get(n.toUpperCase()) || n) : n);
      pads = pads.map((p) => (p.net && cn(p.net) !== p.net ? Object.assign({}, p, { net: cn(p.net) }) : p));
      traces = traces.map((tr) => (tr.net && cn(tr.net) !== tr.net ? Object.assign({}, tr, { net: cn(tr.net) }) : tr));
      vias = vias.map((v) => (v.net && cn(v.net) !== v.net ? Object.assign({}, v, { net: cn(v.net) }) : v));
      regions = regions.map((rg) => (rg.net && cn(rg.net) !== rg.net ? Object.assign({}, rg, { net: cn(rg.net) }) : rg));
    }

    const compById = new Map();
    const compByDes = new Map();
    for (const c of comps) {
      c.role = c.role || inferRole(c);
      c.ohm = (c.ohm !== undefined) ? c.ohm : decodeCompOhm(c);
      if (c.id) compById.set(c.id, c);
      if (c.designator) compByDes.set(c.designator, c);
    }

    const allNets = new Set();
    const compNets = new Map();
    const padsByNet = new Map();
    const padsByDes = new Map();
    for (const p of pads) {
      if (p.net) {
        allNets.add(p.net);
        if (!padsByNet.has(p.net)) padsByNet.set(p.net, []);
        padsByNet.get(p.net).push(p);
      }
      if (p.designator) {
        if (!padsByDes.has(p.designator)) padsByDes.set(p.designator, []);
        padsByDes.get(p.designator).push(p);
        if (p.net) {
          if (!compNets.has(p.designator)) compNets.set(p.designator, new Set());
          compNets.get(p.designator).add(p.net);
        }
      }
    }

    const tracesByNet = new Map();
    const netLen = new Map();
    for (const tr of traces) {
      if (!tr.net) continue;
      allNets.add(tr.net);
      if (!tracesByNet.has(tr.net)) tracesByNet.set(tr.net, []);
      tracesByNet.get(tr.net).push(tr);
      netLen.set(tr.net, (netLen.get(tr.net) || 0) + dist(tr.x1, tr.y1, tr.x2, tr.y2));
    }

    const viasByNet = new Map();
    const gndVias = [];
    for (const v of vias) {
      if (v.net) {
        allNets.add(v.net);
        if (!viasByNet.has(v.net)) viasByNet.set(v.net, []);
        viasByNet.get(v.net).push(v);
        if (isGndNet(v.net)) gndVias.push(v);
      }
    }

    const powerNets = Array.from(allNets).filter(isPowerNet).sort();
    const resistors = [];
    const capacitors = [];
    for (const c of comps) {
      const ns = compNets.get(c.designator);
      if (!ns) continue;
      if (c.role === 'resistor') resistors.push({ comp: c, nets: ns });
      if (c.role === 'capacitor') capacitors.push({ comp: c, nets: ns });
    }

    const findings = [];
    const pushFinding = (f) => {
      findings.push({
        ruleId: f.ruleId,
        severity: f.severity, // P0 | P1 | INFO
        category: f.category, // interface | power | mcu | highspeed | dfm | dft
        title: f.title,
        target: f.target || '',
        nets: (f.nets || []).filter(Boolean),
        targetPids: Array.from(new Set((f.targetPids || []).filter(Boolean))).slice(0, 16),
        impact: f.impact,
        fix: f.fix,
        locationMm: f.locationMm || null,
        destMm: f.destMm || null,
        destLabel: f.destLabel || null,
        destLayer: f.destLayer || null,
        capId: f.capId || null,
        capDes: f.capDes || null,
        capSharedWith: f.capSharedWith || null,
        isHighSpeed: !!f.isHighSpeed,
      });
    };

    const pidsForNets = (nets, maxN) => {
      const out = [];
      for (const n of nets) {
        for (const p of (padsByNet.get(n) || []).slice(0, 6)) if (p.id) out.push(p.id);
        for (const t of (tracesByNet.get(n) || []).slice(0, 6)) if (t.id) out.push(t.id);
        if (out.length >= (maxN || 12)) break;
      }
      return out;
    };

    const pidsForDes = (desList) => {
      const out = [];
      for (const d of desList) {
        const c = compByDes.get(d);
        if (c && c.id) out.push(c.id);
      }
      return out;
    };

    const firstLocForNet = (net) => {
      const ps = padsByNet.get(net);
      if (ps && ps[0]) return [round2(ps[0].x), round2(ps[0].y)];
      const ts = tracesByNet.get(net);
      if (ts && ts[0]) return [round2(ts[0].x1), round2(ts[0].y1)];
      return null;
    };

    // 1. IF-04: USB Type-C CC1/CC2 独立 5.1kΩ 下拉（P0 致命坑）
    const ccNets = Array.from(allNets).filter((n) => RE_USB_CC.test(n)).sort();
    const ccResMap = new Map();
    for (const net of ccNets) {
      const pds = resistors.filter((r) => r.nets.has(net) && Array.from(r.nets).some(isGndNet));
      const pdIcs = comps.filter((c) => c.role === 'ic' && compNets.get(c.designator) && compNets.get(c.designator).has(net));
      ccResMap.set(net, new Set(pds.map((r) => r.comp.designator)));
      if (!pds.length && !pdIcs.length) {
        pushFinding({
          ruleId: 'IF-04',
          severity: 'P0',
          category: 'interface',
          title: `Type-C ${net} 缺少独立 5.1 kΩ 下拉电阻`,
          target: net,
          nets: [net],
          targetPids: pidsForNets([net], 8),
          locationMm: firstLocForNet(net),
          impact: '焊完插双头 C-to-C 线时充电头/电脑不会识别设备，VBUS 直接输出 0 V，板子完全不开机。',
          fix: `在 ${net} 与 GND 之间补加一颗独立 5.1 kΩ 电阻（禁止与另一路 CC 共用）。`,
        });
      }
      for (const r of pds) {
        if (r.comp.ohm != null && (r.comp.ohm < 4500 || r.comp.ohm > 5600)) {
          pushFinding({
            ruleId: 'IF-04',
            severity: 'P1',
            category: 'interface',
            title: `Type-C ${net} 下拉阻值偏离（${Math.round(r.comp.ohm)} Ω）`,
            target: r.comp.designator,
            nets: [net],
            targetPids: pidsForDes([r.comp.designator]),
            locationMm: [round2(r.comp.x), round2(r.comp.y)],
            impact: '部分 C-to-C 快充线/主机可能无法识别或误判供电能力。',
            fix: `将 ${r.comp.designator} 替换为标准 5.1 kΩ（1%）贴片电阻。`,
          });
        }
      }
    }
    if (ccNets.length >= 2) {
      const a = ccResMap.get(ccNets[0]) || new Set();
      const b = ccResMap.get(ccNets[1]) || new Set();
      const shared = Array.from(a).filter((d) => b.has(d));
      if (shared.length) {
        pushFinding({
          ruleId: 'IF-04',
          severity: 'P0',
          category: 'interface',
          title: `Type-C CC1/CC2 错误共用下拉电阻 ${shared.join(', ')}`,
          target: shared.join(', '),
          nets: [ccNets[0], ccNets[1]],
          targetPids: pidsForDes(shared).concat(pidsForNets([ccNets[0], ccNets[1]], 6)),
          locationMm: compByDes.get(shared[0]) ? [round2(compByDes.get(shared[0]).x), round2(compByDes.get(shared[0]).y)] : null,
          impact: '插带 E-Marker 芯片的双头 C-to-C 线时协议识别失败，直接输出 0 V！这是 AI 与新手最常踩的打样翻车坑。',
          fix: `拆掉共用电阻 ${shared.join(', ')}，改用两颗独立 5.1 kΩ 电阻分别将 ${ccNets[0]} 和 ${ccNets[1]} 拉到 GND。`,
        });
      }
    }

    // 2. PWR-01: 电源轨去耦电容缺失
    const railsWithoutTp = [];
    for (const pnet of powerNets) {
      const icList = [];
      const decCaps = [];
      let hasTp = false;
      for (const c of comps) {
        const ns = compNets.get(c.designator);
        if (!ns || !ns.has(pnet)) continue;
        if (c.role === 'capacitor' && Array.from(ns).some(isGndNet)) decCaps.push(c);
        else if (c.role === 'testpoint') hasTp = true;
        else if (c.role === 'ic' || c.role === 'regulator') icList.push(c);
      }
      if (!hasTp) railsWithoutTp.push(pnet);
      if (icList.length && !decCaps.length) {
        pushFinding({
          ruleId: 'PWR-01',
          severity: 'P1',
          category: 'power',
          title: `电源轨 ${pnet} 未检测到对地去耦电容`,
          target: icList.slice(0, 3).map((x) => x.designator).join(', '),
          nets: [pnet],
          targetPids: pidsForDes(icList.slice(0, 2).map((x) => x.designator)),
          locationMm: firstLocForNet(pnet),
          impact: '芯片瞬态抽流时电源电压跌落/纹波暴涨，轻则莫名复位、ADC 跳变，重则上电不稳定。',
          fix: `在 ${icList[0].designator} 的 ${pnet} 引脚就近补加 100 nF 瓷片电容到 GND。`,
        });
      }
    }

    // 3. IF-01 & HS-01: 差分对等长与换层过孔对称
    const diffPairs = findDiffPairs(allNets);
    for (const pair of diffPairs) {
      const lp = netLen.get(pair.netP) || 0;
      const ln = netLen.get(pair.netN) || 0;
      const vp = (viasByNet.get(pair.netP) || []).length;
      const vn = (viasByNet.get(pair.netN) || []).length;
      const skew = Math.abs(lp - ln);
      const limit = pair.extended ? 1.5 : (pair.protocol === 'USB' ? 2.0 : 5.0);
      if ((lp > 0 || ln > 0) && (skew > limit || vp !== vn)) {
        const reasons = [];
        if (skew > limit) reasons.push(`长度差 ${skew.toFixed(2)} mm > ${limit} mm`);
        if (vp !== vn) reasons.push(`过孔数不对称（${vp} vs ${vn}）`);
        pushFinding({
          ruleId: pair.extended ? 'HS-01' : 'IF-01',
          severity: 'P1',
          category: pair.extended ? 'highspeed' : 'interface',
          isHighSpeed: pair.extended,
          title: `${pair.protocol} 差分对 ${pair.netP}/${pair.netN} 不匹配`,
          target: `${pair.netP} / ${pair.netN}`,
          nets: [pair.netP, pair.netN],
          targetPids: pidsForNets([pair.netP, pair.netN], 10),
          locationMm: firstLocForNet(pair.netP),
          impact: '共模噪声抑制变差、时序偏移增大，高速通信容易误码、丢包甚至枚举/建链失败。',
          fix: `${reasons.join('；')}。补齐蛇形等长并让 P/N 同层换孔数量一致。`,
        });
      }
    }

    // 4. IF-02: I2C 上拉核验（兼容 ≤100 Ω 串联阻尼电阻一跳追踪）
    const i2cNets = Array.from(allNets).filter((n) => RE_I2C.test(n)).sort();
    for (const net of i2cNets) {
      const searchNets = new Set([net]);
      for (const r of resistors) {
        if (r.nets.has(net) && r.comp.ohm != null && r.comp.ohm > 0 && r.comp.ohm <= 100) {
          for (const x of r.nets) if (x !== net && !isPowerNet(x) && !isGndNet(x)) searchNets.add(x);
        }
      }
      const pups = resistors.filter((r) => {
        for (const sn of searchNets) {
          if (r.nets.has(sn) && Array.from(r.nets).some((x) => x !== sn && isPowerNet(x))) return true;
        }
        return false;
      });
      if (!pups.length) {
        pushFinding({
          ruleId: 'IF-02',
          severity: 'P1',
          category: 'interface',
          title: `I2C 网络 ${net} 缺少板载上拉电阻`,
          target: net,
          nets: [net],
          targetPids: pidsForNets([net], 8),
          locationMm: firstLocForNet(net),
          impact: 'I2C 是开漏总线，没上拉时高电平拉不上去，焊完屏幕/传感器永远读不到 ACK 或直接卡死。',
          fix: `在 ${net} 与 VCC/3V3 之间补加 4.7 kΩ 上拉电阻（确认外接模块未自带时必加）。`,
        });
      } else {
        for (const r of pups) {
          if (r.comp.ohm != null && (r.comp.ohm < 500 || r.comp.ohm > 50000)) {
            pushFinding({
              ruleId: 'IF-02',
              severity: 'P1',
              category: 'interface',
              title: `I2C 上拉 ${r.comp.designator} 阻值异常（${Math.round(r.comp.ohm)} Ω）`,
              target: r.comp.designator,
              nets: [net],
              targetPids: pidsForDes([r.comp.designator]),
              locationMm: [round2(r.comp.x), round2(r.comp.y)],
              impact: '阻值过大导致波形上升沿太慢通信超时，过小则拉低电流过大。',
              fix: `将 ${r.comp.designator} 改为常规 2.2 kΩ ~ 10 kΩ（常用 4.7 kΩ）。`,
            });
          }
        }
      }
    }

    // 5. IF-03: CAN / RS485 120Ω 终端电阻
    for (const pair of diffPairs) {
      if (pair.protocol !== 'CAN' && pair.protocol !== 'RS485') continue;
      const direct = resistors.filter((r) => r.nets.has(pair.netP) && r.nets.has(pair.netN));
      const pMids = new Set();
      const nMids = new Set();
      for (const r of resistors) {
        if (r.nets.has(pair.netP)) for (const x of r.nets) if (x !== pair.netP && !isGndNet(x) && !isPowerNet(x)) pMids.add(x);
        if (r.nets.has(pair.netN)) for (const x of r.nets) if (x !== pair.netN && !isGndNet(x) && !isPowerNet(x)) nMids.add(x);
      }
      const hasSplit = Array.from(pMids).some((m) => nMids.has(m) && capacitors.some((c) => c.nets.has(m) && Array.from(c.nets).some(isGndNet)));
      if (!direct.length && !hasSplit) {
        pushFinding({
          ruleId: 'IF-03',
          severity: 'P1',
          category: 'interface',
          title: `${pair.protocol} 总线缺少 120 Ω 终端电阻`,
          target: `${pair.netP} / ${pair.netN}`,
          nets: [pair.netP, pair.netN],
          targetPids: pidsForNets([pair.netP, pair.netN], 8),
          locationMm: firstLocForNet(pair.netP),
          impact: '作为总线末端节点时会产生严重信号反射，长线或高速波特率下丢帧、误码频繁。',
          fix: `在 ${pair.netP} 与 ${pair.netN} 间预留 120 Ω 端接焊盘（可选拨码/跳帽切换）。`,
        });
      }
    }

    // 6. MCU-01: BOOT0 / Strapping 引脚防悬空
    for (const net of Array.from(allNets).sort()) {
      if (!RE_BOOT.test(net) || RE_NON_MCU_BOOT.test(net)) continue;
      const hasBias = resistors.some((r) => r.nets.has(net));
      if (!hasBias) {
        pushFinding({
          ruleId: 'MCU-01',
          severity: 'P1',
          category: 'mcu',
          title: `MCU 启动脚 ${net} 悬空无偏置电阻`,
          target: net,
          nets: [net],
          targetPids: pidsForNets([net], 6),
          locationMm: firstLocForNet(net),
          impact: '悬空引脚受静电或干扰电平乱跳，板子上电后可能偶尔进不了主程序（手摸一下才正常）。',
          fix: `按芯片手册为 ${net} 增加 10 kΩ 上拉或下拉偏置电阻。`,
        });
      }
    }

    // 7. HS-02: 高速/时钟/差分换层缺回流地孔 (>2.5 mm)
    const diffNetSet = new Set();
    for (const dp of diffPairs) { diffNetSet.add(dp.netP); diffNetSet.add(dp.netN); }
    const hsNetSet = new Set();
    for (const n of allNets) {
      if (isPowerNet(n) || isGndNet(n)) continue;
      if (diffNetSet.has(n) || RE_CLK.test(n) || RE_HS_HINT.test(n)) hsNetSet.add(n);
    }
    const hsViaSeen = new Set();
    for (const v of vias) {
      if (!hsNetSet.has(v.net)) continue;
      const key = `${v.net}`;
      if (hsViaSeen.has(key)) continue;
      let best = Infinity;
      for (const gv of gndVias) {
        const d = dist(v.x, v.y, gv.x, gv.y);
        if (d < best) best = d;
      }
      if (!gndVias.length || best > 2.5) {
        hsViaSeen.add(key);
        const msg = gndVias.length ? `最近回流地孔距离 ${best.toFixed(2)} mm > 2.5 mm` : '全板未检测到 GND 缝合过孔';
        pushFinding({
          ruleId: 'HS-02',
          severity: 'P1',
          category: 'highspeed',
          isHighSpeed: true,
          title: `高速网络 ${v.net} 换层过孔缺近邻回流地孔`,
          target: `${v.net} 过孔`,
          nets: [v.net],
          targetPids: [v.id],
          locationMm: [round2(v.x), round2(v.y)],
          impact: `${msg}，高频返回电流被迫绕远路，EMI 辐射飙升且信号过冲/振铃严重。`,
          fix: `在 ${v.net} 换层过孔 1.0~1.5 mm 旁补打至少 1 颗 GND 回流地孔。`,
        });
      }
    }

    // 8. HS-03: 去耦电容到 IC 电源引脚物理距离 (>10.0 mm)
    const capHit = new Set();
    for (const c of comps) {
      if (c.role !== 'ic' && c.role !== 'regulator') continue;
      const icPads = (padsByDes.get(c.designator) || []).filter((p) => isPowerNet(p.net));
      for (const ip of icPads) {
        const matchingCaps = capacitors.filter((rc) => rc.nets.has(ip.net) && Array.from(rc.nets).some(isGndNet));
        if (!matchingCaps.length) continue;
        let minD = Infinity;
        let bestCap = null;
        for (const rc of matchingCaps) {
          const d = dist(ip.x, ip.y, rc.comp.x, rc.comp.y);
          if (d < minD) { minD = d; bestCap = rc.comp; }
        }
        if (bestCap && minD > 10.0 && !capHit.has(c.designator + ':' + ip.net)) {
          capHit.add(c.designator + ':' + ip.net);
          let capSharedWith = null;
          for (const oc of comps) {
            if (oc.designator === c.designator || (oc.role !== 'ic' && oc.role !== 'regulator')) continue;
            const oPads = (padsByDes.get(oc.designator) || []).filter((p) => p.net === ip.net);
            if (oPads.some((op) => dist(bestCap.x, bestCap.y, op.x, op.y) <= 6.0)) {
              capSharedWith = oc.designator;
              break;
            }
          }
          const fixTxt = capSharedWith
            ? `注意：${bestCap.designator} 正在就近服务 ${capSharedWith}，切勿拆走！请直接在 ${c.designator}.${ip.padNum}（${round2(ip.x)}, ${round2(ip.y)} mm）3 mm 以内新增一颗独立 100 nF 瓷片电容并短线打地孔。`
            : `把 ${bestCap.designator}（${round2(bestCap.x)}, ${round2(bestCap.y)} mm）拖近到 ${c.designator}.${ip.padNum}（${round2(ip.x)}, ${round2(ip.y)} mm）3 mm 以内并短线打地孔。`;
          pushFinding({
            ruleId: 'HS-03',
            severity: 'P1',
            category: 'highspeed',
            isHighSpeed: true,
            title: capSharedWith
              ? `${c.designator}.${ip.padNum} 缺少就近去耦电容（最近 ${bestCap.designator} 距 ${minD.toFixed(1)} mm，属 ${capSharedWith}）`
              : `去耦电容 ${bestCap.designator} 离 ${c.designator}.${ip.padNum} 过远（${minD.toFixed(1)} mm）`,
            target: `${c.designator}.${ip.padNum} ↔ ${bestCap.designator}`,
            nets: [ip.net],
            targetPids: [ip.id, c.id, bestCap.id],
            capId: bestCap.id,
            capDes: bestCap.designator,
            capSharedWith,
            locationMm: [round2(bestCap.x), round2(bestCap.y)],
            destMm: [round2(ip.x), round2(ip.y)],
            destLabel: `${c.designator}.${ip.padNum}`,
            destLayer: Number(ip.layer) || 1,
            impact: `电源脚附近未发现就近去耦电容（最近同网电容距此 ${minD.toFixed(1)} mm），走线寄生电感偏大，高频滤波能力大幅下降。`,
            fix: fixTxt,
          });
        }
      }
    }

    // 9. HS-04: 高速并行 3W 串扰风险（按层分桶扫全板，避免全局 600 条截断漏检）
    const hsTraces = traces.filter((t) => hsNetSet.has(t.net) && dist(t.x1, t.y1, t.x2, t.y2) >= 0.4);
    const hsByLayer = new Map();
    for (const t of hsTraces) {
      if (!hsByLayer.has(t.layer)) hsByLayer.set(t.layer, []);
      hsByLayer.get(t.layer).push(t);
    }
    const xtSeen = new Set();
    let xtCount = 0;
    for (const [, layerList] of hsByLayer.entries()) {
      const capCheck = Math.min(layerList.length, 1500);
      for (let i = 0; i < capCheck && xtCount < 25; i++) {
        const a = layerList[i];
        const alen = dist(a.x1, a.y1, a.x2, a.y2);
        const ux = (a.x2 - a.x1) / alen, uy = (a.y2 - a.y1) / alen;
        const nx = -uy, ny = ux;
        for (let j = i + 1; j < capCheck; j++) {
          const b = layerList[j];
          if (b.net === a.net) continue;
          // Skip intended diff pair partners
          let isPartner = false;
          for (const dp of diffPairs) {
            if ((dp.netP === a.net && dp.netN === b.net) || (dp.netP === b.net && dp.netN === a.net)) { isPartner = true; break; }
          }
          if (isPartner) continue;
          const pkey = [a.net, b.net].sort().join('\0');
          if (xtSeen.has(pkey)) continue;
          const blen = dist(b.x1, b.y1, b.x2, b.y2);
          const dot = Math.abs(((b.x2 - b.x1) * ux + (b.y2 - b.y1) * uy) / blen);
          if (dot < 0.90) continue;
          const t0 = (b.x1 - a.x1) * ux + (b.y1 - a.y1) * uy;
          const t1 = (b.x2 - a.x1) * ux + (b.y2 - a.y1) * uy;
          const overlap = Math.min(alen, Math.max(t0, t1)) - Math.max(0, Math.min(t0, t1));
          if (overlap < 3.0) continue;
          const d0 = Math.abs((b.x1 - a.x1) * nx + (b.y1 - a.y1) * ny);
          const d1 = Math.abs((b.x2 - a.x1) * nx + (b.y2 - a.y1) * ny);
          const gap = (d0 + d1) / 2;
          const req3w = 3.0 * Math.max(a.w, b.w, 0.12);
          if (gap < req3w && gap > 0.05) {
            xtSeen.add(pkey);
            xtCount++;
            pushFinding({
              ruleId: 'HS-04',
              severity: 'P1',
              category: 'highspeed',
              isHighSpeed: true,
              title: `高速线 ${a.net} ↔ ${b.net} 并行间距不足 3W`,
              target: `${a.net} / ${b.net}`,
              nets: [a.net, b.net],
              targetPids: [a.id, b.id],
              locationMm: [round2((a.x1 + a.x2) / 2), round2((a.y1 + a.y2) / 2)],
              impact: `同层并行 ${overlap.toFixed(1)} mm、中心距 ${gap.toFixed(2)} mm < ${req3w.toFixed(2)} mm（3W），易发生邻道串扰误触发。`,
              fix: `拉开 ${a.net} 与 ${b.net} 间距至 ≥ ${req3w.toFixed(2)} mm，或缩短并行耦合段 / 中间包地。`,
            });
          }
        }
      }
    }

    // 10. HS-05: 锐角/90° 直角拐角与线宽突变
    const bendSeen = new Set();
    const byNetLayer = new Map();
    for (const tr of hsTraces) {
      if (tr.isArc) continue;
      const k = tr.net + '\0' + tr.layer;
      if (!byNetLayer.has(k)) byNetLayer.set(k, []);
      byNetLayer.get(k).push(tr);
    }
    const vkey = (x, y) => `${Math.round(x * 100)},${Math.round(y * 100)}`;
    for (const [k, segs] of byNetLayer.entries()) {
      const adj = new Map();
      for (const s of segs) {
        const k1 = vkey(s.x1, s.y1), k2 = vkey(s.x2, s.y2);
        if (!adj.has(k1)) adj.set(k1, []);
        if (!adj.has(k2)) adj.set(k2, []);
        adj.get(k1).push([s, s.x2, s.y2, s.x1, s.y1]);
        adj.get(k2).push([s, s.x1, s.y1, s.x2, s.y2]);
      }
      for (const [, list] of adj.entries()) {
        if (list.length !== 2) continue;
        const [s1, ex1, ey1, px, py] = list[0];
        const [s2, ex2, ey2] = list[1];
        if (bendSeen.has(s1.net)) continue;
        const v1x = ex1 - px, v1y = ey1 - py;
        const v2x = ex2 - px, v2y = ey2 - py;
        const l1 = Math.hypot(v1x, v1y), l2 = Math.hypot(v2x, v2y);
        if (l1 < 0.2 || l2 < 0.2) continue;
        const cosA = Math.max(-1, Math.min(1, (v1x * v2x + v1y * v2y) / (l1 * l2)));
        const deg = (Math.acos(cosA) * 180) / Math.PI;
        if (deg <= 95) {
          bendSeen.add(s1.net);
          pushFinding({
            ruleId: 'HS-05',
            severity: 'P1',
            category: 'highspeed',
            isHighSpeed: true,
            title: `高速线 ${s1.net} 存在 ${deg.toFixed(0)}° 直角/锐角拐弯`,
            target: `${s1.net} 拐角`,
            nets: [s1.net],
            targetPids: [s1.id, s2.id],
            locationMm: [round2(px), round2(py)],
            impact: '直角/锐角拐角造成局部线宽突增与电容突变，高速信号易产生反射与酸蚀残留风险。',
            fix: `将 ${s1.net} 拐角改为 45° 倒角或圆弧走线。`,
          });
          Object.defineProperty(findings[findings.length - 1], '_bend', {
            value: { s1, s2, px, py, ex1, ey1, ex2, ey2, l1, l2 },
            enumerable: false,
          });
        } else if (Math.min(s1.w, s2.w) > 0 && Math.max(s1.w, s2.w) / Math.min(s1.w, s2.w) >= 1.6) {
          bendSeen.add(s1.net);
          pushFinding({
            ruleId: 'HS-05',
            severity: 'P1',
            category: 'highspeed',
            isHighSpeed: true,
            title: `高速线 ${s1.net} 途中线宽突变（${s1.w.toFixed(2)} ↔ ${s2.w.toFixed(2)} mm）`,
            target: `${s1.net} 线宽`,
            nets: [s1.net],
            targetPids: [s1.id, s2.id],
            locationMm: [round2(px), round2(py)],
            impact: '非焊盘区域线宽骤变会导致特征阻抗不连续、信号振铃。',
            fix: `统一 ${s1.net} 干路线宽或做渐变过渡。`,
          });
        }
      }
      // 11. HS-06: Dangling stub (check against ALL net segments incl. <0.4mm jogs, arcs, pads, vias, and T-junctions)
      for (const [vk, list] of adj.entries()) {
        if (list.length !== 1) continue;
        const [s, , , ex, ey] = list[0];
        if (bendSeen.has('STUB:' + s.net)) continue;
        const len = dist(s.x1, s.y1, s.x2, s.y2);
        if (len < 0.8) continue;
        let connected = false;
        for (const p of (padsByNet.get(s.net) || [])) {
          const tol = Math.max(p.w || 0.6, p.h || 0.6) * 0.75 + 0.35;
          if (dist(ex, ey, p.x, p.y) <= tol) { connected = true; break; }
        }
        if (!connected) {
          for (const v of (viasByNet.get(s.net) || [])) {
            if (dist(ex, ey, v.x, v.y) <= Math.max(v.d || 0.6, 0.6) + 0.35) { connected = true; break; }
          }
        }
        if (!connected) {
          for (const other of (tracesByNet.get(s.net) || [])) {
            if (other === s || other.id === s.id) continue;
            if (other.layer !== s.layer) continue;
            const segTol = Math.max(other.w || 0.2, s.w || 0.2, 0.25) + 0.25;
            if (pointToSegDist(ex, ey, other) <= segTol) { connected = true; break; }
          }
        }
        if (!connected) {
          bendSeen.add('STUB:' + s.net);
          pushFinding({
            ruleId: 'HS-06',
            severity: 'P1',
            category: 'highspeed',
            isHighSpeed: true,
            title: `高速线 ${s.net} 疑似悬挂残桩 Stub（${len.toFixed(2)} mm）`,
            target: `${s.net} 悬空端`,
            nets: [s.net],
            targetPids: [s.id],
            locationMm: [round2(ex), round2(ey)],
            impact: '未接焊盘/过孔的残桩相当于天线，会在特定频点引起反射谐振与 EMI 辐射。',
            fix: `删掉 ${s.net} 在 (${ex.toFixed(1)}, ${ey.toFixed(1)}) mm 处的多余残桩。`,
          });
          Object.defineProperty(findings[findings.length - 1], '_stubLine', {
            value: s,
            enumerable: false,
          });
        }
      }
    }

    // 12. HS-07: 参考地平面跨分割 / 禁布挖空
    const gndByLayer = new Map();
    for (const reg of regions) {
      if (!isGndNet(reg.net)) continue;
      if (!gndByLayer.has(reg.layer)) gndByLayer.set(reg.layer, []);
      gndByLayer.get(reg.layer).push(reg);
    }
    const splitSeen = new Set();
    let planeCheckActive = false;
    if (gndByLayer.size > 0) {
      planeCheckActive = true;
      for (const s of hsTraces) {
        if (splitSeen.has(s.net)) continue;
        // Find adjacent GND reference layer
        let refLayer = null;
        if (stackupOrder.length && stackupOrder.includes(s.layer)) {
          const idx = stackupOrder.indexOf(s.layer);
          if (idx > 0 && gndByLayer.has(stackupOrder[idx - 1])) refLayer = stackupOrder[idx - 1];
          else if (idx + 1 < stackupOrder.length && gndByLayer.has(stackupOrder[idx + 1])) refLayer = stackupOrder[idx + 1];
        } else {
          if (s.layer === 1 && gndByLayer.has(2)) refLayer = 2;
          else if (s.layer === 2 && gndByLayer.has(1)) refLayer = 1;
        }
        if (refLayer == null) continue;
        const gRegs = gndByLayer.get(refLayer) || [];
        const samples = [0.15, 0.35, 0.5, 0.65, 0.85];
        let covered = 0, uncovered = 0;
        let missPt = null;
        for (const t of samples) {
          const qx = s.x1 + (s.x2 - s.x1) * t;
          const qy = s.y1 + (s.y2 - s.y1) * t;
          let inKeepout = false;
          for (const ko of keepouts) {
            if ((ko.layer === refLayer || ko.layer === 12) && pointInRegion(qx, qy, ko)) { inKeepout = true; break; }
          }
          const ok = !inKeepout && gRegs.some((r) => pointInRegion(qx, qy, r));
          if (ok) covered++;
          else { uncovered++; if (!missPt) missPt = [round2(qx), round2(qy)]; }
        }
        if (covered >= 1 && uncovered >= 1) {
          splitSeen.add(s.net);
          pushFinding({
            ruleId: 'HS-07',
            severity: 'P1',
            category: 'highspeed',
            isHighSpeed: true,
            title: `高速线 ${s.net} 跨越参考地平面分割缝`,
            target: `${s.net} (参考层 L${refLayer})`,
            nets: [s.net],
            targetPids: [s.id],
            locationMm: missPt,
            impact: '信号底下没有连续地铜皮，回流被迫绕过开槽形成大环路，极其容易 EMC 辐射超标或误码！',
            fix: `调整 ${s.net} 绕开地平面开槽/禁布区，或缝合连续参考地平面。`,
          });
        }
      }
    }

    // 13. HS-08: 板边安全边距 (<0.30 mm) & 主电源干路过细 (<0.25 mm)
    if (outlineBbox) {
      const [bx0, by0, bx1, by1] = outlineBbox;
      const edgeSeen = new Set();
      for (const s of traces) {
        if (edgeSeen.has(s.net)) continue;
        const hw = (s.w || 0) / 2;
        const margin = Math.min(
          Math.min(s.x1, s.x2) - bx0,
          bx1 - Math.max(s.x1, s.x2),
          Math.min(s.y1, s.y2) - by0,
          by1 - Math.max(s.y1, s.y2)
        ) - hw;
        if (margin < 0.30 && margin > -1.0) {
          edgeSeen.add(s.net);
          pushFinding({
            ruleId: 'HS-08',
            severity: 'P1',
            category: 'dfm',
            isHighSpeed: true,
            title: `走线 ${s.net} 距板边仅 ${Math.max(0, margin).toFixed(2)} mm`,
            target: `${s.net} 近板边`,
            nets: [s.net],
            targetPids: [s.id],
            locationMm: [round2((s.x1 + s.x2) / 2), round2((s.y1 + s.y2) / 2)],
            impact: '板厂 V-Cut/锣边加工时可能伤到铜皮，导致断线或露铜氧化短路。',
            fix: `将 ${s.net} 内缩至距板边 ≥ 0.30 mm（建议 ≥ 0.5 mm）。`,
          });
        }
      }
    }
    const pwrThinSeen = new Set();
    for (const s of traces) {
      if (!RE_MAIN_PWR.test(s.net) || pwrThinSeen.has(s.net)) continue;
      if (s.w > 0 && s.w < 0.25 && dist(s.x1, s.y1, s.x2, s.y2) >= 2.0) {
        pwrThinSeen.add(s.net);
        pushFinding({
          ruleId: 'HS-08',
          severity: 'P1',
          category: 'power',
          isHighSpeed: true,
          title: `主电源干路 ${s.net} 线宽过细（${s.w.toFixed(2)} mm）`,
          target: `${s.net} 干路`,
          nets: [s.net],
          targetPids: [s.id],
          locationMm: [round2((s.x1 + s.x2) / 2), round2((s.y1 + s.y2) / 2)],
          impact: '大电流下压降明显、走线发热，带 Wi-Fi/电机/USB 负载时芯片易欠压反复重启。',
          fix: `将 ${s.net} 主干走线加粗到 ≥ 0.5 mm（1 A 建议 ≥ 0.7~1.0 mm）或铺铜。`,
        });
      }
    }

    // 13.5 XTAL-01: 无源晶振负载电容缺失与距主控过远检查
    for (const c of comps) {
      if (c.role !== 'crystal') continue;
      const xNets = Array.from(compNets.get(c.designator) || []).filter((n) => n && !isGndNet(n) && !isPowerNet(n)).sort();
      if (!xNets.length) continue;
      const missingCaps = xNets.filter((xn) => !capacitors.some((cp) => cp.nets.has(xn) && Array.from(cp.nets).some(isGndNet)));
      if (missingCaps.length) {
        pushFinding({
          ruleId: 'XTAL-01',
          severity: 'P1',
          category: 'clock',
          isHighSpeed: true,
          title: `晶振 ${c.designator} 缺少外部负载电容`,
          target: `${c.designator} (${missingCaps.join('/')})`,
          nets: missingCaps,
          targetPids: pidsForDes([c.designator]),
          locationMm: [round2(c.x), round2(c.y)],
          impact: '若主控未内置负载电容，晶振可能不起振或频偏严重，导致上电死机、USB 无法枚举。',
          fix: `确认手册是否内置电容；若无，请在 ${missingCaps.join('/')} 上各补一颗 C0G/NP0 负载电容到 GND。`,
        });
      }
      let worstD = 0, worstNet = '', worstMcuPin = null;
      for (const xn of xNets) {
        const xp = (padsByNet.get(xn) || []).filter((p) => (p.designator || p.des) === c.designator);
        const ip = (padsByNet.get(xn) || []).filter((p) => {
          const mc = compByDes.get(p.designator || p.des);
          return mc && mc.role === 'ic';
        });
        if (xp.length && ip.length) {
          let dmin = Infinity, bestPin = null;
          for (const a of xp) for (const b of ip) {
            const d = dist(a.x, a.y, b.x, b.y);
            if (d < dmin) { dmin = d; bestPin = b; }
          }
          if (dmin < Infinity && dmin > worstD) { worstD = dmin; worstNet = xn; worstMcuPin = bestPin; }
        }
      }
      if (worstD > 8.0) {
        const mcuDes = worstMcuPin ? (worstMcuPin.designator || worstMcuPin.des || 'MCU') : 'MCU';
        const mcuLabel = worstMcuPin ? `${mcuDes}.${worstMcuPin.padNum || '?'}` : '主控引脚';
        const mcuMm = worstMcuPin ? [round2(worstMcuPin.x), round2(worstMcuPin.y)] : null;
        const xtalPids = pidsForDes([c.designator]);
        if (worstMcuPin && worstMcuPin.id) xtalPids.push(worstMcuPin.id);
        pushFinding({
          ruleId: 'XTAL-01',
          severity: 'P1',
          category: 'clock',
          isHighSpeed: true,
          title: `晶振 ${c.designator} 距主控引脚过远（${worstD.toFixed(1)} mm）`,
          target: `${c.designator} ↔ ${mcuLabel} (${worstNet})`,
          nets: [worstNet],
          targetPids: xtalPids,
          locationMm: [round2(c.x), round2(c.y)],
          destMm: mcuMm,
          destLabel: mcuLabel,
          impact: '长时钟线寄生电容与 EMI 偏大，容易起振余量不足或干扰邻近信号。',
          fix: `把 ${c.designator} 及其负载电容拖近 ${mcuLabel}${mcuMm ? ` (${mcuMm[0]}, ${mcuMm[1]}) mm` : ''}（建议 ≤ 5 mm），下方保持完整地平面。`,
        });
      }
    }

    // 13.6 POUR-01 / STACK-01: 未重建铺铜边界与内层叠层不一致
    const pourLayerSet = new Set();
    const pouredLayerSet = new Set();
    for (const r of regions) {
      if (r.kind === 'pour') pourLayerSet.add(r.layer);
      else if (r.kind === 'poured') pouredLayerSet.add(r.layer);
    }
    const unpouredLayers = Array.from(pourLayerSet).filter((l) => !pouredLayerSet.has(l)).sort((a, b) => a - b);
    if (unpouredLayers.length) {
      pushFinding({
        ruleId: 'POUR-01',
        severity: 'P1',
        category: 'stackup',
        isHighSpeed: true,
        title: `L${unpouredLayers.join('/L')} 铺铜边界未重建实铜（POURED=0）`,
        target: unpouredLayers.map((l) => `L${l}`).join(', '),
        nets: [],
        targetPids: [],
        locationMm: null,
        impact: '只有铺铜外框没有实际灌铜，导出 Gerber 或参考地连续性可能失效，极易在 AI 自动脚本出板后翻车。',
        fix: '在嘉立创编辑器执行「工具 → 铺铜管理器 → 全部重建」后再导出 Gerber / 投板。',
      });
    }
    if (stackupOrder.length) {
      const stackSet = new Set(stackupOrder);
      const innerUsedSet = new Set();
      for (const r of regions) if (r.layer >= 15 && r.layer <= 46 && !stackSet.has(r.layer)) innerUsedSet.add(r.layer);
      for (const s of traces) if (s.layer >= 15 && s.layer <= 46 && !stackSet.has(s.layer)) innerUsedSet.add(s.layer);
      const innerUsed = Array.from(innerUsedSet).sort((a, b) => a - b);
      if (innerUsed.length) {
        pushFinding({
          ruleId: 'STACK-01',
          severity: 'P1',
          category: 'stackup',
          isHighSpeed: true,
          title: `内层 L${innerUsed.join('/L')} 有数据但叠层未声明`,
          target: innerUsed.map((l) => `L${l}`).join(', '),
          nets: [],
          targetPids: [],
          locationMm: null,
          impact: `物理叠层仅声明 [${stackupOrder.join(', ')}]，与内层铺铜/走线不一致，可能按错层数下单。`,
          fix: '在叠层管理器中确认真实层数并补齐内电层物理叠层设置。',
        });
      }
    }

    // 13.7 POUR-02: 浮空孤岛地铜皮（面积 ≥ 4 mm²，无 GND 过孔/焊盘/走线接地）
    const gndViasIsland = vias.filter((v) => isGndNet(v.net));
    const gndPadsIsland = pads.filter((p) => isGndNet(p.net));
    const gndTracePts = [];
    for (const t of traces) {
      if (isGndNet(t.net)) {
        gndTracePts.push({ x: t.x1, y: t.y1, layer: t.layer });
        gndTracePts.push({ x: t.x2, y: t.y2, layer: t.layer });
      }
    }
    const RE_MH_DES = /^(MH|MNT)\d*$/i;
    const RE_MH_PAD = /^(MH|H|MNT|HOLE|NPTH)\d*$/i;
    const RE_MH_META = /mount.?hole|mounting.?hole|安装孔|螺丝孔|定位孔|npth/i;
    const mhPads = pads.filter((p) => {
      const des = p.designator || p.des || '';
      if (RE_MH_DES.test(des) || RE_MH_PAD.test(p.padNum || '')) return true;
      if (p.hole && p.hole >= 1.5) return true;
      if (des === 'BOARD' && p.layer === 12 && !p.net && Math.max(p.w || 0, p.h || 0) >= 3.5) return true;
      return false;
    });
    const mhComps = comps.filter((c) => RE_MH_DES.test(c.designator || '') || RE_MH_META.test((c.name || '') + ' ' + (c.footprint || '')));
    const deadIslands = [];
    for (const reg of regions) {
      if (reg.kind !== 'poured' || !isGndNet(reg.net) || !reg.bbox) continue;
      // 使用真实多边形面积（外环减内孔），避免细长/L型铺铜的 bbox 虚高误报
      const area = regionAreaMm2(reg);
      if (area < 4.0) continue;
      const icx = (reg.bbox[0] + reg.bbox[2]) / 2;
      const icy = (reg.bbox[1] + reg.bbox[3]) / 2;
      // 自动排除安装孔/定位孔周边隔离铜皮（兼容独立焊盘 MH/NPTH、TPCB_PrimitivePadHole 元组与大尺寸无网络多层孔）
      if (mhPads.some((mp) => {
        const exclR = Math.max(4.0, Math.max(mp.w || 0, mp.h || 0) * 0.85, (mp.hole || 3.0) * 1.25);
        return dist(icx, icy, mp.x, mp.y) <= exclR;
      })) continue;
      if (mhComps.some((mc) => dist(icx, icy, mc.x, mc.y) <= 4.2)) continue;
      // 兼容热焊盘/钻孔抠洞：同网过孔/焊盘若落在铜皮外环小抠洞或边缘 0.5mm 内，同样视为已接地
      if (gndViasIsland.some((v) => isGndElementConnectedToRegion(v.x, v.y, reg, Math.max(0.50, (v.d || 0.6) * 0.6)))) continue;
      if (gndPadsIsland.some((p) => ((p.layer === reg.layer || p.layer === 12) && isGndElementConnectedToRegion(p.x, p.y, reg, Math.max(0.50, Math.max(p.w || 0.6, p.h || 0.6) * 0.6))))) continue;
      if (gndTracePts.some((pt) => pt.layer === reg.layer && isGndElementConnectedToRegion(pt.x, pt.y, reg, 0.35))) continue;
      deadIslands.push({ reg, area });
    }
    deadIslands.sort((a, b) => b.area - a.area);
    const islandGroups = new Map();
    for (const item of deadIslands) {
      const cx = round2((item.reg.bbox[0] + item.reg.bbox[2]) / 2);
      const cy = round2((item.reg.bbox[1] + item.reg.bbox[3]) / 2);
      const key = `${Math.round(cx * 2)}:${Math.round(cy * 2)}`;
      if (!islandGroups.has(key)) islandGroups.set(key, { cx, cy, layers: new Set(), regs: [], maxArea: 0, net: item.reg.net, firstLayer: item.reg.layer, bbox: item.reg.bbox.slice() });
      const g = islandGroups.get(key);
      g.layers.add(`L${item.reg.layer}`);
      g.regs.push(item.reg);
      if (item.area > g.maxArea) { g.maxArea = item.area; g.bbox = item.reg.bbox.slice(); }
    }
    for (const g of Array.from(islandGroups.values()).slice(0, 4)) {
      const lTxt = Array.from(g.layers).sort().join('/');
      pushFinding({
        ruleId: 'POUR-02',
        severity: 'P1',
        category: 'stackup',
        isHighSpeed: true,
        title: `${lTxt} 存在浮空孤岛地铜皮（约 ${g.maxArea.toFixed(1)} mm²）`,
        target: `${lTxt} @ (${g.cx}, ${g.cy}) mm`,
        nets: [g.net],
        targetPids: [],
        locationMm: [g.cx, g.cy],
        impact: '未接地的孤岛铜皮无法屏蔽干扰，反而在高频下起寄生天线/耦合片作用，容易拉差 EMC。',
        fix: `先确认 (${g.cx}, ${g.cy}) mm 处是否为安装孔隔离环/非电气区；如属普通碎铜请打 ${g.net} 缝合过孔或开启「删除孤岛」。`,
      });
      Object.defineProperty(findings[findings.length - 1], '_islandRegs', { value: g.regs, enumerable: false });
      Object.defineProperty(findings[findings.length - 1], '_islandLayer', { value: g.firstLayer, enumerable: false });
      Object.defineProperty(findings[findings.length - 1], '_islandBbox', { value: g.bbox, enumerable: false });
    }

    // 14. DFT-01: 电源轨缺少专用测试点（Info 提示）
    if (railsWithoutTp.length) {
      pushFinding({
        ruleId: 'DFT-01',
        severity: 'INFO',
        category: 'dft',
        title: `${railsWithoutTp.length} 条电源轨未预留专用测试点`,
        target: railsWithoutTp.slice(0, 6).join(', '),
        nets: railsWithoutTp.slice(0, 4),
        targetPids: [],
        locationMm: null,
        impact: '不影响上电功能，但焊完测电压时得直接怼细脚芯片，容易手滑表笔短路。',
        fix: `建议为 ${railsWithoutTp.slice(0, 3).join('、')} 预留 1.0~1.5 mm 测试焊盘。`,
      });
    }

    // 15. SCH-01: 工程内游离原理图 / 未绑定原理图的 PCB 提醒（只读 Info，不扣分）
    const sm = board.schematicMeta;
    if (sm && ((Array.isArray(sm.orphanSchematics) && sm.orphanSchematics.length) || (Array.isArray(sm.unlinkedBoards) && sm.unlinkedBoards.length))) {
      const orphans = Array.isArray(sm.orphanSchematics) ? sm.orphanSchematics : [];
      const unlinked = Array.isArray(sm.unlinkedBoards) ? sm.unlinkedBoards : [];
      const parts = [];
      if (orphans.length) parts.push(`游离原理图 ${orphans.join('、')}`);
      if (unlinked.length) parts.push(`未绑定原理图的 PCB ${unlinked.join('、')}`);
      pushFinding({
        ruleId: 'SCH-01',
        severity: 'INFO',
        category: 'dft',
        title: `工程存在${parts.join('；')}`,
        target: parts.join(' / '),
        nets: [],
        targetPids: [],
        locationMm: null,
        impact: orphans.length
          ? '若在游离原理图里改电路却同步到了另一张图，嘉立创原生 DRC 会长期卡在「网表错误 / 导入更新」。'
          : '该 PCB 未关联原理图，无法通过原理图自动同步网表或回标新增去耦电容。',
        fix: orphans.length
          ? '确认左侧工程树当前 Board 下真正绑定的 Schematic，把多余/旧版图纸移出或核对后再执行「导入更新」。'
          : '如为独立测试板可忽略；正式投板前建议关联对应原理图以便网表一致性校验。',
      });
    }

    // 16. DFM-02: 同网过孔压贴片焊盘 / 过孔紧贴重叠（原生同网 DRC 不报错，但焊板易漏锡立碑，只读 Info 不扣分）
    const viaOnPadHits = [];
    const seenVop = new Set();
    for (const v of vias) {
      const vr = (v.d || 0.55) * 0.5;
      for (const p of pads) {
        if (p.hole && p.hole > 0) continue; // 忽略插件通孔
        if (p.layer === 12) continue;
        const des = p.designator || p.des || '';
        const padR = Math.max(p.w || 0.5, p.h || 0.5) * 0.5;
        const d = dist(v.x, v.y, p.x, p.y);
        if (d < vr + padR + 0.02) {
          const key = `${des}.${p.padNum || ''}|${round2(v.x)}:${round2(v.y)}`;
          if (!seenVop.has(key)) {
            seenVop.add(key);
            viaOnPadHits.push({ des, padNum: p.padNum || '', net: p.net || v.net, x: round2(v.x), y: round2(v.y), pid: v.id || p.id, gap: round2(d - vr - padR) });
          }
          break;
        }
      }
      if (viaOnPadHits.length >= 6) break;
    }
    const stackedViaHits = [];
    for (let i = 0; i < vias.length && stackedViaHits.length < 4; i++) {
      const a = vias[i], ar = (a.d || 0.55) * 0.5;
      for (let j = i + 1; j < vias.length; j++) {
        const b = vias[j], br = (b.d || 0.55) * 0.5;
        const d = dist(a.x, a.y, b.x, b.y);
        if (d < ar + br + 0.02) {
          stackedViaHits.push({ net: a.net || b.net, x: round2(a.x), y: round2(a.y), pid: a.id || b.id, gap: round2(d - ar - br) });
          break;
        }
      }
    }
    if (viaOnPadHits.length) {
      const h0 = viaOnPadHits[0];
      pushFinding({
        ruleId: 'DFM-02',
        severity: 'INFO',
        category: 'dfm',
        title: `检出 ${viaOnPadHits.length} 处过孔压/贴贴片焊盘（同网 DRC 易漏报）`,
        target: `${h0.des}.${h0.padNum} (${h0.net || '无网'}) @ (${h0.x}, ${h0.y}) mm`,
        nets: h0.net ? [h0.net] : [],
        targetPids: h0.pid ? [h0.pid] : [],
        locationMm: [h0.x, h0.y],
        impact: '非塞孔工艺下过孔紧贴或压入 SMD 焊盘，回流焊时锡膏容易顺孔流失造成虚焊、少锡或立碑。',
        fix: `将过孔外移并保留 ≥ 0.25 mm 绿油阻焊桥（优先处理 ${viaOnPadHits.slice(0, 3).map((x) => `${x.des}.${x.padNum}`).join('、')}）。`,
      });
    }
    if (stackedViaHits.length) {
      const s0 = stackedViaHits[0];
      pushFinding({
        ruleId: 'DFM-02',
        severity: 'INFO',
        category: 'dfm',
        title: `检出 ${stackedViaHits.length} 处过孔铜环紧贴/重叠`,
        target: `${s0.net || '过孔'} @ (${s0.x}, ${s0.y}) mm`,
        nets: s0.net ? [s0.net] : [],
        targetPids: s0.pid ? [s0.pid] : [],
        locationMm: [s0.x, s0.y],
        impact: '同网过孔扎堆或铜环重叠可能引起孔壁破孔/阻焊剥落，建议拉开中心距。',
        fix: `建议把 (${s0.x}, ${s0.y}) mm 附近的相邻过孔拉开至边缘间距 ≥ 0.25 mm。`,
      });
    }

    // 17. LED-01: 普通贴片/直插 LED 直连电源轨与 GND（缺限流电阻，上电必烧，P0 致命）
    for (const c of comps) {
      if (c.role !== 'led') continue;
      const meta = `${c.name || ''} ${c.mpn || ''} ${c.value || ''} ${c.footprint || ''}`;
      if (/WS2812|SK6812|APA102|RGB.?IC|BUILTIN|内置电阻|\b(5V|12V|24V)\b/i.test(meta)) continue;
      const ns = Array.from(compNets.get(c.designator) || []).filter(Boolean);
      const cp = padsByDes.get(c.designator) || [];
      if (cp.length > 2 || ns.length !== 2) continue;
      const pNet = ns.find(isPowerNet);
      const gNet = ns.find(isGndNet);
      if (pNet && gNet) {
        pushFinding({
          ruleId: 'LED-01',
          severity: 'P0',
          category: 'power',
          title: `LED ${c.designator} 直连 ${pNet} 与 ${gNet}（缺限流电阻）`,
          target: c.designator,
          nets: [pNet, gNet],
          targetPids: pidsForDes([c.designator]),
          locationMm: [round2(c.x), round2(c.y)],
          impact: '普通 LED 正向压降仅约 1.8~3.2 V，直挂电源轨无电阻限流会在上电瞬间过流烧毁，甚至拉垮电源轨。',
          fix: `在 ${c.designator} 与 ${pNet}（或 ${gNet}）之间串联一颗限流电阻（如 3.3V 用 330Ω~1kΩ，5V 用 1kΩ~2.2kΩ）。`,
        });
      }
    }

    // 18. NET-01: 关键命名网络仅连接 1 个焊盘（防重命名拼错断开，原生 DRC 易漏报）
    const RE_CRIT_SINGLE_NET = /(^|[_-])(I2C\d*|IIC\d*|SDA|SCL|SPI\d*|MOSI|MISO|SCK|SCLK|UART\d*|USART\d*|TXD?|RXD?|USB|DP|DM|D[+-]|CC[12]|CAN|RS485|485|SWDIO|SWCLK|SWO|JTAG|NRST|NRESET|RST_N|BOOT\d*|VBUS|3V3|3\.3V|V3P3|5V|12V|24V|1V8|VBAT|VSYS|XTAL|OSC|HSE|LSE)([_-]|\d|$)/i;
    const RE_SKIP_SINGLE_NET = /^(NC|DNC|N\.C\.|FREE|UNUSED|SPARE|TEST|TP|ANT|\$)/i;
    const normNetKey = (n) => String(n || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
    const singleNetHits = [];
    const multiPadNets = [];
    const netPadCount = new Map();
    for (const p of pads) {
      const des = p.designator || p.des || '';
      if (!des || des === 'BOARD' || /^(MH|H|MNT|FID|HOLE)\d*$/i.test(des) || !p.net) continue;
      if (!netPadCount.has(p.net)) netPadCount.set(p.net, []);
      netPadCount.get(p.net).push(p);
    }
    for (const [net, ps] of netPadCount.entries()) {
      if (ps.length >= 2) multiPadNets.push(net);
    }
    for (const [net, ps] of netPadCount.entries()) {
      if (ps.length !== 1) continue;
      if (RE_SKIP_SINGLE_NET.test(net) || isGndNet(net)) continue;
      if (!RE_CRIT_SINGLE_NET.test(net)) continue;
      const p0 = ps[0];
      const des0 = p0.designator || p0.des || '';
      if (/^TP\d*/i.test(des0)) continue;
      // 寻找最可能的拼写相近双生网络（如 USB_DP vs USB_D_P、I2C_SDA vs IIC_SDA；排除 I2C1 vs I2C3 仅编号不同）
      const nk = normNetKey(net);
      const isLikelyTypoTwin = (a, b) => {
        if (a === b) return true;
        if (a.length < 5 || b.length < 5 || Math.abs(a.length - b.length) > 1) return false;
        let i = 0, j = 0, diffs = 0, diffDigitOnly = false;
        while (i < a.length && j < b.length) {
          if (a[i] === b[j]) { i++; j++; continue; }
          diffs++;
          if (diffs > 1) return false;
          if (a.length === b.length) {
            if (/\d/.test(a[i]) && /\d/.test(b[j])) diffDigitOnly = true;
            i++; j++;
          } else if (a.length > b.length) i++;
          else j++;
        }
        if (i < a.length || j < b.length) diffs++;
        return diffs === 1 && !diffDigitOnly;
      };
      const twin = multiPadNets.find((m) => m !== net && isLikelyTypoTwin(nk, normNetKey(m))) || '';
      singleNetHits.push({ net, pad: p0, twin });
    }
    // 优先展示命中双生拼写错误的 P1 项，再补最多 4 条普通单端 INFO 提示
    singleNetHits.sort((a, b) => (b.twin ? 1 : 0) - (a.twin ? 1 : 0));
    for (const sh of singleNetHits.slice(0, 4)) {
      const des0 = sh.pad.designator || sh.pad.des || 'PAD';
      pushFinding({
        ruleId: 'NET-01',
        severity: sh.twin ? 'P1' : 'INFO',
        category: sh.twin ? 'interface' : 'dft',
        title: sh.twin
          ? `关键网络 ${sh.net} 疑似拼写断开（与 ${sh.twin} 相近）`
          : `单端悬空网络 ${sh.net}（仅接 ${des0}.${sh.pad.padNum || '?'}）`,
        target: `${sh.net} @ ${des0}.${sh.pad.padNum || '?'}`,
        nets: [sh.net],
        targetPids: sh.pad.id ? [sh.pad.id] : [],
        locationMm: [round2(sh.pad.x), round2(sh.pad.y)],
        impact: sh.twin
          ? `疑似与同板网络 ${sh.twin} 命名不一致导致断开！嘉立创原生 DRC 认为单端网络合法，不会报错，焊完直接断路。`
          : '该命名网络全板仅连 1 个焊盘（如刻意预留给飞线/排针可忽略；否则可能漏连）。原生 DRC 不会报错。',
        fix: sh.twin
          ? `核对原理图：确认 ${des0}.${sh.pad.padNum || '?'} 是否应改名为 ${sh.twin}（若故意分开请忽略）。`
          : `核对原理图中 ${sh.net} 是否漏接排针/对端；如暂不使用可改标 NC 或加注丝印。`,
      });
    }

    // 19. MCU-02: 主控复位脚（NRST / CHIP_EN / CHIP_PU）悬空无上拉与 RC 电容
    const RE_MCU_RST = /^(?:MCU_|STM_|ESP_|SYS_|CPU_)?(NRST|NRESET|RST_N|RESET_N|CHIP_EN|CHIP_PU)$/i;
    for (const net of Array.from(allNets).sort()) {
      if (!RE_MCU_RST.test(net)) continue;
      const onIc = comps.some((c) => c.role === 'ic' && compNets.get(c.designator) && compNets.get(c.designator).has(net));
      if (!onIc) continue;
      const hasPullup = resistors.some((r) => r.nets.has(net) && Array.from(r.nets).some(isPowerNet));
      const hasGndCap = capacitors.some((cp) => cp.nets.has(net) && Array.from(cp.nets).some(isGndNet));
      if (!hasPullup && !hasGndCap) {
        pushFinding({
          ruleId: 'MCU-02',
          severity: 'P1',
          category: 'mcu',
          title: `主控复位脚 ${net} 缺少外部上拉/RC 滤波`,
          target: net,
          nets: [net],
          targetPids: pidsForNets([net], 6),
          locationMm: firstLocForNet(net),
          impact: '复位脚既无外部上拉也无对地去耦电容，虽部分芯片内置弱上拉，但受干扰/ESD 易发生随机莫名复位。',
          fix: `建议在 ${net} 补加 10 kΩ 上拉到主控供电轨及 100 nF 瓷片电容到 GND（参考芯片手册复位电路）。`,
        });
      }
    }

    // 20. THM-01: 功率/IC 底部散热地焊盘（EPAD，≥ 4.0 mm²）缺少接地散热过孔
    const thmSeen = new Set();
    for (const p of pads) {
      if (p.hole && p.hole > 0) continue;
      if (p.layer !== 1 && p.layer !== 2) continue;
      if (!isGndNet(p.net)) continue;
      const area = (p.w || 0) * (p.h || 0);
      if (area < 4.0) continue;
      const des = p.designator || p.des || '';
      const comp = compByDes.get(des);
      if (!comp || (comp.role !== 'ic' && comp.role !== 'regulator')) continue;
      const key = `${des}:${p.padNum || ''}`;
      if (thmSeen.has(key)) continue;
      const hw = (p.w || 0) * 0.5 + 0.35;
      const hh = (p.h || 0) * 0.5 + 0.35;
      const hitVias = gndVias.filter((v) => Math.abs(v.x - p.x) <= hw && Math.abs(v.y - p.y) <= hh);
      if (!hitVias.length) {
        thmSeen.add(key);
        pushFinding({
          ruleId: 'THM-01',
          severity: 'P1',
          category: 'power',
          title: `散热焊盘 ${des}.${p.padNum || 'EP'}（${(p.w || 0).toFixed(1)}×${(p.h || 0).toFixed(1)} mm）未打接地过孔`,
          target: `${des}.${p.padNum || 'EP'}`,
          nets: [p.net],
          targetPids: p.id ? [p.id] : pidsForDes([des]),
          locationMm: [round2(p.x), round2(p.y)],
          impact: '大尺寸 GND 散热焊盘不打孔到内层/背面地平面，芯片带载发热后易过温保护或回流接地阻抗偏大。',
          fix: `在 ${des}.${p.padNum || 'EP'} 焊盘内/周边均匀打入 2~9 颗 Ø0.3 mm GND 散热过孔（注意非塞孔工艺防漏锡）。`,
        });
        Object.defineProperty(findings[findings.length - 1], '_thmPad', {
          value: { x: p.x, y: p.y, w: p.w || 0, h: p.h || 0, layer: p.layer || 1, net: p.net || 'GND', des, padNum: p.padNum || 'EP' },
          enumerable: false,
        });
      }
    }

    // 21. HS-09: 晶振下方/紧贴区域穿过异网信号线（抑制起振干扰与耦合）
    for (const c of comps) {
      if (c.role !== 'crystal') continue;
      const xNets = compNets.get(c.designator) || new Set();
      const adjLayers = new Set([c.layer || 1]);
      if (stackupOrder.length && stackupOrder.includes(c.layer || 1)) {
        const idx = stackupOrder.indexOf(c.layer || 1);
        if (idx > 0) adjLayers.add(stackupOrder[idx - 1]);
        if (idx + 1 < stackupOrder.length) adjLayers.add(stackupOrder[idx + 1]);
      } else {
        adjLayers.add((c.layer || 1) === 1 ? 2 : 1);
      }
      const offenders = [];
      const offNets = new Set();
      for (const s of traces) {
        if (!adjLayers.has(s.layer) || !s.net || isGndNet(s.net) || xNets.has(s.net)) continue;
        if (pointToSegDist(c.x, c.y, s) <= 1.0) {
          if (!offNets.has(s.net)) {
            offNets.add(s.net);
            offenders.push(s);
          }
          if (offenders.length >= 4) break;
        }
      }
      if (offenders.length) {
        const listNets = Array.from(offNets);
        pushFinding({
          ruleId: 'HS-09',
          severity: 'P1',
          category: 'highspeed',
          isHighSpeed: true,
          title: `晶振 ${c.designator} 下方/紧贴区域穿过异网线 ${listNets.slice(0, 3).join('、')}`,
          target: `${c.designator} 周边 (${listNets.slice(0, 2).join('/')})`,
          nets: listNets.slice(0, 4),
          targetPids: pidsForDes([c.designator]).concat(offenders.map((x) => x.id).filter(Boolean)),
          locationMm: [round2(c.x), round2(c.y)],
          impact: '高频晶振下方或紧贴区走无关信号/电源线，容易引入开关噪声导致起振抖动或把时钟辐射耦合到整板。',
          fix: `将 ${listNets.slice(0, 3).join('、')} 绕开 ${c.designator} 本体下方至少 1~1.5 mm，并保持晶振投影区完整地平面。`,
        });
      }
    }

    // 22. PWR-02: LDO / DC-DC 稳压器受控输出电源轨完全缺失对地滤波电容（P0 致命；输入轨交由 PWR-01 评估避免重复）
    const pwr02Seen = new Set();
    for (const c of comps) {
      if (c.role !== 'regulator') continue;
      const rNets = Array.from(compNets.get(c.designator) || []).filter(isPowerNet);
      if (rNets.length < 2) continue;
      const vMap = rNets.map((n) => ({ n, v: inferNominalV(n) }));
      const knownVs = vMap.filter((x) => x.v != null).map((x) => x.v);
      const maxV = knownVs.length ? Math.max(...knownVs) : null;
      const outRails = maxV != null
        ? vMap.filter((x) => x.v != null && x.v < maxV - 0.1).map((x) => x.n)
        : rNets.filter((n) => !/^(?:VBUS|VIN|VBAT|VSYS)(?:[_-]|$)/i.test(n));
      for (const pn of outRails) {
        const key = `${c.designator}:${pn}`;
        if (pwr02Seen.has(key)) continue;
        const hasFilterCap = capacitors.some((cp) => cp.nets.has(pn) && Array.from(cp.nets).some(isGndNet));
        if (!hasFilterCap) {
          pwr02Seen.add(key);
          pushFinding({
            ruleId: 'PWR-02',
            severity: 'P0',
            category: 'power',
            title: `稳压器 ${c.designator} 输出轨 ${pn} 缺失对地滤波电容`,
            target: `${c.designator} (${pn})`,
            nets: [pn],
            targetPids: pidsForDes([c.designator]),
            locationMm: [round2(c.x), round2(c.y)],
            impact: 'LDO / DC-DC 稳压芯片输出端完全没有对地滤波电容，上电极易自激震荡、输出电压过冲甚至烧毁后级主控。',
            fix: `在 ${c.designator} 的 ${pn} 输出引脚就近补加对地滤波电容（常规 LDO 建议 10µF + 100nF，具体按器件手册）。`,
          });
        }
      }
    }

    // 23. PWR-03: 有极性电容（铝电解 / 钽电容）正负极疑似反接（P0 致命，自动排除负压轨）
    const RE_POL_CAP = /(?:^|[\s_\-/])(CP\d*|CAP-?POL|CAP-?SMD|CAP-?TH|ELEC|ALUM|TANT|SMD-?EC|CASE-?[ABCD]|EIA-?[ABCD]|3216-?18|3528-?21|6032-?28|7343-?31|D\d+(?:\.\d+)?X\d|Ø\d)|电解|钽电容|铝电解|有极性/i;
    const RE_NEG_RAIL = /(^|[_+-])(VEE|AVSS|DVSS|NEG|VNEG)|^-\d|[_-]-\d/i;
    const RE_POS_PIN = /^(1|\+|A|POS|P)$/i;
    const RE_NEG_PIN = /^(2|-|K|C|NEG|N)$/i;
    for (const c of comps) {
      if (c.role !== 'capacitor') continue;
      const meta = `${c.footprint || ''} ${c.name || ''} ${c.mpn || ''} ${c.tags || ''}`;
      if (!RE_POL_CAP.test(meta)) continue;
      const cp = padsByDes.get(c.designator) || [];
      if (cp.length !== 2) continue;
      const posPad = cp.find((p) => RE_POS_PIN.test(String(p.padNum || '').trim()));
      const negPad = cp.find((p) => RE_NEG_PIN.test(String(p.padNum || '').trim()));
      if (posPad && negPad && isGndNet(posPad.net) && isPowerNet(negPad.net) && !RE_NEG_RAIL.test(negPad.net)) {
        pushFinding({
          ruleId: 'PWR-03',
          severity: 'P0',
          category: 'power',
          title: `极性电容 ${c.designator} 正负极疑似反接（+接 ${posPad.net}，-接 ${negPad.net}）`,
          target: `${c.designator} (${posPad.net}/${negPad.net})`,
          nets: [negPad.net, posPad.net],
          targetPids: pidsForDes([c.designator]),
          locationMm: [round2(c.x), round2(c.y)],
          impact: '铝电解或钽电容正负极反接后上电漏电流剧增，会在数秒内发热鼓包甚至起火炸裂！',
          fix: `核对 ${c.designator} 极性丝印（+/斜角/黑条），将正极改接 ${negPad.net}、负极改接 ${posPad.net}。`,
        });
      }
    }

    // 24. DFM-03: 脆性 MLCC 贴片电容焊盘距板边过近（V-Cut 掰板/铣边易引发陶瓷内裂短路）
    if (outlineBbox) {
      const [ox0, oy0, ox1, oy1] = outlineBbox;
      const bw = ox1 - ox0, bh = oy1 - oy0;
      if (bw >= 15 && bh >= 15) {
        const RE_MLCC_FP = /(?:^|[^0-9])(0402|0603|0805|1206|1210)(?:[^0-9]|$)/;
        const mlccEdgeHits = [];
        for (const c of comps) {
          if (c.role !== 'capacitor') continue;
          const mFp = String(c.footprint || '').match(RE_MLCC_FP);
          if (!mFp) continue;
          const szCode = mFp[1];
          const thresh = szCode === '0402' ? 0.35 : 0.45;
          const cp = padsByDes.get(c.designator) || [];
          let worstClr = Infinity;
          let worstPad = null;
          for (const p of cp) {
            if ((p.hole && p.hole > 0) || p.layer === 12) continue;
            const hw = (p.w || 0.5) * 0.5, hh = (p.h || 0.5) * 0.5;
            const clr = Math.min((p.x - hw) - ox0, ox1 - (p.x + hw), (p.y - hh) - oy0, oy1 - (p.y + hh));
            if (clr >= -0.25 && clr < worstClr) { worstClr = clr; worstPad = p; }
          }
          if (worstPad && worstClr < thresh) {
            mlccEdgeHits.push({ des: c.designator, sz: szCode, clr: round2(Math.max(0, worstClr)), x: round2(c.x), y: round2(c.y), pid: c.id || worstPad.id, net: worstPad.net || '' });
          }
        }
        mlccEdgeHits.sort((a, b) => a.clr - b.clr);
        if (mlccEdgeHits.length) {
          const h0 = mlccEdgeHits[0];
          const names = mlccEdgeHits.slice(0, 4).map((x) => `${x.des}(${x.clr}mm)`).join('、');
          pushFinding({
            ruleId: 'DFM-03',
            severity: 'P1',
            category: 'dfm',
            title: `${mlccEdgeHits.length} 颗 MLCC 电容距板边过近（最近 ${h0.des} 仅 ${h0.clr} mm）`,
            target: names,
            nets: h0.net ? [h0.net] : [],
            targetPids: mlccEdgeHits.slice(0, 6).map((x) => x.pid).filter(Boolean),
            locationMm: [h0.x, h0.y],
            impact: '贴片陶瓷电容脆性高，离板边过近在 V-Cut 分板或拧壳受力时极易内裂短路（最隐蔽的「刚测好、一掰板就电源短路」元凶）。',
            fix: `将 ${names} 向板内移入至少 0.6~1.0 mm，或旋转 90° 使电容长边平行于板边减小掰板应力。`,
          });
        }
      }

      // 25. JLC-01: 嘉立创 100×100 mm 免费打样券板框尺寸提醒（Info 不扣工程分）
      const bwR = round2(bw), bhR = round2(bh);
      if (bwR > 100.2 || bhR > 100.2) {
        const overMax = round2(Math.max(bwR - 100, bhR - 100));
        const nearFree = bwR <= 120 && bhR <= 120;
        pushFinding({
          ruleId: 'JLC-01',
          severity: 'INFO',
          category: 'dfm',
          title: nearFree
            ? `板框 ${bwR}×${bhR} mm 仅超 100×100 mm 免费券上限 ${overMax} mm`
            : `板框尺寸 ${bwR}×${bhR} mm（超出 100×100 mm 免费券范围）`,
          target: `${bwR} × ${bhR} mm`,
          nets: [],
          targetPids: [],
          locationMm: null,
          impact: nearFree
            ? '仅超出几毫米就会失去嘉立创每月 100×100 mm 免费打样券资格，白白多付打样板费。'
            : '当前板框大于 100×100 mm，嘉立创下单将按实际面积计费（如结构定死可忽略）。',
          fix: nearFree
            ? `如结构允许，将板边略微收紧 ${Math.ceil(overMax)} mm 控制在 100×100 mm 内即可免费打样。`
            : '确认板框尺寸与外壳安装孔一致即可。',
        });
      }
    }

    // 26 & 27. JLC-02 / JLC-03: 嘉立创经济打样过孔尺寸与最小线宽红线（支持一键「试修」DRC 护卫自动升级！）
    const hasInnerCopper = traces.some((t) => t.layer >= 15 && t.layer <= 46) || regions.some((r) => r.layer >= 15 && r.layer <= 46);
    const estLayerCount = Math.max(2, stackupOrder.length >= 4 ? stackupOrder.length : (hasInnerCopper ? 4 : 2));
    const jlcMinDrill = estLayerCount >= 4 ? 0.19 : 0.29; // 4L: 0.20mm, 2L: 0.30mm (含 0.01mm mil 浮点容差)
    const jlcMinDia = estLayerCount >= 4 ? 0.34 : 0.44;   // 4L: 0.35mm, 2L: 0.45mm
    const jlcTargetDrill = estLayerCount >= 4 ? 0.20 : 0.30;
    const jlcTargetDia = estLayerCount >= 4 ? 0.40 : 0.50;
    const badJlcVias = vias.filter((v) => (v.hd > 0 && v.hd < jlcMinDrill) || (v.d > 0 && v.d < jlcMinDia));
    if (badJlcVias.length) {
      const v0 = badJlcVias[0];
      const minHd = Math.min(...badJlcVias.map((v) => v.hd || 9));
      const minD = Math.min(...badJlcVias.map((v) => v.d || 9));
      pushFinding({
        ruleId: 'JLC-02',
        severity: 'P1',
        category: 'dfm',
        title: `${badJlcVias.length} 颗过孔低于嘉立创 ${estLayerCount} 层经济工艺门槛（最小 ${minHd.toFixed(2)}/${minD.toFixed(2)} mm）`,
        target: `${badJlcVias.length} 颗过孔（建议 ≥ ${jlcTargetDrill.toFixed(2)}/${jlcTargetDia.toFixed(2)} mm）`,
        nets: v0.net ? [v0.net] : [],
        targetPids: badJlcVias.slice(0, 10).map((v) => v.id).filter(Boolean),
        locationMm: [round2(v0.x), round2(v0.y)],
        impact: `嘉立创 ${estLayerCount} 层免费/经济打样要求过孔内径 ≥ ${jlcTargetDrill.toFixed(2)} mm、外径 ≥ ${(estLayerCount >= 4 ? 0.35 : 0.45).toFixed(2)} mm，过小会触发特种工艺加价或良率下降。`,
        fix: `点顶部「试修」自动放大至 ${jlcTargetDrill.toFixed(2)}/${jlcTargetDia.toFixed(2)} mm（每颗挂原生严格 DRC 护卫），或手动批量调整过孔属性。`,
      });
      Object.defineProperty(findings[findings.length - 1], '_undersizedVias', {
        value: { vias: badJlcVias.slice(0, 60), targetDrillMm: jlcTargetDrill, targetDiaMm: jlcTargetDia, compactDiaMm: estLayerCount >= 4 ? 0.35 : 0.45, layerCount: estLayerCount },
        enumerable: false,
      });
    }

    const jlcMinTrace = estLayerCount >= 4 ? 0.088 : 0.124; // 4L: 3.5mil(0.089mm), 2L: 5mil(0.127mm)
    const jlcThinLines = traces.filter((t) => !t.isArc && t.w > 0 && t.w < jlcMinTrace);
    if (jlcThinLines.length) {
      const t0 = jlcThinLines[0];
      const minW = Math.min(...jlcThinLines.map((t) => t.w));
      const specTxt = estLayerCount >= 4 ? '3.5 mil (0.09 mm)' : '5 mil (0.127 mm)';
      pushFinding({
        ruleId: 'JLC-03',
        severity: 'P1',
        category: 'dfm',
        title: `${jlcThinLines.length} 段走线细于嘉立创 ${estLayerCount} 层经济线宽（最细 ${minW.toFixed(3)} mm）`,
        target: `${jlcThinLines.length} 段细线（经济门槛 ${specTxt}）`,
        nets: t0.net ? [t0.net] : [],
        targetPids: jlcThinLines.slice(0, 10).map((t) => t.id).filter(Boolean),
        locationMm: [round2((t0.x1 + t0.x2) / 2), round2((t0.y1 + t0.y2) / 2)],
        impact: `低于嘉立创 ${estLayerCount} 层经济工艺最小线宽 ${specTxt} 会失去免费/特价资格，且蚀刻断线风险上升。`,
        fix: `点顶部「试修」在严格 DRC 护卫下自动加粗至 ${estLayerCount >= 4 ? '0.10 mm' : '0.15 mm'}，或在布线规则中调大默认线宽。`,
      });
      Object.defineProperty(findings[findings.length - 1], '_jlcThinLines', {
        value: { segs: jlcThinLines.slice(0, 60), targets: estLayerCount >= 4 ? [0.10] : [0.15, 0.13], layerCount: estLayerCount },
        enumerable: false,
      });
    }

    // Sort P0 -> P1 -> INFO
    const rank = { P0: 0, P1: 1, INFO: 2 };
    findings.sort((a, b) => (rank[a.severity] ?? 9) - (rank[b.severity] ?? 9));

    const scored = computeAuditScore(findings, drc, 0);
    const elapsedMs = Math.round((((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now()) - t0) * 10) / 10;

    return {
      version: VERSION,
      boardName: board.name || '未命名 PCB',
      elapsedMs,
      stats: {
        components: comps.length,
        pads: pads.length,
        traces: traces.length,
        vias: vias.length,
        nets: allNets.size,
        copperRegions: regions.length,
        planeCheckActive,
        diffPairs: diffPairs.length,
        powerRails: powerNets.length,
      },
      drc: {
        executed: !!drc.executed,
        count: drc.count,
        summaries: Array.isArray(drc.summaries) ? drc.summaries : [],
        error: drc.error || null,
      },
      score: scored.score,
      verdict: scored.verdict,
      verdictText: scored.verdictText,
      verdictColor: scored.verdictColor,
      counts: scored.counts,
      waivedCount: 0,
      waivedFindings: [],
      findings,
    };
  }

  function findingKey(f) {
    if (!f) return '';
    const nets = Array.isArray(f.nets) ? f.nets.join(',') : '';
    return `${f.ruleId || ''}|${f.target || ''}|${nets}`;
  }

  function computeAuditScore(findings, drc, waivedCount) {
    const list = Array.isArray(findings) ? findings : [];
    const p0Count = list.filter((f) => f.severity === 'P0').length;
    const p1List = list.filter((f) => f.severity === 'P1');
    const infoCount = list.filter((f) => f.severity === 'INFO').length;
    const hsCount = list.filter((f) => f.isHighSpeed).length;

    let penalty = p0Count * 24;
    const catCount = new Map();
    for (const f of p1List) {
      const c = (catCount.get(f.category) || 0) + 1;
      catCount.set(f.category, c);
      if (c <= 4) penalty += 6;
      else if (c <= 8) penalty += 2;
    }
    const score = Math.max(0, Math.min(100, 100 - penalty));

    let verdict = 'pass';
    let verdictText = waivedCount > 0 ? `绿灯 · 已核验（含 ${waivedCount} 项豁免）` : '绿灯 · 可放心打样';
    let verdictColor = '#059669';
    if (p0Count > 0) {
      verdict = 'block';
      verdictText = '红灯 · 强烈不建议打样';
      verdictColor = '#DC2626';
    } else if (drc && drc.executed && drc.count > 0) {
      verdict = 'warn';
      verdictText = '黄灯 · 先修原生 DRC 再打样';
      verdictColor = '#D97706';
    } else if (score < 80 || p1List.length >= 3) {
      verdict = 'warn';
      verdictText = '黄灯 · 建议复核后再投板';
      verdictColor = '#D97706';
    }
    return {
      score,
      verdict,
      verdictText,
      verdictColor,
      counts: {
        total: list.length,
        p0: p0Count,
        p1: p1List.length,
        info: infoCount,
        hs: hsCount,
      },
    };
  }

  function applyWaivers(result, waivedInput) {
    if (!result) return result;
    const isWaived = (k) => {
      if (!waivedInput || !k) return false;
      if (waivedInput instanceof Set) return waivedInput.has(k);
      if (Array.isArray(waivedInput)) return waivedInput.includes(k);
      return Boolean(waivedInput[k]);
    };
    const active = [];
    const waived = [];
    for (const f of (result.findings || [])) {
      if (isWaived(findingKey(f))) waived.push(f);
      else active.push(f);
    }
    if (!waived.length) return Object.assign({}, result, { waivedCount: 0, waivedFindings: [] });
    const scored = computeAuditScore(active, result.drc, waived.length);
    return Object.assign({}, result, {
      score: scored.score,
      verdict: scored.verdict,
      verdictText: scored.verdictText,
      verdictColor: scored.verdictColor,
      counts: scored.counts,
      waivedCount: waived.length,
      waivedFindings: waived,
      findings: active,
    });
  }

  function round2(n) {
    return Math.round((Number(n) || 0) * 100) / 100;
  }

  function parseCopperPolyList(rawPoly, scaleToMm) {
    const regs = [];
    if (!rawPoly) return regs;
    const src = (typeof rawPoly.getSource === 'function') ? rawPoly.getSource() : rawPoly;
    if (!Array.isArray(src)) return regs;
    // Detect array-of-rings vs single ring
    if (src.length && Array.isArray(src[0])) {
      const rings = src.map((r) => parsePolygonToRing(r, scaleToMm)).filter((r) => r.length >= 3);
      if (rings.length) regs.push({ rings, bbox: ringBbox(rings[0]) });
    } else {
      const ring = parsePolygonToRing(src, scaleToMm);
      if (ring.length >= 3) regs.push({ rings: [ring], bbox: ringBbox(ring) });
    }
    return regs;
  }

  function parsePadHoleMm(raw) {
    if (raw == null) return 0;
    if (typeof raw === 'number' && Number.isFinite(raw)) return Math.max(0, raw) * MIL_TO_MM;
    if (Array.isArray(raw)) {
      // EasyEDA Pro V4.1+ TPCB_PrimitivePadHole: ['ROUND', diaMil] 或 ['SLOT', wMil, lenMil]
      const nums = raw.slice(1).filter((v) => typeof v === 'number' && Number.isFinite(v) && v > 0);
      return nums.length ? Math.max(...nums) * MIL_TO_MM : 0;
    }
    if (typeof raw === 'object') {
      const v = raw.diameter ?? raw.holeDiameter ?? raw.d ?? raw.width ?? raw.size;
      if (typeof v === 'number' && Number.isFinite(v)) return Math.max(0, v) * MIL_TO_MM;
    }
    return 0;
  }

  function parsePadSizeMm(raw) {
    if (Array.isArray(raw)) {
      const w = typeof raw[1] === 'number' && Number.isFinite(raw[1]) ? Math.abs(raw[1]) * MIL_TO_MM : 0.6;
      const h = typeof raw[2] === 'number' && Number.isFinite(raw[2]) ? Math.abs(raw[2]) * MIL_TO_MM : w;
      if (w > 0 || h > 0) return [w || 0.6, h || w || 0.6];
    }
    return [0.6, 0.6];
  }

  async function extractBoardFromEda(edaRef, runDrc) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api) throw new Error('未检测到 eda 运行环境（请在嘉立创 EDA 专业版扩展内打开）');

    const safe = async (fn, fallback) => {
      try {
        const res = await fn();
        return (res == null) ? fallback : res;
      } catch (_) {
        return fallback;
      }
    };

    const pcbInfo = await safe(() => api.dmt_Pcb.getCurrentPcbInfo(), null);
    const boardName = (pcbInfo && pcbInfo.name) || '当前 PCB';

    const rawComps = await safe(() => api.pcb_PrimitiveComponent.getAll(), []);
    const components = [];
    const pads = [];
    const seenPadIds = new Set();

    for (const c of rawComps) {
      const cid = safeGet(c, 'getState_PrimitiveId', 'primitiveId');
      const des = String(safeGet(c, 'getState_Designator', 'designator') || '').trim();
      const name = String(safeGet(c, 'getState_Name', 'name') || '');
      const mpn = String(safeGet(c, 'getState_ManufacturerId', 'manufacturerId') || '');
      const other = safeGet(c, 'getState_OtherProperty', 'otherProperty') || {};
      const mfr = String(safeGet(c, 'getState_Manufacturer', 'manufacturer') || '');
      const supplierId = String(safeGet(c, 'getState_SupplierId', 'supplierId') || other['Supplier Part'] || '').trim();
      const fpObj = safeGet(c, 'getState_Footprint', 'footprint');
      const fpName = (fpObj && typeof fpObj === 'object') ? (fpObj.name || '') : String(fpObj || '');
      const val = String(other.Value || other.value || '');
      const tags = String(other['Device Tag'] || other.Tags || other.Category || '');
      const x = (Number(safeGet(c, 'getState_X', 'x')) || 0) * MIL_TO_MM;
      const y = (Number(safeGet(c, 'getState_Y', 'y')) || 0) * MIL_TO_MM;
      const layer = Number(safeGet(c, 'getState_Layer', 'layer')) || 1;
      const compObj = { id: cid, designator: des, name, mpn, mfr, supplierId, footprint: fpName, value: val, tags, x, y, layer, otherProperty: other };
      components.push(compObj);

      if (typeof c.getAllPins === 'function') {
        const pins = await safe(() => c.getAllPins(), []);
        for (const p of pins) {
          const pid = safeGet(p, 'getState_PrimitiveId', 'primitiveId');
          if (pid && seenPadIds.has(pid)) continue;
          if (pid) seenPadIds.add(pid);
          const padShape = safeGet(p, 'getState_Pad', 'pad');
          const [pw, ph] = parsePadSizeMm(padShape);
          const holeMm = parsePadHoleMm(safeGet(p, 'getState_HoleDiameter', 'holeDiameter') ?? safeGet(p, 'getState_Hole', 'hole'));
          pads.push({
            id: pid,
            designator: des,
            padNum: String(safeGet(p, 'getState_PadNumber', 'padNumber') || ''),
            net: String(safeGet(p, 'getState_Net', 'net') || '').trim(),
            x: (Number(safeGet(p, 'getState_X', 'x')) || 0) * MIL_TO_MM,
            y: (Number(safeGet(p, 'getState_Y', 'y')) || 0) * MIL_TO_MM,
            layer: Number(safeGet(p, 'getState_Layer', 'layer')) || layer,
            w: pw,
            h: ph,
            hole: holeMm,
          });
        }
      }
    }

    // Standalone pads (含 MH/NPTH 安装孔、测试焊盘与自定义独立焊盘)
    const rawPads = await safe(() => api.pcb_PrimitivePad.getAll(), []);
    for (const p of rawPads) {
      const pid = safeGet(p, 'getState_PrimitiveId', 'primitiveId');
      if (pid && seenPadIds.has(pid)) continue;
      if (pid) seenPadIds.add(pid);
      const [pw, ph] = parsePadSizeMm(safeGet(p, 'getState_Pad', 'pad'));
      const holeMm = parsePadHoleMm(safeGet(p, 'getState_HoleDiameter', 'holeDiameter') ?? safeGet(p, 'getState_Hole', 'hole'));
      pads.push({
        id: pid,
        designator: 'BOARD',
        padNum: String(safeGet(p, 'getState_PadNumber', 'padNumber') || ''),
        net: String(safeGet(p, 'getState_Net', 'net') || '').trim(),
        x: (Number(safeGet(p, 'getState_X', 'x')) || 0) * MIL_TO_MM,
        y: (Number(safeGet(p, 'getState_Y', 'y')) || 0) * MIL_TO_MM,
        layer: Number(safeGet(p, 'getState_Layer', 'layer')) || 12,
        w: pw,
        h: ph,
        hole: holeMm,
      });
    }

    const traces = [];
    const rawLines = await safe(() => api.pcb_PrimitiveLine.getAll(), []);
    for (const l of rawLines) {
      traces.push({
        id: safeGet(l, 'getState_PrimitiveId', 'primitiveId'),
        net: String(safeGet(l, 'getState_Net', 'net') || '').trim(),
        layer: Number(safeGet(l, 'getState_Layer', 'layer')) || 1,
        x1: (Number(safeGet(l, 'getState_StartX', 'startX')) || 0) * MIL_TO_MM,
        y1: (Number(safeGet(l, 'getState_StartY', 'startY')) || 0) * MIL_TO_MM,
        x2: (Number(safeGet(l, 'getState_EndX', 'endX')) || 0) * MIL_TO_MM,
        y2: (Number(safeGet(l, 'getState_EndY', 'endY')) || 0) * MIL_TO_MM,
        w: (Number(safeGet(l, 'getState_LineWidth', 'lineWidth')) || 0) * MIL_TO_MM,
        isArc: false,
      });
    }
    const rawArcs = await safe(() => api.pcb_PrimitiveArc.getAll(), []);
    for (const a of rawArcs) {
      const segs = flattenArc(
        safeGet(a, 'getState_PrimitiveId', 'primitiveId'),
        String(safeGet(a, 'getState_Net', 'net') || '').trim(),
        Number(safeGet(a, 'getState_Layer', 'layer')) || 1,
        (Number(safeGet(a, 'getState_StartX', 'startX')) || 0) * MIL_TO_MM,
        (Number(safeGet(a, 'getState_StartY', 'startY')) || 0) * MIL_TO_MM,
        (Number(safeGet(a, 'getState_EndX', 'endX')) || 0) * MIL_TO_MM,
        (Number(safeGet(a, 'getState_EndY', 'endY')) || 0) * MIL_TO_MM,
        Number(safeGet(a, 'getState_ArcAngle', 'arcAngle')) || 0,
        (Number(safeGet(a, 'getState_LineWidth', 'lineWidth')) || 0) * MIL_TO_MM
      );
      for (const s of segs) traces.push(s);
    }

    const vias = [];
    const rawVias = await safe(() => api.pcb_PrimitiveVia.getAll(), []);
    for (const v of rawVias) {
      vias.push({
        id: safeGet(v, 'getState_PrimitiveId', 'primitiveId'),
        net: String(safeGet(v, 'getState_Net', 'net') || '').trim(),
        x: (Number(safeGet(v, 'getState_X', 'x')) || 0) * MIL_TO_MM,
        y: (Number(safeGet(v, 'getState_Y', 'y')) || 0) * MIL_TO_MM,
        d: (Number(safeGet(v, 'getState_Diameter', 'diameter')) || 0) * MIL_TO_MM,
        hd: (Number(safeGet(v, 'getState_HoleDiameter', 'holeDiameter')) || 0) * MIL_TO_MM,
      });
    }

    // Copper regions from POUR, POURED, FILL, and keepouts from REGION
    const copperRegions = [];
    const keepouts = [];
    const rawPours = await safe(() => api.pcb_PrimitivePour.getAll(), []);
    const pourNetMap = new Map();
    for (const pr of rawPours) {
      const id = safeGet(pr, 'getState_PrimitiveId', 'primitiveId');
      const net = String(safeGet(pr, 'getState_Net', 'net') || '').trim();
      const layer = Number(safeGet(pr, 'getState_Layer', 'layer')) || 1;
      if (id) pourNetMap.set(id, net);
      const poly = safeGet(pr, 'getState_ComplexPolygon', 'complexPolygon');
      for (const r of parseCopperPolyList(poly, MIL_TO_MM)) copperRegions.push({ net, layer, kind: 'pour', rings: r.rings, bbox: r.bbox });
    }
    const rawPoured = await safe(() => api.pcb_PrimitivePoured.getAll(), []);
    for (const pd of rawPoured) {
      const pid = safeGet(pd, 'getState_PourPrimitiveId', 'pourPrimitiveId');
      const net = pourNetMap.get(pid) || '';
      const layer = Number(safeGet(pd, 'getState_Layer', 'layer')) || 1;
      const fills = safeGet(pd, 'getState_PourFills', 'pourFills') || [];
      for (const f of fills) {
        const path = (f && f.path) ? f.path : f;
        // EasyEDA Pro POURED.pourFill[*].path uses 10 mil (0.254 mm) units, matching .epcb2 raw format
        for (const r of parseCopperPolyList(path, MIL_TO_MM * 10)) copperRegions.push({ net, layer, kind: 'poured', rings: r.rings, bbox: r.bbox });
      }
    }
    if (api.pcb_PrimitiveFill && api.pcb_PrimitiveFill.getAll) {
      const rawFills = await safe(() => api.pcb_PrimitiveFill.getAll(), []);
      for (const fl of rawFills) {
        const net = String(safeGet(fl, 'getState_Net', 'net') || '').trim();
        const layer = Number(safeGet(fl, 'getState_Layer', 'layer')) || 1;
        const poly = safeGet(fl, 'getState_ComplexPolygon', 'complexPolygon') || safeGet(fl, 'getState_Polygon', 'polygon');
        for (const r of parseCopperPolyList(poly, MIL_TO_MM)) copperRegions.push({ net, layer, kind: 'fill', rings: r.rings, bbox: r.bbox });
      }
    }
    if (api.pcb_PrimitiveRegion && api.pcb_PrimitiveRegion.getAll) {
      const rawRegs = await safe(() => api.pcb_PrimitiveRegion.getAll(), []);
      for (const rg of rawRegs) {
        const layer = Number(safeGet(rg, 'getState_Layer', 'layer')) || 12;
        const poly = safeGet(rg, 'getState_ComplexPolygon', 'complexPolygon') || safeGet(rg, 'getState_Polygon', 'polygon');
        for (const r of parseCopperPolyList(poly, MIL_TO_MM)) keepouts.push({ layer, rings: r.rings, bbox: r.bbox });
      }
    }

    // Board outline bbox from Polylines on layer 11
    let outlineBbox = null;
    const rawPolys = await safe(() => api.pcb_PrimitivePolyline.getAll(), []);
    let ox0 = Infinity, oy0 = Infinity, ox1 = -Infinity, oy1 = -Infinity;
    for (const pl of rawPolys) {
      if (Number(safeGet(pl, 'getState_Layer', 'layer')) !== 11) continue;
      const poly = safeGet(pl, 'getState_Polygon', 'polygon');
      const src = (poly && typeof poly.getSource === 'function') ? poly.getSource() : poly;
      const ring = parsePolygonToRing(src, MIL_TO_MM);
      for (const pt of ring) {
        if (pt[0] < ox0) ox0 = pt[0];
        if (pt[1] < oy0) oy0 = pt[1];
        if (pt[0] > ox1) ox1 = pt[0];
        if (pt[1] > oy1) oy1 = pt[1];
      }
    }
    if (ox0 < ox1 && oy0 < oy1) outlineBbox = [ox0, oy0, ox1, oy1];

    // Active copper stackup order
    const layers = await safe(() => api.pcb_Layer.getAllLayers(), []);
    const stackupOrder = layers
      .filter((l) => l && l.layerStatus === 1 && (l.type === 'SIGNAL' || l.type === 'PLANE'))
      .map((l) => l.id);

    // Read-only schematic / board binding check (detects loose orphan schematics like Schematic1 vs Board1_1/Schematic1_1)
    let schematicMeta = null;
    try {
      const bds = (api.dmt_Board && api.dmt_Board.getAllBoardsInfo) ? await safe(() => api.dmt_Board.getAllBoardsInfo(), []) : [];
      const schs = (api.dmt_Schematic && api.dmt_Schematic.getAllSchematicsInfo) ? await safe(() => api.dmt_Schematic.getAllSchematicsInfo(), []) : [];
      if (Array.isArray(bds) && Array.isArray(schs) && (bds.length || schs.length)) {
        const linkedSchUuids = new Set();
        const unlinkedBoards = [];
        for (const b of bds) {
          const su = b && b.schematic && b.schematic.uuid;
          if (su) linkedSchUuids.add(su);
          else unlinkedBoards.push((b && (b.name || (b.pcb && b.pcb.name))) || 'PCB');
        }
        const orphanSchematics = schs
          .filter((s) => s && s.uuid && !linkedSchUuids.has(s.uuid))
          .map((s) => s.name || s.uuid.slice(0, 6));
        schematicMeta = { boardCount: bds.length, schematicCount: schs.length, orphanSchematics, unlinkedBoards };
      }
    } catch (_) {}

    // Supplement stackup & copper/keepouts from raw .epcb2 via getDocumentSource() when editor APIs miss them
    if (api.sys_FileManager && api.sys_FileManager.getDocumentSource) {
      const docSrc = await safe(() => api.sys_FileManager.getDocumentSource(), '');
      if (typeof docSrc === 'string' && docSrc.length > 0) {
        supplementFromDocumentSource(docSrc, { copperRegions, keepouts, stackupOrder });
      }
    }

    // Optional native strict DRC comparison (Fail-Closed: never treat undefined as 0 errors)
    let drc = { executed: false, count: null, summaries: [], error: null };
    if (runDrc !== false && api.pcb_Drc && api.pcb_Drc.check) {
      try {
        const res = await api.pcb_Drc.check(true, false, true);
        if (Array.isArray(res)) {
          let totalCount = 0;
          const summaries = [];
          for (const grp of res) {
            const c = (grp && typeof grp.count === 'number') ? grp.count : 1;
            totalCount += c;
            const gName = (grp && (grp.name || (Array.isArray(grp.title) ? grp.title.join(' ') : ''))) || 'DRC Error';
            let detail = '';
            try {
              const first = grp && grp.list && grp.list[0] && grp.list[0].list && grp.list[0].list[0];
              if (first && first.explanation && first.explanation.str) detail = ` — ${formatDrcExplanation(first.explanation)}`;
            } catch (_) {}
            summaries.push(`${gName} (${c})${detail}`);
          }
          drc = { executed: true, count: totalCount, summaries: summaries.slice(0, 8), error: null };
        } else if (res === true) {
          drc = { executed: true, count: 0, summaries: [], error: null };
        } else if (res === false) {
          drc = { executed: true, count: 1, summaries: ['原生严格 DRC 未通过（请在 DRC 面板查看明细）'], error: null };
        } else {
          drc = { executed: false, count: null, summaries: [], error: '当前画布未返回 DRC 结果（请手动运行一次 DRC）' };
        }
      } catch (e) {
        drc = { executed: false, count: null, summaries: [], error: String(e) };
      }
    }

    return {
      name: boardName,
      components,
      pads,
      traces,
      vias,
      copperRegions,
      keepouts,
      outlineBbox,
      stackupOrder,
      schematicMeta,
      drc,
    };
  }

  function supplementFromDocumentSource(docSrc, target) {
    const phys = [];
    const pourNet = new Map();
    const lines = docSrc.split(/\r?\n/);
    const needCopper = target.copperRegions.length === 0;
    const needKeepout = target.keepouts.length === 0;

    for (const raw of lines) {
      const sep = raw.indexOf('||');
      if (sep < 0) continue;
      let head, body;
      try {
        head = JSON.parse(raw.slice(0, sep));
        const bodyRaw = raw.slice(sep + 2).replace(/\|$/, '');
        body = JSON.parse(bodyRaw);
      } catch (_) {
        continue;
      }
      if (!head || !body) continue;
      const t = head.type;
      if (t === 'LAYER_PHYS' && typeof body.zIndex === 'number' && body.zIndex >= 1000) {
        try {
          const arr = JSON.parse(head.id);
          const lid = Array.isArray(arr) && typeof arr[1] === 'number' ? arr[1] : -1;
          if (lid === 1 || lid === 2 || (lid >= 15 && lid <= 46)) phys.push([body.zIndex, lid]);
        } catch (_) {}
      } else if (t === 'POUR' && needCopper) {
        const net = String(body.netName || '').trim();
        const layer = Number(body.layerId) || 1;
        if (head.id) pourNet.set(head.id, net);
        if (Array.isArray(body.path)) {
          const ring = parsePolygonToRing(body.path, MIL_TO_MM);
          if (ring.length >= 3) target.copperRegions.push({ net, layer, kind: 'pour', rings: [ring], bbox: ringBbox(ring) });
        }
      } else if (t === 'POURED' && needCopper) {
        const net = pourNet.get(body.pourId) || String(body.netName || '').trim();
        const layer = Number(body.layerId) || 1;
        const fills = Array.isArray(body.pourFill) ? body.pourFill : [];
        for (const pf of fills) {
          if (!pf || !Array.isArray(pf.path)) continue;
          // POURED.pourFill[*].path uses 10 mil (0.254 mm) units with [outer, hole1, ...] rings
          const scale10 = MIL_TO_MM * 10;
          if (Array.isArray(pf.path[0])) {
            const rings = pf.path.map((r) => parsePolygonToRing(r, scale10)).filter((r) => r.length >= 3);
            if (rings.length) target.copperRegions.push({ net, layer, kind: 'poured', rings, bbox: ringBbox(rings[0]) });
          } else {
            const ring = parsePolygonToRing(pf.path, scale10);
            if (ring.length >= 3) target.copperRegions.push({ net, layer, kind: 'poured', rings: [ring], bbox: ringBbox(ring) });
          }
        }
      } else if (t === 'FILL' && needCopper) {
        const net = String(body.netName || '').trim();
        const layer = Number(body.layerId) || 1;
        if (Array.isArray(body.path)) {
          const ring = parsePolygonToRing(body.path, MIL_TO_MM);
          if (ring.length >= 3) target.copperRegions.push({ net, layer, kind: 'fill', rings: [ring], bbox: ringBbox(ring) });
        }
      } else if (t === 'REGION' && needKeepout && /PROHIBIT/i.test(String(body.ruleType || ''))) {
        const layer = Number(body.layerId) || 12;
        if (Array.isArray(body.path)) {
          const ring = parsePolygonToRing(body.path, MIL_TO_MM);
          if (ring.length >= 3) target.keepouts.push({ layer, rings: [ring], bbox: ringBbox(ring) });
        }
      }
    }
    if (phys.length >= 2) {
      phys.sort((a, b) => a[0] - b[0]);
      target.stackupOrder.length = 0;
      for (const [, lid] of phys) target.stackupOrder.push(lid);
    }
  }

  function safeGet(obj, getterName, propName) {
    if (!obj) return undefined;
    try {
      if (typeof obj[getterName] === 'function') return obj[getterName]();
    } catch (_) {}
    return obj[propName];
  }

  async function focusFindingOnCanvas(finding, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api) return false;
    try {
      if (api.pcb_Net && api.pcb_Net.unhighlightAllNets) await api.pcb_Net.unhighlightAllNets();
      if (api.pcb_SelectControl && api.pcb_SelectControl.clearSelected) await api.pcb_SelectControl.clearSelected();
    } catch (_) {}
    const skipGndHighlight = finding.ruleId === 'POUR-02';
    for (const net of (finding.nets || []).slice(0, 4)) {
      if (skipGndHighlight && isGndNet(net)) continue;
      try {
        if (api.pcb_Net && api.pcb_Net.highlightNet) await api.pcb_Net.highlightNet(net);
      } catch (_) {}
    }
    const pids = (finding.targetPids || []).filter(Boolean);
    if (finding.ruleId === 'POUR-02' && finding._islandLayer && api.pcb_Layer && api.pcb_Layer.selectLayer) {
      try { await api.pcb_Layer.selectLayer(finding._islandLayer); } catch (_) {}
    }
    if (pids.length && api.pcb_SelectControl && api.pcb_SelectControl.doSelectPrimitives) {
      try {
        await api.pcb_SelectControl.doSelectPrimitives(pids);
        if (api.dmt_EditorControl && api.dmt_EditorControl.zoomToSelectedPrimitives) {
          await api.dmt_EditorControl.zoomToSelectedPrimitives();
        }
        return true;
      } catch (_) {}
    }
    if (finding.ruleId === 'POUR-02' && finding._islandBbox && api.dmt_EditorControl && api.dmt_EditorControl.zoomToRegion) {
      try {
        const [bx0, by0, bx1, by1] = finding._islandBbox;
        const pad = 2.0 / MIL_TO_MM;
        await api.dmt_EditorControl.zoomToRegion(bx0 / MIL_TO_MM - pad, by1 / MIL_TO_MM + pad, bx1 / MIL_TO_MM + pad, by0 / MIL_TO_MM - pad);
        return true;
      } catch (_) {}
    }
    if (finding.locationMm && api.dmt_EditorControl && api.dmt_EditorControl.zoomToRegion) {
      try {
        const [x, y] = finding.locationMm;
        const pad = 6 / MIL_TO_MM;
        await api.dmt_EditorControl.zoomToRegion(x / MIL_TO_MM - pad, y / MIL_TO_MM + pad, x / MIL_TO_MM + pad, y / MIL_TO_MM - pad);
        return true;
      } catch (_) {}
    }
    return false;
  }

  async function clearCanvasFocus(edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api) return;
    try { if (api.pcb_Net && api.pcb_Net.unhighlightAllNets) await api.pcb_Net.unhighlightAllNets(); } catch (_) {}
    try { if (api.pcb_SelectControl && api.pcb_SelectControl.clearSelected) await api.pcb_SelectControl.clearSelected(); } catch (_) {}
  }

  async function focusBomItemOnCanvas(item, board, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !item) return false;
    try {
      if (api.pcb_Net && api.pcb_Net.unhighlightAllNets) await api.pcb_Net.unhighlightAllNets();
      if (api.pcb_SelectControl && api.pcb_SelectControl.clearSelected) await api.pcb_SelectControl.clearSelected();
    } catch (_) {}
    const pids = (item.compIds || []).filter(Boolean);
    if (pids.length && api.pcb_SelectControl && api.pcb_SelectControl.doSelectPrimitives) {
      try {
        await api.pcb_SelectControl.doSelectPrimitives(pids);
        if (api.dmt_EditorControl && api.dmt_EditorControl.zoomToSelectedPrimitives) {
          await api.dmt_EditorControl.zoomToSelectedPrimitives();
        }
        return true;
      } catch (_) {}
    }
    const desSet = new Set(item.designators || []);
    const hits = ((board && board.components) || []).filter((c) => desSet.has(c.designator));
    if (hits.length && api.dmt_EditorControl && api.dmt_EditorControl.zoomToRegion) {
      try {
        const xs = hits.map((c) => c.x), ys = hits.map((c) => c.y);
        const pad = 5 / MIL_TO_MM;
        await api.dmt_EditorControl.zoomToRegion(
          Math.min(...xs) / MIL_TO_MM - pad,
          Math.max(...ys) / MIL_TO_MM + pad,
          Math.max(...xs) / MIL_TO_MM + pad,
          Math.min(...ys) / MIL_TO_MM - pad
        );
        return true;
      } catch (_) {}
    }
    return false;
  }

  function segToSegDist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) {
    const orient = (px, py, qx, qy, rx, ry) => (qy - py) * (rx - qx) - (qx - px) * (ry - qy);
    const onSeg = (px, py, qx, qy, rx, ry) => rx <= Math.max(px, qx) + 1e-9 && rx >= Math.min(px, qx) - 1e-9 && ry <= Math.max(py, qy) + 1e-9 && ry >= Math.min(py, qy) - 1e-9;
    const o1 = orient(ax1, ay1, ax2, ay2, bx1, by1), o2 = orient(ax1, ay1, ax2, ay2, bx2, by2);
    const o3 = orient(bx1, by1, bx2, by2, ax1, ay1), o4 = orient(bx1, by1, bx2, by2, ax2, ay2);
    if ((o1 * o2 < 0) && (o3 * o4 < 0)) return 0;
    if (Math.abs(o1) < 1e-9 && onSeg(ax1, ay1, ax2, ay2, bx1, by1)) return 0;
    if (Math.abs(o2) < 1e-9 && onSeg(ax1, ay1, ax2, ay2, bx2, by2)) return 0;
    if (Math.abs(o3) < 1e-9 && onSeg(bx1, by1, bx2, by2, ax1, ay1)) return 0;
    if (Math.abs(o4) < 1e-9 && onSeg(bx1, by1, bx2, by2, ax2, ay2)) return 0;
    const sa = { x1: ax1, y1: ay1, x2: ax2, y2: ay2 };
    const sb = { x1: bx1, y1: by1, x2: bx2, y2: by2 };
    return Math.min(
      pointToSegDist(ax1, ay1, sb),
      pointToSegDist(ax2, ay2, sb),
      pointToSegDist(bx1, by1, sa),
      pointToSegDist(bx2, by2, sa),
    );
  }

  function isSegClear(x1, y1, x2, y2, layer, net, widthMm, board, excludeDes, minClearMm) {
    const halfW = (widthMm || 0.3) * 0.5;
    const clr = (minClearMm == null ? 0.18 : minClearMm) + halfW;
    const seg = { x1, y1, x2, y2 };
    for (const p of (board.pads || [])) {
      if (excludeDes && (p.designator || p.des) === excludeDes) continue;
      if (p.net && net && p.net === net) continue;
      const isTht = p.layer === 12 || (p.hole && p.hole > 0);
      if (!isTht && p.layer != null && p.layer !== layer) continue;
      const pr = Math.max(p.w || 0.5, p.h || 0.5, p.hole || 0) * 0.5;
      if (pointToSegDist(p.x, p.y, seg) < clr + pr) return false;
    }
    for (const v of (board.vias || [])) {
      if (v.net && net && v.net === net) continue;
      if (pointToSegDist(v.x, v.y, seg) < clr + (v.d || 0.6) * 0.5) return false;
    }
    for (const t of (board.traces || [])) {
      if (t.layer !== layer) continue;
      if (t.net && net && t.net === net) continue;
      if (segToSegDist(x1, y1, x2, y2, t.x1, t.y1, t.x2, t.y2) < clr + (t.w || 0.2) * 0.5) return false;
    }
    return true;
  }

  function buildSerpentineBump(seg, heightMm, baseMm, side, board, minClearMm) {
    // 135° 高速蛇形等长包（优先 45° 梯形包，其次 135° 倒角长号包，绝不引入 90° 直角拐弯触发 HS-05！）
    const len = dist(seg.x1, seg.y1, seg.x2, seg.y2);
    if (len < baseMm + 0.6) return null;
    const ux = (seg.x2 - seg.x1) / len, uy = (seg.y2 - seg.y1) / len;
    const nx = -uy * side, ny = ux * side;
    const mid = len * 0.5;
    const s0 = mid - baseMm * 0.5;
    const s1 = mid + baseMm * 0.5;
    const p1 = [seg.x1 + ux * s0, seg.y1 + uy * s0];
    const p4 = [seg.x1 + ux * s1, seg.y1 + uy * s1];

    let innerPts = null;
    let addedMm = 0;
    let effHeight = heightMm;
    if (baseMm >= 2 * heightMm + 0.30) {
      // 标准 45° 梯形包：4 个 135° 钝角，仅 3 段凸包
      const p2 = [p1[0] + ux * heightMm + nx * heightMm, p1[1] + uy * heightMm + ny * heightMm];
      const p3 = [p4[0] - ux * heightMm + nx * heightMm, p4[1] - uy * heightMm + ny * heightMm];
      innerPts = [p1, p2, p3, p4];
      addedMm = round2((2 * Math.SQRT2 - 2) * heightMm);
    } else {
      const ch = Math.min(0.28, heightMm * 0.36, (baseMm - 0.30) * 0.25);
      if (ch >= 0.14 && heightMm - 2 * ch >= 0.14 && baseMm - 4 * ch >= 0.24) {
        // 135° 倒角长号包：全部 8 处拐角严格 135°
        const q1 = [p1[0] + ux * ch + nx * ch, p1[1] + uy * ch + ny * ch];
        const q2 = [p1[0] + ux * ch + nx * (heightMm - ch), p1[1] + uy * ch + ny * (heightMm - ch)];
        const q3 = [p1[0] + ux * (2 * ch) + nx * heightMm, p1[1] + uy * (2 * ch) + ny * heightMm];
        const q4 = [p4[0] - ux * (2 * ch) + nx * heightMm, p4[1] - uy * (2 * ch) + ny * heightMm];
        const q5 = [p4[0] - ux * ch + nx * (heightMm - ch), p4[1] - uy * ch + ny * (heightMm - ch)];
        const q6 = [p4[0] - ux * ch + nx * ch, p4[1] - uy * ch + ny * ch];
        innerPts = [p1, q1, q2, q3, q4, q5, q6, p4];
        addedMm = round2(2 * heightMm - 4 * (2 - Math.SQRT2) * ch);
      } else {
        const hEff = Math.min(heightMm, (baseMm - 0.30) * 0.5);
        if (hEff < 0.22) return null;
        effHeight = hEff;
        const p2 = [p1[0] + ux * hEff + nx * hEff, p1[1] + uy * hEff + ny * hEff];
        const p3 = [p4[0] - ux * hEff + nx * hEff, p4[1] - uy * hEff + ny * hEff];
        innerPts = [p1, p2, p3, p4];
        addedMm = round2((2 * Math.SQRT2 - 2) * hEff);
      }
    }
    if (!innerPts || addedMm < 0.15) return null;

    const bb = board.outlineBbox;
    if (bb) {
      for (const [qx, qy] of innerPts) {
        if (qx < bb[0] + 0.55 || qx > bb[2] - 0.55 || qy < bb[1] + 0.55 || qy > bb[3] - 0.55) return null;
      }
    }
    const checkBoard = Object.assign({}, board, {
      traces: (board.traces || []).filter((t) => t.id !== seg.id),
    });
    const w = seg.w || 0.20;
    const bumpSegs = [];
    for (let i = 0; i < innerPts.length - 1; i++) {
      bumpSegs.push([innerPts[i][0], innerPts[i][1], innerPts[i + 1][0], innerPts[i + 1][1]]);
    }
    for (const [ax, ay, bx, by] of bumpSegs) {
      if (!isSegClear(ax, ay, bx, by, seg.layer, seg.net, w, checkBoard, null, minClearMm == null ? 0.20 : minClearMm)) {
        return null;
      }
    }
    const fullSegs = [[seg.x1, seg.y1, p1[0], p1[1]]].concat(bumpSegs, [[p4[0], p4[1], seg.x2, seg.y2]]);
    return {
      addedMm,
      side,
      heightMm: round2(effHeight),
      baseMm: round2(baseMm),
      segs: fullSegs,
    };
  }

  function buildCapRouteOptions(px, py, dx, dy, layer, net, board, excludeDes) {
    const candidates = [
      [[px, py, dx, dy]],
      [[px, py, dx, py], [dx, py, dx, dy]],
      [[px, py, px, dy], [px, dy, dx, dy]],
    ];
    for (const segs of candidates) {
      const clean = segs.filter(([a, b, c, d]) => dist(a, b, c, d) > 0.05);
      if (clean.length && clean.every(([a, b, c, d]) => isSegClear(a, b, c, d, layer, net, 0.30, board, excludeDes, 0.16))) {
        return clean;
      }
    }
    return null;
  }

  function findSafeSpotsNear(tx, ty, radiiMm, board, minClearMm, excludeDes, maxCount, targetLayer) {
    const pads = board.pads || [];
    const vias = board.vias || [];
    const comps = board.components || [];
    const traces = board.traces || [];
    const bb = board.outlineBbox;
    const angles = minClearMm < 0.7 ? 24 : 12;
    const out = [];
    const seen = new Set();
    const cap = maxCount || 8;
    const isMhComp = (c) => /^(MH|MNT)\d*$/i.test(c.designator || '') || /mount.?hole|mounting.?hole|安装孔|螺丝孔|定位孔|npth/i.test((c.name || '') + ' ' + (c.footprint || ''));
    const isMhPad = (p) => /^(MH|H|MNT|HOLE|NPTH)\d*$/i.test(p.padNum || '') || (p.hole && p.hole >= 1.5) || ((p.designator || p.des) === 'BOARD' && p.layer === 12 && !p.net && Math.max(p.w || 0, p.h || 0) >= 3.5);
    for (const r of radiiMm) {
      const nAng = r === 0 ? 1 : angles;
      for (let k = 0; k < nAng; k++) {
        const ang = (Math.PI * 2 * k) / nAng;
        const cx = tx + Math.cos(ang) * r;
        const cy = ty + Math.sin(ang) * r;
        const kx = round2(cx), ky = round2(cy);
        const sKey = `${kx}:${ky}`;
        if (seen.has(sKey)) continue;
        seen.add(sKey);
        if (bb) {
          if (cx < bb[0] + 0.9 || cx > bb[2] - 0.9 || cy < bb[1] + 0.9 || cy > bb[3] - 0.9) continue;
        }
        let ok = true;
        for (const p of pads) {
          if (excludeDes && (p.designator || p.des) === excludeDes) continue;
          const isTht = p.layer === 12 || (p.hole && p.hole > 0);
          if (targetLayer != null && !isTht && p.layer != null && p.layer !== targetLayer) continue;
          const pr = Math.max(p.w || 0.5, p.h || 0.5, p.hole || 0) * 0.5;
          const extra = isMhPad(p) ? 1.2 : 0;
          if (dist(cx, cy, p.x, p.y) < minClearMm + pr + extra) { ok = false; break; }
        }
        if (!ok) continue;
        for (const c of comps) {
          if (isMhComp(c) && dist(cx, cy, c.x, c.y) < 3.8) { ok = false; break; }
        }
        if (!ok) continue;
        for (const v of vias) {
          if (dist(cx, cy, v.x, v.y) < minClearMm + (v.d || 0.6) * 0.5) { ok = false; break; }
        }
        if (!ok) continue;
        if (minClearMm >= 1.2) {
          for (const c of comps) {
            if (excludeDes && c.designator === excludeDes) continue;
            if (targetLayer != null && c.layer != null && c.layer !== 12 && c.layer !== targetLayer) continue;
            if (dist(cx, cy, c.x, c.y) < minClearMm) { ok = false; break; }
          }
          if (!ok) continue;
        } else {
          for (const t of traces) {
            if (isGndNet(t.net)) continue;
            if (targetLayer != null && t.layer != null && t.layer !== targetLayer) continue;
            if (pointToSegDist(cx, cy, t) < minClearMm + (t.w || 0.2) * 0.5) { ok = false; break; }
          }
          if (!ok) continue;
        }
        out.push([kx, ky]);
        if (out.length >= cap) return out;
      }
    }
    return out;
  }

  function isViaSpotDfmClean(vx, vy, board, extraVias, minPadGapMm, minViaGapMm, viaOuterDiaMm) {
    const vr = (viaOuterDiaMm || 0.55) * 0.5;
    const padGap = minPadGapMm == null ? 0.25 : minPadGapMm;
    const viaGap = minViaGapMm == null ? 0.30 : minViaGapMm;
    const bb = board && board.outlineBbox;
    if (bb) {
      if (vx < bb[0] + 0.8 || vx > bb[2] - 0.8 || vy < bb[1] + 0.8 || vy > bb[3] - 0.8) return false;
    }
    for (const p of ((board && board.pads) || [])) {
      const pr = Math.hypot(p.w || 0.6, p.h || 0.6) * 0.5;
      const hr = (p.hole || 0) * 0.5;
      if (dist(vx, vy, p.x, p.y) < vr + Math.max(pr, hr) + padGap) return false;
    }
    const allVias = ((board && board.vias) || []).concat(extraVias || []);
    for (const v of allVias) {
      if (dist(vx, vy, v.x, v.y) < vr + (v.d || 0.55) * 0.5 + viaGap) return false;
    }
    return true;
  }

  function buildThermalViaSpots(tp, board, maxCount) {
    if (!tp || !tp.w || !tp.h) return [];
    const cap = maxCount || 5;
    const inset = 0.55; // 0.55 mm 内缩确保 Ø0.55 mm 过孔铜环完全落在散热焊盘内
    const dx = tp.w * 0.5 - inset;
    const dy = tp.h * 0.5 - inset;
    const cands = [[tp.x, tp.y]];
    if (dx >= 0.45 && dy >= 0.45) {
      cands.push([tp.x - dx, tp.y - dy], [tp.x + dx, tp.y - dy], [tp.x - dx, tp.y + dy], [tp.x + dx, tp.y + dy]);
    } else if (dx >= 0.45) {
      cands.push([tp.x - dx, tp.y], [tp.x + dx, tp.y]);
    } else if (dy >= 0.45) {
      cands.push([tp.x, tp.y - dy], [tp.x, tp.y + dy]);
    }
    const viaR = 0.275;
    const pads = (board && board.pads) || [];
    const vias = (board && board.vias) || [];
    const traces = (board && board.traces) || [];
    const placed = [];
    for (const [cx, cy] of cands) {
      let ok = true;
      for (const p of pads) {
        if (Math.abs(p.x - tp.x) < 0.05 && Math.abs(p.y - tp.y) < 0.05 && p.layer === tp.layer) continue;
        const pr = Math.max(p.w || 0.5, p.h || 0.5, p.hole || 0) * 0.5;
        if (dist(cx, cy, p.x, p.y) < viaR + pr + 0.25) { ok = false; break; }
      }
      if (!ok) continue;
      for (const v of vias) {
        if (dist(cx, cy, v.x, v.y) < viaR + (v.d || 0.55) * 0.5 + 0.25) { ok = false; break; }
      }
      if (!ok) continue;
      for (const prev of placed) {
        if (dist(cx, cy, prev[0], prev[1]) < 0.80) { ok = false; break; }
      }
      if (!ok) continue;
      for (const t of traces) {
        if (isGndNet(t.net)) continue;
        if (pointToSegDist(cx, cy, t) < viaR + (t.w || 0.2) * 0.5 + 0.22) { ok = false; break; }
      }
      if (!ok) continue;
      placed.push([round2(cx), round2(cy)]);
      if (placed.length >= cap) break;
    }
    return placed;
  }

  function findNearbyBlockers(cx, cy, radiusMm, board) {
    const netHits = new Map();
    const compHits = new Set();
    for (const t of ((board && board.traces) || [])) {
      if (!t.net) continue;
      if (pointToSegDist(cx, cy, t) <= radiusMm) {
        const k = `L${t.layer}:${t.net}`;
        netHits.set(k, (netHits.get(k) || 0) + 1);
      }
    }
    for (const c of ((board && board.components) || [])) {
      if (c.designator && dist(cx, cy, c.x, c.y) <= radiusMm + 1.0) compHits.add(c.designator);
    }
    const topNets = Array.from(netHits.entries()).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([k]) => k);
    const topComps = Array.from(compHits).slice(0, 4);
    const parts = [];
    if (topNets.length) parts.push(`走线 ${topNets.join('、')}`);
    if (topComps.length) parts.push(`器件 ${topComps.join('、')}`);
    return parts.join('；');
  }

  function findSafeSpotNear(tx, ty, radiiMm, board, minClearMm, excludeDes) {
    const list = findSafeSpotsNear(tx, ty, radiiMm, board, minClearMm, excludeDes, 1);
    return list.length ? list[0] : null;
  }

  function formatDrcExplanation(expl) {
    if (!expl || !expl.str) return '';
    let s = String(expl.str);
    const p = expl.param || expl.params || null;
    if (p && typeof p === 'object') {
      s = s.replace(/\{([^}]+)\}/g, (m, k) => (p[k] != null ? String(p[k]) : m));
    }
    return s.slice(0, 90);
  }

  function summarizeDrcRaw(res) {
    if (Array.isArray(res)) {
      let totalCount = 0;
      const summaries = [];
      for (const grp of res) {
        const c = (grp && typeof grp.count === 'number') ? grp.count : 1;
        totalCount += c;
        const gName = (grp && (grp.name || (Array.isArray(grp.title) ? grp.title.join(' ') : ''))) || 'DRC Error';
        let detail = '';
        try {
          const first = grp && grp.list && grp.list[0] && grp.list[0].list && grp.list[0].list[0];
          if (first && first.explanation && first.explanation.str) detail = ` — ${formatDrcExplanation(first.explanation)}`;
        } catch (_) {}
        summaries.push(`${gName} (${c})${detail}`);
      }
      return { executed: true, count: totalCount, summaries: summaries.slice(0, 8), error: null };
    }
    if (res === true) return { executed: true, count: 0, summaries: [], error: null };
    if (res === false) return { executed: true, count: 1, summaries: ['原生严格 DRC 未通过'], error: null };
    return { executed: false, count: null, summaries: [], error: '当前画布未返回 DRC 结果' };
  }

  async function checkDrcCount(api) {
    if (!api.pcb_Drc || !api.pcb_Drc.check) return null;
    try {
      const res = await api.pcb_Drc.check(true, false, true);
      const s = summarizeDrcRaw(res);
      return s.executed ? s : null;
    } catch (_) {
      return null;
    }
  }

  async function rollbackGroup(api, group) {
    if (group.createdCompIds && group.createdCompIds.length && api.pcb_PrimitiveComponent && api.pcb_PrimitiveComponent.delete) {
      try { await api.pcb_PrimitiveComponent.delete(group.createdCompIds); } catch (_) {
        for (const cid of group.createdCompIds) { try { await api.pcb_PrimitiveComponent.delete([cid]); } catch (_) {} }
      }
    }
    if (group.createdLineIds && group.createdLineIds.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.delete) {
      try { await api.pcb_PrimitiveLine.delete(group.createdLineIds); } catch (_) {
        for (const lid of group.createdLineIds) { try { await api.pcb_PrimitiveLine.delete([lid]); } catch (_) {} }
      }
    }
    if (group.createdViaIds && group.createdViaIds.length && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.delete) {
      try { await api.pcb_PrimitiveVia.delete(group.createdViaIds); } catch (_) {
        for (const vid of group.createdViaIds) { try { await api.pcb_PrimitiveVia.delete([vid]); } catch (_) {} }
      }
    }
    const recreatedLines = [];
    if (group.deletedLines && group.deletedLines.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.create) {
      for (const ln of group.deletedLines) {
        try {
          const rln = await api.pcb_PrimitiveLine.create(ln.net, ln.layer, ln.x1 / MIL_TO_MM, ln.y1 / MIL_TO_MM, ln.x2 / MIL_TO_MM, ln.y2 / MIL_TO_MM, (ln.w || 0.25) / MIL_TO_MM);
          const nid = safeGet(rln, 'getState_PrimitiveId', 'primitiveId') || (typeof rln === 'string' ? rln : null);
          if (nid) recreatedLines.push(Object.assign({}, ln, { id: nid }));
        } catch (_) {}
      }
    }
    if (group.movedComponents && group.movedComponents.length && api.pcb_PrimitiveComponent && api.pcb_PrimitiveComponent.modify) {
      for (const m of group.movedComponents) {
        try {
          const restore = { x: m.fromX, y: m.fromY, rotation: m.fromRot };
          if (m.fromLayer != null) restore.layer = m.fromLayer;
          if (m.wasLocked) restore.primitiveLock = true;
          await api.pcb_PrimitiveComponent.modify(m.id, restore);
        } catch (_) {}
      }
    }
    if (group.modifiedLines && group.modifiedLines.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.modify) {
      for (const ml of group.modifiedLines) {
        try { await api.pcb_PrimitiveLine.modify(ml.id, { lineWidth: ml.fromWidthMil }); } catch (_) {}
      }
    }
    if (group.modifiedVias && group.modifiedVias.length && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.modify) {
      for (const mv of group.modifiedVias) {
        try { await api.pcb_PrimitiveVia.modify(mv.id, { holeDiameter: mv.fromHoleMil, diameter: mv.fromDiaMil }); } catch (_) {}
      }
    }
    if (group.modifiedPours && group.modifiedPours.length && api.pcb_PrimitivePour && api.pcb_PrimitivePour.modify) {
      for (const mp of group.modifiedPours) {
        try { await api.pcb_PrimitivePour.modify(mp.id, { preserveSilos: mp.fromPreserveSilos }); } catch (_) {}
      }
    }
    return { recreatedLines };
  }

  async function applyPreviewFixes(result, board, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api) throw new Error('请在嘉立创 EDA 专业版编辑器内运行试修。');

    const initDrc = await checkDrcCount(api);
    const startDrcCount = initDrc ? initDrc.count : (result && result.drc ? result.drc.count : null);
    let currDrcCount = startDrcCount;
    let currDrcSummaries = initDrc ? initDrc.summaries : ((result && result.drc && result.drc.summaries) || []);

    const tx = {
      createdCompIds: [],
      createdViaIds: [],
      createdLineIds: [],
      deletedLines: [],
      movedComponents: [],
      modifiedPours: [],
      modifiedLines: [],
      modifiedVias: [],
      rebuiltPours: false,
      actions: [],
      skipped: [],
      attempts: [],
      drcBefore: currDrcCount,
      drcAfter: currDrcCount,
      drcAfterSummaries: currDrcSummaries,
    };

    const findings = (result && result.findings) || [];

    // 1. HS-02: 多候选避障扫描补 GND 回流过孔（密排/4层板放宽至 0.42 mm × 24 角 + 0.30/0.55 mm 经济工艺过孔，实时 DRC 门禁）
    const hs02 = findings.filter((f) => f.ruleId === 'HS-02' && f.locationMm).slice(0, 6);
    if (hs02.length && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.create) {
      for (const f of hs02) {
        const [vx, vy] = f.locationMm;
        const spots = findSafeSpotsNear(vx, vy, [0.85, 1.15, 1.5, 1.9, 2.35], board, 0.42, null, 8);
        let solved = false;
        for (const spot of spots) {
          try {
            const via = await api.pcb_PrimitiveVia.create('GND', spot[0] / MIL_TO_MM, spot[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.55 / MIL_TO_MM);
            const vid = safeGet(via, 'getState_PrimitiveId', 'primitiveId') || (typeof via === 'string' ? via : null);
            if (!vid) continue;
            const chk = await checkDrcCount(api);
            if (chk && currDrcCount != null && chk.count > currDrcCount) {
              if (api.pcb_PrimitiveVia.delete) await api.pcb_PrimitiveVia.delete([vid]);
              tx.attempts.push(`HS-02 @ (${spot[0]}, ${spot[1]}): DRC ${currDrcCount}→${chk.count} 回退`);
              continue;
            }
            if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
            tx.createdViaIds.push(vid);
            tx.actions.push(`[策略: 避障补孔] ${f.target} 补 GND 回流孔 @ (${spot[0]}, ${spot[1]}) mm`);
            solved = true;
            break;
          } catch (_) {}
        }
        if (!solved) tx.skipped.push(`HS-02 ${f.target}：已试 ${spots.length} 个候选点均冲突，未打孔`);
      }
    }

    // 1.15 THM-01: 大面积 GND 散热焊盘内自动打散热过孔阵列（Ø0.30/0.55 mm，逐孔 DRC 门禁）
    const thm01 = findings.filter((f) => f.ruleId === 'THM-01' && f._thmPad).slice(0, 6);
    if (thm01.length && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.create) {
      for (const f of thm01) {
        const tp = f._thmPad;
        const maxVias = Math.min(tp.w, tp.h) >= 3.0 ? 5 : 4;
        const spots = buildThermalViaSpots(tp, board, maxVias);
        const added = [];
        for (const spot of spots) {
          try {
            const via = await api.pcb_PrimitiveVia.create(tp.net || 'GND', spot[0] / MIL_TO_MM, spot[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.55 / MIL_TO_MM);
            const vid = safeGet(via, 'getState_PrimitiveId', 'primitiveId') || (typeof via === 'string' ? via : null);
            if (!vid) continue;
            const chk = await checkDrcCount(api);
            if (chk && currDrcCount != null && chk.count > currDrcCount) {
              if (api.pcb_PrimitiveVia.delete) await api.pcb_PrimitiveVia.delete([vid]);
              tx.attempts.push(`THM-01 ${f.target} @ (${spot[0]}, ${spot[1]}): DRC ${currDrcCount}→${chk.count} 回退`);
              continue;
            }
            if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
            tx.createdViaIds.push(vid);
            added.push(spot);
          } catch (_) {}
        }
        if (added.length) {
          tx.actions.push(`[策略: 散热过孔] ${f.target} 焊盘内打 ${added.length} 颗 Ø0.30/0.55 mm ${tp.net || 'GND'} 过孔（非塞孔工艺下单请勾选「过孔盖油」防漏锡）`);
        } else {
          tx.skipped.push(`THM-01 ${f.target}：盘内无满足 DRC/异网间距的孔位（${spots.length} 处候选），未打孔`);
        }
      }
    }

    // 1.18 HS-05: 90°/锐角拐角自动切 45° 倒角（仅无焊盘/过孔拐角，DRC 门禁可完整还原）
    const hs05Bends = findings.filter((f) => f.ruleId === 'HS-05' && f._bend).slice(0, 6);
    if (hs05Bends.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.create && api.pcb_PrimitiveLine.delete) {
      for (const f of hs05Bends) {
        const b = f._bend;
        if (!b.s1.id || !b.s2.id || b.s1.isArc || b.s2.isArc || b.l1 < 0.6 || b.l2 < 0.6) {
          tx.skipped.push(`HS-05 ${f.target}：线段过短或含圆弧，未自动倒角`);
          continue;
        }
        const cornerBlocked = (board.pads || []).some((p) => dist(b.px, b.py, p.x, p.y) < Math.max(p.w || 0.5, p.h || 0.5) * 0.5 + 0.15)
          || (board.vias || []).some((v) => dist(b.px, b.py, v.x, v.y) < (v.d || 0.55) * 0.5 + 0.15);
        if (cornerBlocked) {
          tx.skipped.push(`HS-05 ${f.target}：拐角压焊盘/过孔，保留原走线`);
          continue;
        }
        const d = Math.min(0.45, b.l1 * 0.32, b.l2 * 0.32);
        if (d < 0.20) continue;
        const c1x = b.px + ((b.ex1 - b.px) / b.l1) * d, c1y = b.py + ((b.ey1 - b.py) / b.l1) * d;
        const c2x = b.px + ((b.ex2 - b.px) / b.l2) * d, c2y = b.py + ((b.ey2 - b.py) / b.l2) * d;
        if (!isSegClear(c1x, c1y, c2x, c2y, b.s1.layer, b.s1.net, b.s1.w, board, null, 0.18)) {
          tx.skipped.push(`HS-05 ${f.target}：45° 倒角斜线间距不足，未改动`);
          continue;
        }
        const grp = { createdViaIds: [], createdLineIds: [], deletedLines: [Object.assign({}, b.s1), Object.assign({}, b.s2)], movedComponents: [], modifiedLines: [], modifiedPours: [] };
        try {
          await api.pcb_PrimitiveLine.delete([b.s1.id, b.s2.id]);
          const wMil = (b.s1.w || 0.2) / MIL_TO_MM;
          const segDefs = [
            [b.ex1, b.ey1, c1x, c1y],
            [c1x, c1y, c2x, c2y],
            [c2x, c2y, b.ex2, b.ey2],
          ];
          let okCreate = true;
          for (const [xa, ya, xb, yb] of segDefs) {
            const nl = await api.pcb_PrimitiveLine.create(b.s1.net, b.s1.layer, xa / MIL_TO_MM, ya / MIL_TO_MM, xb / MIL_TO_MM, yb / MIL_TO_MM, wMil);
            const lid = safeGet(nl, 'getState_PrimitiveId', 'primitiveId') || (typeof nl === 'string' ? nl : null);
            if (!lid) { okCreate = false; break; }
            grp.createdLineIds.push(lid);
          }
          const chk = okCreate ? await checkDrcCount(api) : null;
          if (!okCreate || (chk && currDrcCount != null && chk.count > currDrcCount)) {
            await rollbackGroup(api, grp);
            tx.attempts.push(`HS-05 ${f.target} 倒角回退${chk ? ` (DRC ${currDrcCount}→${chk.count})` : ' (图元创建失败)'}`);
            continue;
          }
          if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
          tx.deletedLines.push(...grp.deletedLines);
          tx.createdLineIds.push(...grp.createdLineIds);
          tx.actions.push(`[策略: 45°倒角] ${b.s1.net} 拐角 @ (${round2(b.px)}, ${round2(b.py)}) mm 已切 45° 斜角（退距 ${d.toFixed(2)} mm）`);
        } catch (_) {
          await rollbackGroup(api, grp);
          tx.attempts.push(`HS-05 ${f.target} 倒角异常已回退`);
        }
      }
    }

    // 1.19 HS-06: 删除已核实的孤立悬挂残桩 Stub（仅限 ≤ 5.0 mm 且一端已接入同网走线/焊盘/过孔的真残桩，绝不误删整段独立走线；DRC 门禁可重建还原）
    const hs06Stubs = findings.filter((f) => f.ruleId === 'HS-06' && f._stubLine && f._stubLine.id && !f._stubLine.isArc).slice(0, 6);
    if (hs06Stubs.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.delete) {
      const isEndAnchored = (ex, ey, st) => {
        for (const p of (board.pads || [])) {
          if (p.net !== st.net) continue;
          const tol = Math.max(p.w || 0.6, p.h || 0.6) * 0.75 + 0.35;
          if (dist(ex, ey, p.x, p.y) <= tol) return true;
        }
        for (const v of (board.vias || [])) {
          if (v.net === st.net && dist(ex, ey, v.x, v.y) <= Math.max(v.d || 0.6, 0.6) + 0.35) return true;
        }
        for (const o of (board.traces || [])) {
          if (o === st || o.id === st.id || o.net !== st.net || o.layer !== st.layer) continue;
          if (pointToSegDist(ex, ey, o) <= Math.max(o.w || 0.2, st.w || 0.2, 0.25) + 0.25) return true;
        }
        return false;
      };
      for (const f of hs06Stubs) {
        const st = f._stubLine;
        const sLen = dist(st.x1, st.y1, st.x2, st.y2);
        const a1 = isEndAnchored(st.x1, st.y1, st);
        const a2 = isEndAnchored(st.x2, st.y2, st);
        if (sLen > 5.0 || (a1 === a2)) {
          tx.skipped.push(`HS-06 ${f.target}：长度 ${sLen.toFixed(1)} mm 或两端未形成单端支桩（防止误删整段信号线），未删除`);
          continue;
        }
        const grp = { createdViaIds: [], createdLineIds: [], deletedLines: [Object.assign({}, st)], movedComponents: [], modifiedLines: [], modifiedPours: [] };
        try {
          await api.pcb_PrimitiveLine.delete([st.id]);
          const chk = await checkDrcCount(api);
          if (chk && currDrcCount != null && chk.count > currDrcCount) {
            await rollbackGroup(api, grp);
            tx.attempts.push(`HS-06 ${f.target} 删除残桩: DRC ${currDrcCount}→${chk.count} 已还原`);
            continue;
          }
          if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
          tx.deletedLines.push(Object.assign({}, st));
          tx.actions.push(`[策略: 清理残桩] 已删除 ${st.net} 孤立残桩（${sLen.toFixed(2)} mm）`);
        } catch (_) {
          await rollbackGroup(api, grp);
        }
      }
    }

    // 1.2 HS-08: 主电源干路过细 (<0.25 mm) 逐段渐进安全加粗（0.50 → 0.40 → 0.30 → 0.26 mm，每段 DRC 门禁）
    const hs08Thin = findings.filter((f) => f.ruleId === 'HS-08' && f.category === 'power' && f.nets && f.nets.length);
    if (hs08Thin.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.modify) {
      const targetNets = new Set(hs08Thin.map((f) => f.nets[0]));
      for (const pNet of targetNets) {
        const thinSegs = (board.traces || []).filter((t) => t.id && !t.isArc && t.net === pNet && t.w > 0 && t.w < 0.25 && dist(t.x1, t.y1, t.x2, t.y2) >= 2.0).slice(0, 40);
        let widenedCount = 0;
        let maxNewW = 0;
        let blockedCount = 0;
        for (const seg of thinSegs) {
          const origWMil = seg.w / MIL_TO_MM;
          let segDone = false;
          for (const targetMm of [0.50, 0.40, 0.30, 0.26]) {
            if (targetMm <= seg.w + 0.01) continue;
            try {
              await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: targetMm / MIL_TO_MM });
              const chk = await checkDrcCount(api);
              if (chk && currDrcCount != null && chk.count > currDrcCount) {
                await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: origWMil });
                continue;
              }
              if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
              tx.modifiedLines.push({ id: seg.id, net: pNet, fromWidthMil: origWMil, toWidthMm: targetMm });
              widenedCount++;
              if (targetMm > maxNewW) maxNewW = targetMm;
              segDone = true;
              break;
            } catch (_) {
              try { await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: origWMil }); } catch (_) {}
            }
          }
          if (!segDone) blockedCount++;
        }
        if (widenedCount > 0) {
          tx.actions.push(`[策略: 电源加粗] ${pNet} 共 ${widenedCount}/${thinSegs.length} 段过细干路已安全加粗至最高 ${maxNewW.toFixed(2)} mm（未恶化 DRC${blockedCount ? `，${blockedCount} 段受间距限制保留` : ''}）`);
        } else if (thinSegs.length) {
          tx.skipped.push(`HS-08 ${pNet}：${thinSegs.length} 段过细干路加粗至 ≥0.26 mm 均触发间距冲突，已保留原宽`);
        }
      }
    }

    // 1.25 JLC-02: 过小过孔按嘉立创经济工艺门槛安全放大（2层 0.30/0.50→0.30/0.45 mm，4层 0.20/0.40→0.20/0.35 mm，每颗 DRC 护卫）
    const jlc02F = findings.find((f) => f.ruleId === 'JLC-02' && f._undersizedVias && f._undersizedVias.vias.length);
    if (jlc02F && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.modify) {
      const cfg = jlc02F._undersizedVias;
      let upgradedV = 0, blockedV = 0;
      const candPairs = [[cfg.targetDrillMm, cfg.targetDiaMm]];
      if (cfg.compactDiaMm && cfg.compactDiaMm < cfg.targetDiaMm - 0.01) candPairs.push([cfg.targetDrillMm, cfg.compactDiaMm]);
      for (const v of cfg.vias) {
        if (!v.id) continue;
        const origHoleMil = (v.hd || 0.2) / MIL_TO_MM;
        const origDiaMil = (v.d || 0.35) / MIL_TO_MM;
        let ok = false;
        for (const [tDrill, tDia] of candPairs) {
          const nextHoleMil = Math.max(origHoleMil, tDrill / MIL_TO_MM);
          const nextDiaMil = Math.max(origDiaMil, tDia / MIL_TO_MM);
          try {
            await api.pcb_PrimitiveVia.modify(v.id, { holeDiameter: nextHoleMil, diameter: nextDiaMil });
            const chk = await checkDrcCount(api);
            if (chk && currDrcCount != null && chk.count > currDrcCount) {
              await api.pcb_PrimitiveVia.modify(v.id, { holeDiameter: origHoleMil, diameter: origDiaMil });
              continue;
            }
            if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
            tx.modifiedVias.push({ id: v.id, net: v.net || '', fromHoleMil: origHoleMil, fromDiaMil: origDiaMil, toDrillMm: tDrill, toDiaMm: tDia });
            upgradedV++;
            ok = true;
            break;
          } catch (_) {
            try { await api.pcb_PrimitiveVia.modify(v.id, { holeDiameter: origHoleMil, diameter: origDiaMil }); } catch (_) {}
          }
        }
        if (!ok) blockedV++;
      }
      if (upgradedV > 0) {
        tx.actions.push(`[策略: 经济过孔] 已将 ${upgradedV}/${cfg.vias.length} 颗过小过孔安全放大至嘉立创 ${cfg.layerCount} 层经济门槛（≥${cfg.targetDrillMm.toFixed(2)}/${cfg.compactDiaMm.toFixed(2)} mm${blockedV ? `，${blockedV} 颗受周边间距限制保留` : ''}）`);
      } else if (cfg.vias.length) {
        tx.skipped.push(`JLC-02：${cfg.vias.length} 颗过小过孔放大均触发间距冲突，已保留原尺寸`);
      }
    }

    // 1.26 JLC-03: 低于嘉立创经济工艺最小线宽的走线逐段安全加粗（跳过已被 HS-08 处理过的线段，每段 DRC 护卫）
    const jlc03F = findings.find((f) => f.ruleId === 'JLC-03' && f._jlcThinLines && f._jlcThinLines.segs.length);
    if (jlc03F && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.modify) {
      const cfg = jlc03F._jlcThinLines;
      const doneLineIds = new Set(tx.modifiedLines.map((m) => m.id));
      const todo = cfg.segs.filter((s) => s.id && !doneLineIds.has(s.id));
      let widenedJ = 0, blockedJ = 0;
      for (const seg of todo) {
        const origWMil = seg.w / MIL_TO_MM;
        let ok = false;
        for (const tMm of cfg.targets) {
          if (tMm <= seg.w + 0.005) continue;
          try {
            await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: tMm / MIL_TO_MM });
            const chk = await checkDrcCount(api);
            if (chk && currDrcCount != null && chk.count > currDrcCount) {
              await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: origWMil });
              continue;
            }
            if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
            tx.modifiedLines.push({ id: seg.id, net: seg.net || '', fromWidthMil: origWMil, toWidthMm: tMm });
            widenedJ++;
            ok = true;
            break;
          } catch (_) {
            try { await api.pcb_PrimitiveLine.modify(seg.id, { lineWidth: origWMil }); } catch (_) {}
          }
        }
        if (!ok) blockedJ++;
      }
      if (widenedJ > 0) {
        tx.actions.push(`[策略: 经济线宽] 已将 ${widenedJ}/${todo.length} 段超细走线安全加粗至嘉立创 ${cfg.layerCount} 层经济门槛（≥${cfg.targets[cfg.targets.length - 1].toFixed(2)} mm${blockedJ ? `，${blockedJ} 段受间距限制保留` : ''}）`);
      } else if (todo.length) {
        tx.skipped.push(`JLC-03：${todo.length} 段超细走线加粗均触发间距冲突，已保留原宽`);
      }
    }

    // 1.5 POUR-02: 双策略协调（策略 A 官方删除孤岛 preserveSilos:false → 策略 B 岛内轮廓命中多点补 GND 孔）
    const pour02 = findings.filter((f) => f.ruleId === 'POUR-02' && f.locationMm).slice(0, 4);
    if (pour02.length) {
      let islandFixedByPour = false;
      if (api.pcb_PrimitivePour && api.pcb_PrimitivePour.getAll && api.pcb_PrimitivePour.modify && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
        try {
          const allPours = (await api.pcb_PrimitivePour.getAll()) || [];
          const grp = { modifiedPours: [] };
          for (const pr of allPours) {
            const pNet = String(safeGet(pr, 'getState_Net', 'net') || '').trim();
            const keepSilos = safeGet(pr, 'getState_PreserveSilos', 'preserveSilos');
            const pid = safeGet(pr, 'getState_PrimitiveId', 'primitiveId');
            if (isGndNet(pNet) && pid && keepSilos !== false) {
              await api.pcb_PrimitivePour.modify(pid, { preserveSilos: false });
              grp.modifiedPours.push({ id: pid, fromPreserveSilos: keepSilos === true });
            }
          }
          if (grp.modifiedPours.length) {
            await api.pcb_PrimitivePour.rebuildAllCopperRegions();
            const chk = await checkDrcCount(api);
            if (chk && currDrcCount != null && chk.count > currDrcCount) {
              await rollbackGroup(api, grp);
              await api.pcb_PrimitivePour.rebuildAllCopperRegions();
              tx.attempts.push(`POUR-02 [策略A 删除孤岛]: DRC ${currDrcCount}→${chk.count} 已回退`);
            } else {
              if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
              tx.modifiedPours.push(...grp.modifiedPours);
              tx.rebuiltPours = true;
              tx.actions.push(`[策略A: 删除孤岛] 关闭 ${grp.modifiedPours.length} 块 GND 覆铜「保留孤岛」并重建覆铜（零打孔无冲突）`);
              islandFixedByPour = true;
            }
          } else if (allPours.some((pr) => isGndNet(String(safeGet(pr, 'getState_Net', 'net') || '').trim()))) {
            tx.attempts.push('POUR-02 [策略A 删除孤岛]: 所有 GND 覆铜已关闭「保留孤岛」，自动转入策略B避障补孔');
          }
        } catch (e) {
          tx.attempts.push(`POUR-02 [策略A 删除孤岛]: 不可用（${String(e).slice(0, 36)}）`);
        }
      }
      if (!islandFixedByPour && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.create) {
        for (const f of pour02) {
          const [px, py] = f.locationMm;
          const islandNet = (f.nets && f.nets[0]) || 'GND';
          const regs = Array.isArray(f._islandRegs) ? f._islandRegs : [];
          let remaining = regs.slice();
          const rawSpots = findSafeSpotsNear(px, py, [0.0, 0.6, 1.1, 1.6, 2.2, 2.9, 3.6], board, 0.42, null, 180);
          let placedForIsland = 0;
          let triedCount = 0;
          if (remaining.length) {
            const triedKey = new Set();
            for (let pass = 0; pass < 3 && remaining.length > 0; pass++) {
              // 优先选择能同时落在最多未接地层孤岛轮廓内的点（一次补孔消除多层孤岛）
              const ranked = rawSpots
                .filter((s) => !triedKey.has(`${s[0]}:${s[1]}`))
                .map((s) => ({ s, hits: remaining.filter((rg) => pointInRegion(s[0], s[1], rg)) }))
                .filter((x) => x.hits.length > 0)
                .sort((a, b) => b.hits.length - a.hits.length);
              if (!ranked.length) break;
              let hitAny = false;
              for (const cand of ranked.slice(0, 6)) {
                triedKey.add(`${cand.s[0]}:${cand.s[1]}`);
                triedCount++;
                try {
                  const via = await api.pcb_PrimitiveVia.create(islandNet, cand.s[0] / MIL_TO_MM, cand.s[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.55 / MIL_TO_MM);
                  const vid = safeGet(via, 'getState_PrimitiveId', 'primitiveId') || (typeof via === 'string' ? via : null);
                  if (!vid) continue;
                  const chk = await checkDrcCount(api);
                  if (chk && currDrcCount != null && chk.count > currDrcCount) {
                    if (api.pcb_PrimitiveVia.delete) await api.pcb_PrimitiveVia.delete([vid]);
                    tx.attempts.push(`POUR-02 [策略B 岛内补孔] @ (${cand.s[0]}, ${cand.s[1]}): DRC ${currDrcCount}→${chk.count} 回退`);
                    continue;
                  }
                  if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
                  tx.createdViaIds.push(vid);
                  placedForIsland++;
                  const hitSet = new Set(cand.hits);
                  remaining = remaining.filter((rg) => !hitSet.has(rg));
                  const lNames = Array.from(new Set(cand.hits.map((rg) => `L${rg.layer}`))).sort().join('/');
                  tx.actions.push(`[策略B: 岛内补孔] ${lNames} 孤岛补 ${islandNet} 缝合孔 @ (${cand.s[0]}, ${cand.s[1]}) mm`);
                  hitAny = true;
                  break;
                } catch (_) {}
              }
              if (!hitAny) break;
            }
          } else {
            for (const spot of rawSpots.slice(0, 6)) {
              triedCount++;
              try {
                const via = await api.pcb_PrimitiveVia.create(islandNet, spot[0] / MIL_TO_MM, spot[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.55 / MIL_TO_MM);
                const vid = safeGet(via, 'getState_PrimitiveId', 'primitiveId') || (typeof via === 'string' ? via : null);
                if (!vid) continue;
                const chk = await checkDrcCount(api);
                if (chk && currDrcCount != null && chk.count > currDrcCount) {
                  if (api.pcb_PrimitiveVia.delete) await api.pcb_PrimitiveVia.delete([vid]);
                  tx.attempts.push(`POUR-02 [策略B 补孔] @ (${spot[0]}, ${spot[1]}): DRC ${currDrcCount}→${chk.count} 回退`);
                  continue;
                }
                if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
                tx.createdViaIds.push(vid);
                tx.actions.push(`[策略B: 避障补孔] 孤岛补 ${islandNet} 缝合孔 @ (${spot[0]}, ${spot[1]}) mm`);
                placedForIsland++;
                break;
              } catch (_) {}
            }
          }
          if (!placedForIsland) {
            tx.skipped.push(triedCount > 0
              ? `POUR-02 ${f.target}：实测尝试 ${triedCount} 处均未通过 DRC（共扫描 ${rawSpots.length} 处），请核查是否为非电气隔离区`
              : `POUR-02 ${f.target}：扫描 ${rawSpots.length} 处均未命中孤岛实体铜皮内部，未打孔`);
          }
        }
      }
    }

    // 2. HS-03: 归属保护（不拆其他芯片的去耦电容）+ 几何预审 + L型正交绕线 + 避障过孔 + 原子回滚
    const hs03 = findings.filter((f) => f.ruleId === 'HS-03' && f.capId && f.destMm).slice(0, 3);
    if (hs03.length && api.pcb_PrimitiveComponent && api.pcb_PrimitiveComponent.modify) {
      for (const f of hs03) {
        const [dx, dy] = f.destMm;
        const pwrNet = (f.nets && f.nets[0]) || '';
        const destLayer = f.destLayer || 1;
        // 若最近同网电容正在就近服务另一颗 IC（如 C10 服务 U4），绝不能跨板拆走，改推荐新增空位！
        if (f.capSharedWith) {
          const recL1 = findSafeSpotsNear(dx, dy, [2.2, 2.9, 3.6, 4.4], board, 1.5, null, 1, destLayer);
          const recL2 = findSafeSpotsNear(dx, dy, [2.2, 2.9, 3.6, 4.4], board, 1.5, null, 1, destLayer === 1 ? 2 : 1);
          const spotTxt = recL1.length
            ? `L${destLayer} (${recL1[0][0]}, ${recL1[0][1]}) mm`
            : (recL2.length ? `L${destLayer === 1 ? 2 : 1} (${recL2[0][0]}, ${recL2[0][1]}) mm` : '周边暂未找到空位');
          tx.skipped.push(`HS-03 ${f.destLabel}：${f.capDes} 正在就近服务 ${f.capSharedWith}，已保护未拆走；建议在 ${spotTxt} 新增独立 100 nF 电容`);
          continue;
        }
        const oldPads = (board.pads || []).filter((p) => (p.designator || p.des) === f.capDes);
        let activeOldTraces = (board.traces || []).filter((t) => {
          if (!t.id) return false;
          if (t.net !== pwrNet && !isGndNet(t.net)) return false;
          if (dist(t.x1, t.y1, t.x2, t.y2) > 8.0) return false;
          return oldPads.some((op) => dist(t.x1, t.y1, op.x, op.y) <= 1.2 || dist(t.x2, t.y2, op.x, op.y) <= 1.2);
        });

        const raw = api.pcb_PrimitiveComponent.get ? await api.pcb_PrimitiveComponent.get(f.capId) : null;
        if (!raw) { tx.skipped.push(`HS-03 ${f.capDes}：未能读取器件状态`); continue; }
        const wasLocked = safeGet(raw, 'getState_PrimitiveLock', 'primitiveLock') === true;
        const origX = Number(safeGet(raw, 'getState_X', 'x'));
        const origY = Number(safeGet(raw, 'getState_Y', 'y'));
        const origRot = Number(safeGet(raw, 'getState_Rotation', 'rotation')) || 0;
        const origLayer = Number(safeGet(raw, 'getState_Layer', 'layer')) || 1;
        const targetDestLayer = f.destLayer || origLayer || 1;
        const candidateLayers = origLayer === 1 ? [1, 2] : [2, 1];
        const primIdOf = (obj) => safeGet(obj, 'getState_PrimitiveId', 'primitiveId') || (typeof obj === 'string' ? obj : null);
        const topErrTxt = (chk) => (chk && chk.summaries && chk.summaries[0]) ? ` [${chk.summaries[0].slice(0, 40)}]` : '';

        let solved = false;
        let tries = 0;
        let skippedPre = 0;
        outer:
        for (const candLayer of candidateLayers) {
          const spots = findSafeSpotsNear(dx, dy, [2.2, 2.9, 3.6, 4.4, 5.2], board, 1.5, f.capDes, 6, candLayer);
          let layerTries = 0;
          for (const spot of spots) {
            if (tries >= 6 || layerTries >= 3) break;
            const angDeg = Math.round(((Math.atan2(dy - spot[1], dx - spot[0]) * 180) / Math.PI + 360) % 360 / 90) * 90 % 360;
            // 同层与异层（L2 换背面）均做几何净空预检，避免无谓改动导致 DRC 反复震荡
            if ((board.traces || []).length) {
              if (candLayer === targetDestLayer) {
                const preSegs = buildCapRouteOptions(spot[0], spot[1], dx, dy, candLayer, pwrNet, board, f.capDes);
                if (!preSegs) { skippedPre++; continue; }
              } else {
                const vSpots = findSafeSpotsNear(spot[0], spot[1], [0.8, 1.2, 1.6], board, 0.42, f.capDes, 2, candLayer);
                const hasCleanFlip = vSpots.some((vpt) =>
                  buildCapRouteOptions(spot[0], spot[1], vpt[0], vpt[1], candLayer, pwrNet, board, f.capDes) &&
                  buildCapRouteOptions(vpt[0], vpt[1], dx, dy, targetDestLayer, pwrNet, board, f.capDes)
                );
                if (!hasCleanFlip) { skippedPre++; continue; }
              }
            }
            tries++;
            layerTries++;
            const grp = { createdViaIds: [], createdLineIds: [], deletedLines: [], movedComponents: [], modifiedPours: [] };
            try {
              if (wasLocked) {
                try { await api.pcb_PrimitiveComponent.modify(f.capId, { primitiveLock: false }); } catch (_) {}
              }
              if (activeOldTraces.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.delete) {
                const delIds = activeOldTraces.map((t) => t.id);
                await api.pcb_PrimitiveLine.delete(delIds);
                grp.deletedLines.push(...activeOldTraces.map((t) => ({ id: t.id, net: t.net, layer: t.layer, x1: t.x1, y1: t.y1, x2: t.x2, y2: t.y2, w: t.w })));
              }
              const modOpts = { x: spot[0] / MIL_TO_MM, y: spot[1] / MIL_TO_MM, rotation: angDeg };
              if (candLayer !== origLayer) modOpts.layer = candLayer;
              await api.pcb_PrimitiveComponent.modify(f.capId, modOpts);
              grp.movedComponents.push({ id: f.capId, designator: f.capDes, fromX: origX, fromY: origY, fromRot: origRot, fromLayer: origLayer, wasLocked });

              const movedPins = (api.pcb_PrimitiveComponent.getAllPinsByPrimitiveId
                ? (await api.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(f.capId))
                : safeGet(await api.pcb_PrimitiveComponent.get(f.capId), 'getState_Pads', 'pads')) || [];
              if (api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.create && movedPins.length) {
                const movedPadEntries = movedPins.map((mp) => {
                  const [mw, mh] = parsePadSizeMm(safeGet(mp, 'getState_Pad', 'pad'));
                  return {
                    id: primIdOf(mp),
                    designator: f.capDes,
                    net: String(safeGet(mp, 'getState_Net', 'net') || '').trim(),
                    x: (Number(safeGet(mp, 'getState_X', 'x')) || 0) * MIL_TO_MM,
                    y: (Number(safeGet(mp, 'getState_Y', 'y')) || 0) * MIL_TO_MM,
                    w: Math.max(mw || 0.65, 0.55),
                    h: Math.max(mh || 0.75, 0.55),
                    layer: candLayer === 2 ? 2 : 1,
                    hole: 0,
                  };
                });
                const boardWithMoved = Object.assign({}, board, {
                  pads: (board.pads || []).filter((p) => (p.designator || p.des) !== f.capDes).concat(movedPadEntries),
                });
                const movedPlacedVias = [];
                for (const pin of movedPins) {
                  const pNet = String(safeGet(pin, 'getState_Net', 'net') || '').trim();
                  const px = (Number(safeGet(pin, 'getState_X', 'x')) || 0) * MIL_TO_MM;
                  const py = (Number(safeGet(pin, 'getState_Y', 'y')) || 0) * MIL_TO_MM;
                  const pLayer = candLayer === 2 ? 2 : 1;
                  if (pNet === pwrNet && Number.isFinite(px) && Number.isFinite(py)) {
                    if (pLayer !== targetDestLayer && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.create) {
                      const viaSpots = findSafeSpotsNear(px, py, [1.1, 1.45, 1.85], boardWithMoved, 0.55, null, 10, pLayer)
                        .filter((pt) => isViaSpotDfmClean(pt[0], pt[1], boardWithMoved, movedPlacedVias, 0.25, 0.30, 0.60));
                      const vpt = viaSpots.find((pt) =>
                        buildCapRouteOptions(px, py, pt[0], pt[1], pLayer, pwrNet, boardWithMoved, f.capDes) &&
                        buildCapRouteOptions(pt[0], pt[1], dx, dy, targetDestLayer, pwrNet, boardWithMoved, f.capDes)
                      );
                      if (!vpt) throw new Error('NO_CLEAN_PWR_VIA');
                      const p1Segs = buildCapRouteOptions(px, py, vpt[0], vpt[1], pLayer, pwrNet, boardWithMoved, f.capDes);
                      for (const [ax, ay, bx, by] of p1Segs) {
                        const pl1 = await api.pcb_PrimitiveLine.create(pwrNet, pLayer, ax / MIL_TO_MM, ay / MIL_TO_MM, bx / MIL_TO_MM, by / MIL_TO_MM, 0.30 / MIL_TO_MM);
                        const pl1Id = primIdOf(pl1);
                        if (pl1Id) grp.createdLineIds.push(pl1Id);
                      }
                      const pv = await api.pcb_PrimitiveVia.create(pwrNet, vpt[0] / MIL_TO_MM, vpt[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.60 / MIL_TO_MM);
                      const pvid = primIdOf(pv);
                      if (pvid) grp.createdViaIds.push(pvid);
                      movedPlacedVias.push({ x: vpt[0], y: vpt[1], d: 0.60 });
                      const p2Segs = buildCapRouteOptions(vpt[0], vpt[1], dx, dy, targetDestLayer, pwrNet, boardWithMoved, f.capDes);
                      for (const [ax, ay, bx, by] of p2Segs) {
                        const pl2 = await api.pcb_PrimitiveLine.create(pwrNet, targetDestLayer, ax / MIL_TO_MM, ay / MIL_TO_MM, bx / MIL_TO_MM, by / MIL_TO_MM, 0.30 / MIL_TO_MM);
                        const pl2Id = primIdOf(pl2);
                        if (pl2Id) grp.createdLineIds.push(pl2Id);
                      }
                    } else {
                      const pSegs = buildCapRouteOptions(px, py, dx, dy, pLayer, pwrNet, boardWithMoved, f.capDes);
                      if (!pSegs) throw new Error('NO_CLEAN_PWR_ROUTE');
                      for (const [ax, ay, bx, by] of pSegs) {
                        const nl = await api.pcb_PrimitiveLine.create(pwrNet, pLayer, ax / MIL_TO_MM, ay / MIL_TO_MM, bx / MIL_TO_MM, by / MIL_TO_MM, 0.30 / MIL_TO_MM);
                        const nlid = primIdOf(nl);
                        if (nlid) grp.createdLineIds.push(nlid);
                      }
                    }
                  } else if (isGndNet(pNet) && Number.isFinite(px) && Number.isFinite(py) && api.pcb_PrimitiveVia && api.pcb_PrimitiveVia.create) {
                    const gSpots = findSafeSpotsNear(px, py, [1.1, 1.45, 1.85], boardWithMoved, 0.55, null, 10, pLayer)
                      .filter((pt) => isViaSpotDfmClean(pt[0], pt[1], boardWithMoved, movedPlacedVias, 0.25, 0.30, 0.60));
                    const gpt = gSpots.find((pt) => buildCapRouteOptions(px, py, pt[0], pt[1], pLayer, pNet, boardWithMoved, f.capDes));
                    if (!gpt) throw new Error('NO_CLEAN_GND_VIA');
                    const gSegs = buildCapRouteOptions(px, py, gpt[0], gpt[1], pLayer, pNet, boardWithMoved, f.capDes);
                    for (const [ax, ay, bx, by] of gSegs) {
                      const gl = await api.pcb_PrimitiveLine.create(pNet, pLayer, ax / MIL_TO_MM, ay / MIL_TO_MM, bx / MIL_TO_MM, by / MIL_TO_MM, 0.30 / MIL_TO_MM);
                      const glid = primIdOf(gl);
                      if (glid) grp.createdLineIds.push(glid);
                    }
                    const gv = await api.pcb_PrimitiveVia.create(pNet, gpt[0] / MIL_TO_MM, gpt[1] / MIL_TO_MM, 0.30 / MIL_TO_MM, 0.60 / MIL_TO_MM);
                    const gvid = primIdOf(gv);
                    if (gvid) grp.createdViaIds.push(gvid);
                    movedPlacedVias.push({ x: gpt[0], y: gpt[1], d: 0.60 });
                  }
                }
              }
              if (api.pcb_PrimitivePour && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
                try { await api.pcb_PrimitivePour.rebuildAllCopperRegions(); } catch (_) {}
              }
              const chk = await checkDrcCount(api);
              if (chk && currDrcCount != null && chk.count > currDrcCount) {
                const rbRes = await rollbackGroup(api, grp);
                if (rbRes && rbRes.recreatedLines && rbRes.recreatedLines.length) activeOldTraces = rbRes.recreatedLines;
                tx.attempts.push(`HS-03 ${f.capDes} [L${candLayer} (${spot[0]},${spot[1]}) ${angDeg}°]: DRC ${currDrcCount}→${chk.count}${topErrTxt(chk)} 已整组回退`);
                continue;
              }
              if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
              tx.createdViaIds.push(...grp.createdViaIds);
              tx.createdLineIds.push(...grp.createdLineIds);
              tx.deletedLines.push(...grp.deletedLines);
              tx.movedComponents.push(...grp.movedComponents);
              tx.rebuiltPours = true;
              const sideTxt = candLayer === origLayer ? `L${candLayer}` : `L${candLayer}(换背面+换层孔)`;
              tx.actions.push(`[协同修复 ${sideTxt}] 拆旧线 ${grp.deletedLines.length} 段 → 移+转 ${f.capDes} (${spot[0]}, ${spot[1]}) ${angDeg}° → L型/直连 ${grp.createdLineIds.length} 段 + 过孔 ${grp.createdViaIds.length} 颗`);
              solved = true;
              break outer;
            } catch (e) {
              const rbRes = await rollbackGroup(api, grp);
              if (rbRes && rbRes.recreatedLines && rbRes.recreatedLines.length) activeOldTraces = rbRes.recreatedLines;
              tx.attempts.push(`HS-03 ${f.capDes} [L${candLayer} (${spot[0]},${spot[1]})]: 异常已回退（${String(e).slice(0, 28)}）`);
            }
          }
        }
        if (!solved) {
          if (api.pcb_PrimitivePour && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
            try { await api.pcb_PrimitivePour.rebuildAllCopperRegions(); } catch (_) {}
          }
          const blks = findNearbyBlockers(dx, dy, 3.8, board);
          tx.skipped.push(`HS-03 ${f.capDes}：预检跳过 ${skippedPre} 处、实测回退 ${tries} 组均未过 DRC/DFM，无干净空位不强行硬塞${blks ? `（周边阻挡：${blks}）` : ''}；请挪线腾位或用「AI 修复」`);
        }
      }
    }

    // 3. POUR-01（或实际新增了 GND 过孔）: 重建全部覆铜
    // 2.5 IF-01 / HS-01: 差分对 U 型蛇形等长（几何净空预检 + 逐包严格 DRC 门禁 + 整组原子回退）
    const diffFixes = findings.filter((f) => (f.ruleId === 'IF-01' || f.ruleId === 'HS-01') && Array.isArray(f.nets) && f.nets.length === 2).slice(0, 3);
    if (diffFixes.length && api.pcb_PrimitiveLine && api.pcb_PrimitiveLine.create && api.pcb_PrimitiveLine.delete) {
      const primIdOf = (obj) => safeGet(obj, 'getState_PrimitiveId', 'primitiveId') || (typeof obj === 'string' ? obj : null);
      for (const f of diffFixes) {
        const [netA, netB] = f.nets;
        const lenOf = (nm) => (board.traces || []).filter((t) => t.net === nm).reduce((s, t) => s + dist(t.x1, t.y1, t.x2, t.y2), 0);
        const lA = lenOf(netA), lB = lenOf(netB);
        const limit = f.ruleId === 'HS-01' ? 1.5 : (/USB|D[PM+-]/i.test(netA) ? 2.0 : 5.0);
        let skew = Math.abs(lA - lB);
        if (skew <= limit) continue;
        const shortNet = lA < lB ? netA : netB;
        const longNet = lA < lB ? netB : netA;
        const targetAdd = skew - Math.min(0.6, limit * 0.35);
        let addedTotal = 0;
        const usedIds = new Set();
        let bumps = 0;
        let dynBoard = Object.assign({}, board, { traces: (board.traces || []).slice() });
        while (bumps < 3 && (skew - addedTotal) > limit * 0.85) {
          const need = Math.max(0.8, targetAdd - addedTotal);
          const candSegs = dynBoard.traces
            .filter((t) => t.id && !t.isArc && t.net === shortNet && !usedIds.has(t.id) && dist(t.x1, t.y1, t.x2, t.y2) >= 1.8)
            .sort((a, b) => dist(b.x1, b.y1, b.x2, b.y2) - dist(a.x1, a.y1, a.x2, a.y2));
          let placedBump = false;
          for (const seg of candSegs) {
            const slen = dist(seg.x1, seg.y1, seg.x2, seg.y2);
            const maxH = Math.min(2.6, Math.max(0.65, need * 0.72));
            const hList = Array.from(new Set([round2(maxH), 2.0, 1.6, 1.2, 0.9, 0.65].filter((h) => h >= 0.5 && h <= maxH + 0.05)));
            const baseMm = Math.min(Math.max(1.6, round2(slen * 0.45)), round2(slen - 0.7));
            if (baseMm < 1.0) continue;
            let plan = null;
            for (const h of hList) {
              for (const side of [1, -1]) {
                plan = buildSerpentineBump(seg, h, baseMm, side, dynBoard, 0.18);
                if (plan) break;
              }
              if (plan) break;
            }
            if (!plan) continue;
            const grp = { createdLineIds: [], deletedLines: [] };
            try {
              await api.pcb_PrimitiveLine.delete([seg.id]);
              grp.deletedLines.push({ id: seg.id, net: seg.net, layer: seg.layer, x1: seg.x1, y1: seg.y1, x2: seg.x2, y2: seg.y2, w: seg.w });
              const wMil = (seg.w || 0.20) / MIL_TO_MM;
              for (const [ax, ay, bx, by] of plan.segs) {
                if (dist(ax, ay, bx, by) < 0.03) continue;
                const nl = await api.pcb_PrimitiveLine.create(seg.net, seg.layer, ax / MIL_TO_MM, ay / MIL_TO_MM, bx / MIL_TO_MM, by / MIL_TO_MM, wMil);
                const nlid = primIdOf(nl);
                if (nlid) grp.createdLineIds.push(nlid);
              }
              const chk = await checkDrcCount(api);
              if (chk && currDrcCount != null && chk.count > currDrcCount) {
                await rollbackGroup(api, grp);
                tx.attempts.push(`${f.ruleId} ${shortNet} 135°蛇形绕线 (+${plan.addedMm}mm): DRC ${currDrcCount}→${chk.count} 已回退`);
                usedIds.add(seg.id);
                continue;
              }
              if (chk) { currDrcCount = chk.count; currDrcSummaries = chk.summaries; }
              tx.createdLineIds.push(...grp.createdLineIds);
              tx.deletedLines.push(...grp.deletedLines);
              usedIds.add(seg.id);
              dynBoard.traces = dynBoard.traces.filter((t) => t.id !== seg.id).concat(
                plan.segs.filter(([ax, ay, bx, by]) => dist(ax, ay, bx, by) >= 0.03).map(([ax, ay, bx, by], idx) => ({
                  id: grp.createdLineIds[idx] || (`bump_${bumps}_${idx}`), net: seg.net, layer: seg.layer, x1: ax, y1: ay, x2: bx, y2: by, w: seg.w,
                }))
              );
              addedTotal += plan.addedMm;
              bumps++;
              placedBump = true;
              break;
            } catch (e) {
              await rollbackGroup(api, grp);
              tx.attempts.push(`${f.ruleId} ${shortNet} 绕线异常已回退`);
              usedIds.add(seg.id);
            }
          }
          if (!placedBump) break;
        }
        if (bumps > 0) {
          tx.actions.push(`[策略: 蛇形等长] ${shortNet} 添加 ${bumps} 处 135° 蛇形绕线（+${addedTotal.toFixed(2)} mm，对标 ${longNet}；残余差 ${Math.max(0, skew - addedTotal).toFixed(2)} mm）`);
        } else {
          tx.skipped.push(`${f.ruleId} ${shortNet}/${longNet}：周边走线密集，未找到净空 135° 蛇形绕线走廊，未改动`);
        }
      }
    }

    const needPour = findings.some((f) => f.ruleId === 'POUR-01') || (tx.createdViaIds.length > 0 && !tx.rebuiltPours);
    if (needPour && api.pcb_PrimitivePour && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
      try {
        await api.pcb_PrimitivePour.rebuildAllCopperRegions();
        tx.rebuiltPours = true;
        tx.actions.push('已重建全部覆铜区域');
      } catch (e) {
        tx.skipped.push(`重建覆铜失败（${String(e).slice(0, 40)}）`);
      }
    }

    // 4. 最终复核一次 DRC：若重建覆铜后暴露出新 DRC 违规，自动整体回退并重建覆铜（防止出现 drc: [0, 1] 隐性恶化！）
    const finalChk = await checkDrcCount(api);
    if (finalChk && startDrcCount != null && finalChk.count > startDrcCount && (tx.createdViaIds.length || tx.createdLineIds.length || tx.deletedLines.length || tx.movedComponents.length || tx.modifiedLines.length || tx.modifiedVias.length || tx.modifiedPours.length)) {
      await rollbackGroup(api, tx);
      if (tx.rebuiltPours && api.pcb_PrimitivePour && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
        try { await api.pcb_PrimitivePour.rebuildAllCopperRegions(); } catch (_) {}
      }
      const afterRb = await checkDrcCount(api);
      tx.skipped.push(`重建覆铜后原生 DRC 由 ${startDrcCount} 增至 ${finalChk.count}，已安全整体回退`);
      tx.actions = [];
      tx.createdViaIds = []; tx.createdLineIds = []; tx.deletedLines = []; tx.movedComponents = []; tx.modifiedLines = []; tx.modifiedVias = []; tx.modifiedPours = []; tx.rebuiltPours = false;
      tx.drcAfter = afterRb ? afterRb.count : startDrcCount;
      tx.drcAfterSummaries = afterRb ? afterRb.summaries : currDrcSummaries;
    } else if (finalChk) {
      tx.drcAfter = finalChk.count;
      tx.drcAfterSummaries = finalChk.summaries;
    } else {
      tx.drcAfter = currDrcCount;
      tx.drcAfterSummaries = currDrcSummaries;
    }

    // 5. 高亮并缩放定位刚才修改过的图元，方便人工审核
    const reviewPids = tx.movedComponents.map((m) => m.id).concat(tx.createdViaIds, tx.createdLineIds, tx.modifiedVias.map((v) => v.id));
    if (reviewPids.length && api.pcb_SelectControl && api.pcb_SelectControl.doSelectPrimitives) {
      try {
        await api.pcb_SelectControl.doSelectPrimitives(reviewPids);
        if (api.dmt_EditorControl && api.dmt_EditorControl.zoomToSelectedPrimitives) {
          await api.dmt_EditorControl.zoomToSelectedPrimitives();
        }
      } catch (_) {}
    }

    return tx;
  }

  async function rollbackPreviewFixes(tx, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !tx) return { restoredComps: 0, deletedVias: 0, deletedLines: 0, deletedComps: 0 };
    await rollbackGroup(api, tx);
    if (tx.rebuiltPours && api.pcb_PrimitivePour && api.pcb_PrimitivePour.rebuildAllCopperRegions) {
      try { await api.pcb_PrimitivePour.rebuildAllCopperRegions(); } catch (_) {}
    }
    await clearCanvasFocus(api);
    return {
      restoredComps: (tx.movedComponents || []).length,
      deletedVias: (tx.createdViaIds || []).length,
      deletedLines: (tx.createdLineIds || []).length,
      deletedComps: (tx.createdCompIds || []).length,
    };
  }

  async function commitPreviewFixes(edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !api.pcb_Document || !api.pcb_Document.save) return false;
    return Boolean(await api.pcb_Document.save());
  }

  function renderAiFixPrompt(result, board) {
    const actionable = (result.findings || []).filter((f) => f.severity === 'P0' || f.severity === 'P1');
    const waiveNote = result.waivedCount > 0 ? `；已排除 ${result.waivedCount} 项工程师豁免` : '';
    const lines = [
      `你是资深硬件/PCB 工程师，请直接协助修复嘉立创 EDA 专业版工程 **${result.boardName}** 的下单前体检风险（当前：照妖镜评分 **${result.score}/100**，${result.verdictText}；原生 DRC：${result.drc.executed ? (result.drc.count === 0 ? '0 错误' : result.drc.count + ' 项违规') : '未执行'}${waiveNote}）。`,
      '',
      '> 安全前提：**修改前先另存/备份工程副本**；每执行一步变更必须立刻跑 `eda.pcb_Drc.check(true, false, true)`，若错误数增加必须立即回滚该步。',
    ];
    if (result.drc && result.drc.executed && result.drc.count > 0 && Array.isArray(result.drc.summaries) && result.drc.summaries.length) {
      lines.push('', '## 0. 原生严格 DRC 违规明细（先修）');
      result.drc.summaries.forEach((s) => lines.push(`- ${s}`));
    }
    const execSteps = [];
    lines.push('', '## 1. 必须修复清单（按优先级）');
    if (!actionable.length) {
      lines.push('- 当前未检出 P0/P1 阻断项，请仅做首电限流与丝印/极性复核。');
    } else {
      actionable.forEach((f, idx) => {
        const loc = f.locationMm
          ? (f.destMm ? ` @ (${f.locationMm[0]}, ${f.locationMm[1]}) mm → ${f.destLabel || '目标'} (${f.destMm[0]}, ${f.destMm[1]}) mm` : ` @ (${f.locationMm[0]}, ${f.locationMm[1]}) mm`)
          : '';
        const nets = (f.nets && f.nets.length) ? ` [网络: ${f.nets.join(', ')}]` : '';
        const pidTxt = (f.targetPids && f.targetPids.length) ? ` [IDs: ${f.targetPids.slice(0, 4).join(', ')}]` : '';
        lines.push(`${idx + 1}. **[${f.severity} / ${f.ruleId}]** ${f.title}${nets}${loc}${pidTxt}`);
        lines.push(`   - 风险：${f.impact}`);
        lines.push(`   - 要求：${f.fix}`);
        if (board && f.ruleId === 'HS-02' && f.locationMm) {
          const spots = findSafeSpotsNear(f.locationMm[0], f.locationMm[1], [0.85, 1.15, 1.5, 1.9, 2.35], board, 0.42, null, 3);
          if (spots.length) execSteps.push(`// HS-02 ${f.target}: 候选避障 GND 过孔 ${spots.map((s) => `(${s[0]},${s[1]})`).join(' / ')} mm\nawait withDrcGuard('HS-02 ${f.target}', () => eda.pcb_PrimitiveVia.create('GND', ${(spots[0][0] / MIL_TO_MM).toFixed(2)}, ${(spots[0][1] / MIL_TO_MM).toFixed(2)}, ${(0.30 / MIL_TO_MM).toFixed(2)}, ${(0.55 / MIL_TO_MM).toFixed(2)}), (v) => eda.pcb_PrimitiveVia.delete([v.getState_PrimitiveId()]));`);
        } else if (board && f.ruleId === 'HS-08' && f.category === 'power' && f.nets && f.nets[0]) {
          const segs = (board.traces || []).filter((t) => t.id && !t.isArc && t.net === f.nets[0] && t.w > 0 && t.w < 0.25 && dist(t.x1, t.y1, t.x2, t.y2) >= 2.0).slice(0, 5);
          if (segs.length) {
            const ids = segs.map((s) => `'${s.id}'`).join(', ');
            execSteps.push(`// HS-08 ${f.nets[0]}: 渐进加粗（示例前 ${segs.length} 段，原宽 ${(segs[0].w).toFixed(2)} mm → 0.40 mm）\nfor (const id of [${ids}]) { const old = await eda.pcb_PrimitiveLine.get(id); if (!old) continue; const ow = old.getState_LineWidth(); await withDrcGuard('HS-08 ' + id, () => eda.pcb_PrimitiveLine.modify(id, { lineWidth: ${(0.40 / MIL_TO_MM).toFixed(2)} }), () => eda.pcb_PrimitiveLine.modify(id, { lineWidth: ow })); }`);
          }
        } else if (board && f.ruleId === 'POUR-02' && f.locationMm) {
          const regs = Array.isArray(f._islandRegs) ? f._islandRegs : [];
          const spots = findSafeSpotsNear(f.locationMm[0], f.locationMm[1], [0.0, 0.6, 1.1, 1.6, 2.2, 2.9], board, 0.42, null, 140);
          const pick = regs.length ? spots.find((s) => regs.some((rg) => pointInRegion(s[0], s[1], rg))) : spots[0];
          const pNet = (f.nets && f.nets[0]) || 'GND';
          if (pick) execSteps.push(`// POUR-02 ${f.target}: 岛内 ${pNet} 缝合孔 @ (${pick[0]}, ${pick[1]}) mm\nawait withDrcGuard('POUR-02 ${f.target}', () => eda.pcb_PrimitiveVia.create(${JSON.stringify(pNet)}, ${(pick[0] / MIL_TO_MM).toFixed(2)}, ${(pick[1] / MIL_TO_MM).toFixed(2)}, ${(0.30 / MIL_TO_MM).toFixed(2)}, ${(0.55 / MIL_TO_MM).toFixed(2)}), (v) => eda.pcb_PrimitiveVia.delete([v.getState_PrimitiveId()]));`);
        } else if (board && f.ruleId === 'THM-01' && f._thmPad) {
          const spots = buildThermalViaSpots(f._thmPad, board, 5);
          if (spots.length) {
            const pNet = f._thmPad.net || 'GND';
            const creates = spots.map((s) => `await withDrcGuard('THM-01 ${f.target} (${s[0]},${s[1]})', () => eda.pcb_PrimitiveVia.create(${JSON.stringify(pNet)}, ${(s[0] / MIL_TO_MM).toFixed(2)}, ${(s[1] / MIL_TO_MM).toFixed(2)}, ${(0.30 / MIL_TO_MM).toFixed(2)}, ${(0.55 / MIL_TO_MM).toFixed(2)}), (v) => eda.pcb_PrimitiveVia.delete([v.getState_PrimitiveId()]));`).join('\n');
            execSteps.push(`// THM-01 ${f.target}: 散热焊盘 ${spots.length} 颗 ${pNet} 过孔阵列（非塞孔请勾选「过孔盖油」）\n${creates}`);
          }
        } else if (board && f.ruleId === 'HS-05' && f._bend && f._bend.s1.id && f._bend.s2.id) {
          const b = f._bend;
          const d = Math.min(0.45, b.l1 * 0.32, b.l2 * 0.32);
          if (d >= 0.20) {
            execSteps.push(`// HS-05 ${f.target}: 删除直角线段 ['${b.s1.id}','${b.s2.id}'] 并在退距 ${d.toFixed(2)} mm 处改画 45° 倒角（建议直接点插件「试修」一键执行）`);
          }
        } else if (board && f.ruleId === 'HS-06' && f._stubLine && f._stubLine.id) {
          const st = f._stubLine;
          execSteps.push(`// HS-06 ${f.target}: 删除孤立残桩 '${st.id}'\nawait withDrcGuard('HS-06 ${f.target}', () => eda.pcb_PrimitiveLine.delete(['${st.id}']), () => eda.pcb_PrimitiveLine.create(${JSON.stringify(st.net)}, ${st.layer}, ${(st.x1 / MIL_TO_MM).toFixed(2)}, ${(st.y1 / MIL_TO_MM).toFixed(2)}, ${(st.x2 / MIL_TO_MM).toFixed(2)}, ${(st.y2 / MIL_TO_MM).toFixed(2)}, ${((st.w || 0.2) / MIL_TO_MM).toFixed(2)}));`);
        } else if (board && f.ruleId === 'JLC-02' && f._undersizedVias && f._undersizedVias.vias.length) {
          const cfg = f._undersizedVias;
          const ids = cfg.vias.slice(0, 8).map((v) => `'${v.id}'`).join(', ');
          execSteps.push(`// JLC-02: 放大 ${cfg.vias.length} 颗过小过孔至 ${cfg.targetDrillMm}/${cfg.targetDiaMm} mm（示例前 ${Math.min(8, cfg.vias.length)} 颗）\nfor (const id of [${ids}]) { const ov = await eda.pcb_PrimitiveVia.get(id); if (!ov) continue; const oh = ov.getState_HoleDiameter(), od = ov.getState_Diameter(); await withDrcGuard('JLC-02 ' + id, () => eda.pcb_PrimitiveVia.modify(id, { holeDiameter: ${(cfg.targetDrillMm / MIL_TO_MM).toFixed(2)}, diameter: ${(cfg.targetDiaMm / MIL_TO_MM).toFixed(2)} }), () => eda.pcb_PrimitiveVia.modify(id, { holeDiameter: oh, diameter: od })); }`);
        } else if (board && f.ruleId === 'JLC-03' && f._jlcThinLines && f._jlcThinLines.segs.length) {
          const cfg = f._jlcThinLines;
          const ids = cfg.segs.slice(0, 8).map((s) => `'${s.id}'`).join(', ');
          execSteps.push(`// JLC-03: 加粗 ${cfg.segs.length} 段超细走线至 ${cfg.targets[0]} mm（示例前 ${Math.min(8, cfg.segs.length)} 段）\nfor (const id of [${ids}]) { const ol = await eda.pcb_PrimitiveLine.get(id); if (!ol) continue; const ow = ol.getState_LineWidth(); await withDrcGuard('JLC-03 ' + id, () => eda.pcb_PrimitiveLine.modify(id, { lineWidth: ${(cfg.targets[0] / MIL_TO_MM).toFixed(2)} }), () => eda.pcb_PrimitiveLine.modify(id, { lineWidth: ow })); }`);
        } else if (board && f.ruleId === 'XTAL-01' && f.destMm) {
          const spots = findSafeSpotsNear(f.destMm[0], f.destMm[1], [2.2, 3.0, 3.8, 4.6], board, 1.5, null, 3);
          execSteps.push(`// XTAL-01 ${f.target}: 建议把晶振及负载电容移至 ${f.destLabel || 'MCU'} (${f.destMm[0]}, ${f.destMm[1]}) mm 旁 ${spots.length ? spots.map((s) => `(${s[0]},${s[1]})`).join(' / ') + ' mm 附近' : '空位'}（人工复核时钟包地与负载电容对称）`);
        }
      });
    }
    if (execSteps.length) {
      lines.push(
        '',
        '## 2. 可执行修复脚本模板（嘉立创 V4.1+ `lceda-pro invoke` / 控制台 / Agent）',
        '```javascript',
        'async function drcCnt() { const r = await eda.pcb_Drc.check(true, false, true); return r === true ? 0 : Array.isArray(r) ? r.reduce((s, g) => s + (g.count || 1), 0) : 1; }',
        'let base = await drcCnt();',
        'async function withDrcGuard(label, applyFn, undoFn) { const res = await applyFn(); const next = await drcCnt(); if (next > base) { await undoFn(res); console.warn("ROLLBACK:", label, base, "->", next); return false; } base = next; console.log("OK:", label, "DRC=", next); return true; }',
        ...execSteps,
        'await eda.pcb_PrimitivePour.rebuildAllCopperRegions();',
        'console.log("FINAL_DRC:", await drcCnt());',
        '```'
      );
    }
    lines.push(
      '',
      '## 3. 验收闭环要求',
      '1. 修改完成后执行 `eda.pcb_PrimitivePour.rebuildAllCopperRegions()`（或 **工具 → 铺铜管理器 → 全部重建**）；',
      '2. 运行 **嘉立创原生严格 DRC** 确保 `0` 错误（若有新增违规立即回滚该步）；',
      '3. 重新打开 **下单前照妖镜** 复测，确认 `P0 = 0` 且风险数量减少 / 评分提升；',
      '4. 不要编造 50Ω/90Ω/100Ω 阻抗数值，如改了叠层请同步在报告注明。'
    );
    return lines.join('\n');
  }

  function renderMarkdownReport(result) {
    const lines = [
      `# 下单前照妖镜体检报告 — ${result.boardName}`,
      '',
      `- **投板评分**：**${result.score} / 100**（${result.verdictText}）`,
      `- **原生 DRC 对比**：${result.drc.executed ? (result.drc.count === 0 ? '✅ 0 错误' : `❌ ${result.drc.count} 项违规`) : '未执行'}`,
      `- **规模统计**：${result.stats.components} 器件 / ${result.stats.pads} 焊盘 / ${result.stats.traces} 走线 / ${result.stats.vias} 过孔 / ${result.stats.nets} 网络`,
      `- **风险统计**：P0 致命 **${result.counts.p0}** 项 · P1 高危/建议 **${result.counts.p1}** 项 · 提示 **${result.counts.info}** 项`,
      '',
      '> 诚实声明：仅做纯几何与电路结构防呆（不编造 50Ω/90Ω/100Ω 假阻抗数值）；全部计算在本地完成，未上传图纸。',
      '',
      '## 检出问题清单',
      '',
    ];
    if (!result.findings.length) {
      lines.push('未检出明显结构或高速盲区风险。');
    } else {
      result.findings.forEach((f, idx) => {
        const badge = f.severity === 'P0' ? '🔴 [P0 致命]' : (f.severity === 'P1' ? '🟠 [P1 复核]' : '🔵 [提示]');
        const loc = f.locationMm ? ` @ (${f.locationMm[0]}, ${f.locationMm[1]}) mm` : '';
        lines.push(`### ${idx + 1}. ${badge} ${f.ruleId} · ${f.title}${loc}`);
        lines.push(`- **焊出来会怎样**：${f.impact}`);
        lines.push(`- **怎么改**：${f.fix}`);
        lines.push('');
      });
    }
    if (result.waivedFindings && result.waivedFindings.length) {
      lines.push(`## 工程师豁免项（${result.waivedFindings.length} 项，不计入扣分与自动修复）`, '');
      result.waivedFindings.forEach((f, idx) => {
        lines.push(`${idx + 1}. [${f.severity} / ${f.ruleId}] ${f.title}（${f.target || '-'}）`);
      });
      lines.push('');
    }
    lines.push('---', '由开源工具 **LCEDA-Bringup 下单前照妖镜** 生成 · https://github.com/Wyy3119/lceda-bringup');
    return lines.join('\n');
  }

  function renderShareCardCanvas(result, canvas) {
    const W = 1080, H = 720;
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext('2d');

    // Clean light-industrial card background
    ctx.fillStyle = '#F8FAFC';
    ctx.fillRect(0, 0, W, H);
    // Top accent bar
    ctx.fillStyle = result.verdictColor;
    ctx.fillRect(0, 0, W, 12);

    // Header
    ctx.fillStyle = '#0F172A';
    ctx.font = 'bold 38px "Microsoft YaHei", "PingFang SC", sans-serif';
    ctx.fillText('下单前照妖镜 · 投板体检卡', 56, 78);
    ctx.fillStyle = '#64748B';
    ctx.font = '22px "Microsoft YaHei", "PingFang SC", sans-serif';
    ctx.fillText(`工程：${result.boardName}   ·   ${result.stats.components} 器件 / ${result.stats.traces} 走线 / ${result.stats.nets} 网络`, 56, 118);

    // Contrast box: DRC vs Mirror
    ctx.fillStyle = '#FFFFFF';
    ctx.strokeStyle = '#E2E8F0';
    ctx.lineWidth = 2;
    roundRect(ctx, 56, 152, 464, 154, 18);
    ctx.fill(); ctx.stroke();
    roundRect(ctx, 560, 152, 464, 154, 18);
    ctx.fill(); ctx.stroke();

    ctx.fillStyle = '#64748B';
    ctx.font = '22px "Microsoft YaHei", sans-serif';
    ctx.fillText('嘉立创原生 DRC', 88, 196);
    const drcOk = result.drc.executed && result.drc.count === 0;
    ctx.fillStyle = result.drc.executed ? (drcOk ? '#059669' : '#DC2626') : '#64748B';
    ctx.font = 'bold 48px "Microsoft YaHei", sans-serif';
    ctx.fillText(result.drc.executed ? (drcOk ? '0 错误 ✅' : `${result.drc.count} 项违规`) : '未执行', 88, 260);

    ctx.fillStyle = '#64748B';
    ctx.font = '22px "Microsoft YaHei", sans-serif';
    ctx.fillText('照妖镜风险评分', 592, 194);
    ctx.fillStyle = result.verdictColor;
    ctx.font = 'bold 48px "Microsoft YaHei", sans-serif';
    ctx.fillText(`${result.score} / 100`, 592, 248);
    ctx.font = 'bold 20px "Microsoft YaHei", sans-serif';
    ctx.fillText(result.verdictText, 592, 286);

    // Punchline banner
    ctx.fillStyle = '#0F172A';
    roundRect(ctx, 56, 326, 968, 52, 12);
    ctx.fill();
    ctx.fillStyle = '#F8FAFC';
    ctx.font = 'bold 22px "Microsoft YaHei", sans-serif';
    ctx.fillText(`DRC 通过 ≠ 焊出来能用！  本次拦下：P0 致命 ${result.counts.p0} 项  ·  P1 高危/建议 ${result.counts.p1} 项  ·  高速盲区 ${result.counts.hs} 项`, 82, 360);

    // Top 4 issues
    const top = result.findings.filter((f) => f.severity !== 'INFO').slice(0, 4);
    let y = 406;
    if (!top.length) {
      ctx.fillStyle = '#ECFDF5';
      roundRect(ctx, 56, y, 968, 120, 14);
      ctx.fill();
      ctx.fillStyle = '#047857';
      ctx.font = 'bold 30px "Microsoft YaHei", sans-serif';
      ctx.fillText('✅ 未发现明显电路或高速结构坑，建议按工单完成首电点测！', 88, y + 70);
    } else {
      for (const f of top) {
        const isP0 = f.severity === 'P0';
        ctx.fillStyle = isP0 ? '#FEF2F2' : '#FFFBEB';
        ctx.strokeStyle = isP0 ? '#FECACA' : '#FDE68A';
        roundRect(ctx, 56, y, 968, 60, 12);
        ctx.fill(); ctx.stroke();
        ctx.fillStyle = isP0 ? '#DC2626' : '#D97706';
        ctx.font = 'bold 19px "Microsoft YaHei", sans-serif';
        const badgeText = `[${f.severity}] ${f.ruleId}`;
        ctx.fillText(badgeText, 78, y + 37);
        const titleX = Math.max(216, 78 + Math.ceil(ctx.measureText(badgeText).width) + 20);
        ctx.fillStyle = '#0F172A';
        ctx.font = 'bold 20px "Microsoft YaHei", sans-serif';
        ctx.fillText(f.title.slice(0, 38), titleX, y + 37);
        y += 69;
      }
    }

    // Footer
    ctx.fillStyle = '#64748B';
    ctx.font = '18px "Microsoft YaHei", sans-serif';
    const wFoot = result.waivedCount > 0 ? ` · 含 ${result.waivedCount} 项工程师豁免` : '';
    ctx.fillText(`纯本地运行 · 不上传图纸 · 开源 MIT · github.com/Wyy3119/lceda-bringup${wFoot}`, 56, 692);
    ctx.fillText(`v${result.version}`, 965, 692);
    return canvas;
  }

  // ============ BOM 降本替换（直连嘉立创系统库 · 零假价格/零编造编号） ============
  const BOM_ALT_CATALOG = [
    { re: /^(LD|NCP|LM)1117.*3\.?3/i, alts: ['AMS1117-3.3'], note: 'LDO 降本：核对最大输入耐压、压差及输出电容 ESR（SOT-223 引脚通常一致）' },
    { re: /^AMS1117[-_ ]?3\.?3/i, alts: ['AMS1117-3.3'], note: '优先选用嘉立创基础库同封装 AMS1117-3.3，可免扩展库换料费' },
    { re: /^(FT232RL|FT232RQ|CP2102|CP2104|PL2303)/i, alts: ['CH340C', 'CH340N'], crossPkg: true, note: '国产免晶振 USB-UART：封装/引脚与原芯片不同，不可直接热换，需改原理图/PCB 并核对驱动' },
    { re: /^(MCP73831|BQ24040)/i, alts: ['TP4056', 'TC4056A'], crossPkg: true, note: '常用锂电充电替代：封装不同且需重新计算 PROG 充电电流电阻，需改板' },
    { re: /^(MAX485|ADM485)/i, alts: ['MAX485ESA', 'TP8485E'], note: '5V RS485 收发器平替：核对 5V 供电、SOP-8 封装与 ESD/温度等级' },
    { re: /^(SP3485|MAX3485)/i, alts: ['SIT3485E', 'SP3485EN'], note: '3.3V RS485 收发器平替：核对 3.3V 供电、SOP-8 封装与速率' },
    { re: /^(TJA1050|MCP2551)/i, alts: ['SIT1050T', 'TJA1050T'], note: '5V CAN 收发器平替：核对 SOP-8 引脚、终端电阻与波特率' },
    { re: /^SN65HVD230/i, alts: ['SIT65HVD230'], note: '3.3V CAN 收发器平替：核对 SOP-8 引脚与低功耗/斜率控制模式' },
    { re: /^STM32F103C8T6/i, alts: ['GD32F103C8T6', 'APM32F103CBT6'], crossPkg: true, note: '国产 Cortex-M3 替代候选：虽多为 LQFP-48，但主频/ADC/Flash/调试兼容性需固件实测，不可盲换' },
    { re: /^CH340G/i, alts: ['CH340C'], crossPkg: true, note: '内置时钟免晶振：可省 1 颗 12MHz 晶振 + 2 颗 22pF 电容（注意第 9 脚 XI 改为悬空/核对引脚定义）' },
    // 严格按功能区分比较器与运放（绝不把开漏比较器 LM393 当成运放 TL072/LM358/LM324 替换！）
    { re: /^LM393/i, alts: ['LM393DR2G', 'LM393'], note: '双路开漏电压比较器：核对同封装（SOP-8）、供电范围与输出上拉电阻' },
    { re: /^(LM358|LM2904)/i, alts: ['LM358DR2G', 'LM358'], note: '双路通用 BJT 运放：核对同封装（SOP-8）、共模范围与压摆率（不可用比较器替代）' },
    { re: /^LM324/i, alts: ['LM324DR', 'LM324'], note: '四路通用 BJT 运放：核对同封装（SOP-14）、供电范围与负载能力' },
    { re: /^(TL072|TL082)/i, alts: ['TL072CDR', 'TL082CDR'], crossPkg: true, note: '双路 JFET 高阻运放：不可盲换 BJT 运放 LM358 或比较器 LM393；请核对输入偏置电流、噪声与压摆率' },
    { re: /^NE5532/i, alts: ['NE5532DR', 'NE5532'], crossPkg: true, note: '双路低噪声音频运放：仅建议同系比价，不可盲换普通运放或比较器' },
    { re: /^LM2596/i, alts: ['LM2596S-5.0', 'XL1509-5.0E1'], note: '降压 DCDC 核验基础库同封装版本；跨型号需复核频率与电感/续流管' },
  ];

  // 经嘉立创 V4.1.128 系统库实机核验的常用阻容/LED 基础库编号（运行时仍逐颗实时复查 partClass=basic 与封装一致，绝不盲推！）
  const VERIFIED_BASIC_PASSIVES = {
    '0402|100NF': 'C1525', '0603|100NF': 'C14663', '0805|100NF': 'C49678',
    '0402|1NF': 'C1523', '0603|1NF': 'C1588', '0402|10NF': 'C15195',
    '0603|470PF': 'C1620', '0603|47NF': 'C1622', '0603|470NF': 'C1623',
    '0603|1UF': 'C15849', '0603|10UF': 'C19702', '0805|10UF': 'C15850',
    '0603|20PF': 'C1648', '0603|22PF': 'C1653',
    '0402|0R': 'C17168', '0603|0R': 'C21189',
    '0402|10R': 'C25077', '0805|10R': 'C17415', '0402|22R': 'C25092',
    '0603|33R': 'C23140', '0402|100R': 'C25076', '0603|100R': 'C22775',
    '0402|200R': 'C25087', '0402|220R': 'C25091', '0603|330R': 'C23138',
    '0402|470R': 'C25117', '0805|470R': 'C17710',
    '0402|1K': 'C11702', '0805|1K': 'C17513', '0402|2.2K': 'C25879',
    '0402|4.7K': 'C25900', '0603|4.7K': 'C23162', '0805|4.7K': 'C17673',
    '0603|4.99K': 'C23046', '0402|5.1K': 'C25905', '0603|5.1K': 'C23186',
    '0402|10K': 'C25744', '0603|10K': 'C25804', '0805|10K': 'C17414', '1206|10K': 'C17902',
    '0805|68K': 'C17801', '0402|100K': 'C25741', '0603|100K': 'C25803',
    '0603|120K': 'C25808', '0402|200K': 'C25764',
    '0603|LED_R': 'C2286', '0603|LED_W': 'C2290', '0805|LED_Y': 'C2296', '0805|LED_G': 'C2297',
  };

  function normalizePassiveVal(raw) {
    let s = String(raw || '').trim().toUpperCase().replace(/\s+/g, '').replace(/OHMS?|Ω/g, 'R');
    if (!s) return '';
    if (/^0(?:\.0+)?R?$/.test(s)) return '0R';
    let m = s.match(/^(\d+)([RKMG])(\d+)$/);
    if (m) return `${parseFloat(`${m[1]}.${m[3]}`)}${m[2]}`;
    m = s.match(/^(\d+(?:\.\d+)?)([KMG])R?$/);
    if (m) return `${parseFloat(m[1])}${m[2]}`;
    m = s.match(/^(\d+(?:\.\d+)?)R$/);
    if (m) return `${parseFloat(m[1])}R`;
    m = s.match(/^(\d+(?:\.\d+)?)(PF|NF|UF|ΜF|μF)$/);
    if (m) {
      const unit = m[2].replace('ΜF', 'UF').replace('μF', 'UF');
      const v = parseFloat(m[1]);
      if (unit === 'UF' && Math.abs(v - 0.47) < 1e-6) return '470NF';
      if (unit === 'UF' && Math.abs(v - 0.1) < 1e-6) return '100NF';
      if (unit === 'UF' && Math.abs(v - 0.047) < 1e-6) return '47NF';
      if (unit === 'UF' && Math.abs(v - 0.01) < 1e-6) return '10NF';
      if (unit === 'UF' && Math.abs(v - 0.001) < 1e-6) return '1NF';
      return `${v}${unit}`;
    }
    return '';
  }

  function normalizePkg(fp) {
    const s = String(fp || '').toUpperCase().replace(/\s+/g, '');
    if (!s) return '';
    let m = s.match(/(?:^|[_-])(0201|0402|0603|0805|1206|1210|2512)(?:$|[_-])/);
    if (m) return m[1];
    m = s.match(/[RCLD](0201|0402|0603|0805|1206|1210|2512)(?:$|[_-])/);
    if (m) return m[1];
    if (/SOT[-_]?223/.test(s)) return 'SOT-223';
    if (/SOT[-_]?23[-_]?5/.test(s)) return 'SOT-23-5';
    if (/SOT[-_]?23[-_]?6/.test(s)) return 'SOT-23-6';
    if (/SOT[-_]?23/.test(s)) return 'SOT-23';
    if (/SOT[-_]?89/.test(s)) return 'SOT-89';
    if (/(SOP|SOIC)[-_]?16/.test(s)) return 'SOP-16';
    if (/(SOP|SOIC)[-_]?8/.test(s)) return 'SOP-8';
    if (/TSSOP[-_]?20/.test(s)) return 'TSSOP-20';
    if (/LQFP[-_]?48/.test(s)) return 'LQFP-48';
    if (/LQFP[-_]?64/.test(s)) return 'LQFP-64';
    if (/LQFP[-_]?100/.test(s)) return 'LQFP-100';
    if (/SMA|DO[-_]?214AC/.test(s)) return 'SMA';
    if (/SMB|DO[-_]?214AA/.test(s)) return 'SMB';
    return s.split('_')[0];
  }

  function isRealLcscId(code) {
    const s = String(code || '').trim().toUpperCase();
    // 排除社区伪编号（C99xxxxxxx，如 EasyEDA 文档明确提醒的脏数据）
    if (!/^C\d+$/.test(s)) return false;
    if (/^C99\d{5,}$/.test(s)) return false;
    return true;
  }

  function extractPassiveValFromDesc(desc) {
    const m = String(desc || '').match(/(?:容值|阻值|电感值)\s*[:：]\s*([^;；\s]+)/);
    return m ? m[1].trim() : '';
  }

  function parseVoltageV(desc) {
    const s = String(desc || '').trim();
    if (!s) return null;
    let m = s.match(/(?:额定电压|工作电压|耐压)\s*[:：]\s*(\d+(?:\.\d+)?)\s*(K?V)/i);
    if (!m) m = s.match(/^(\d+(?:\.\d+)?)\s*(K?V)$/i);
    if (!m) return null;
    const v = parseFloat(m[1]);
    return /KV/i.test(m[2]) ? v * 1000 : v;
  }

  function extractKeySpecs(op, description) {
    const o = op || {};
    const specs = {};
    const pick = (k) => String(o[k] || '').trim();
    const voltRating = pick('Voltage Rating');
    if (voltRating) specs.voltage = voltRating;
    else {
      const m = String(description || '').match(/(?:额定电压|工作电压|耐压)\s*[:：]\s*([^;；\s]+)/);
      if (m) specs.voltage = m[1].trim();
    }
    const tol = pick('Tolerance');
    if (tol) specs.tolerance = tol;
    const tc = pick('Temperature Coefficient');
    if (tc) specs.tempCoeff = tc;
    const pwr = pick('Power(Watts)') || pick('Power');
    if (pwr) specs.power = pwr;
    const cpuSpeed = pick('CPU Maximum Speed');
    if (cpuSpeed) specs.cpuSpeed = cpuSpeed;
    const flash = pick('Program Storage Size');
    if (flash) specs.flash = flash;
    const ram = pick('RAM Size');
    if (ram) specs.ram = ram;
    const vcc = pick('Voltage - Supply');
    if (vcc) specs.supply = vcc;
    const io = pick('Number of I/O');
    if (io) specs.io = io;
    const temp = pick('Operating Temperature');
    if (temp) specs.temp = temp;
    const parts = [];
    if (specs.cpuSpeed) parts.push(specs.cpuSpeed);
    if (specs.flash) parts.push(`Flash ${specs.flash}`);
    if (specs.ram) parts.push(`RAM ${specs.ram}`);
    if (specs.supply) parts.push(specs.supply);
    if (specs.io) parts.push(`${specs.io} IO`);
    if (specs.voltage && !specs.supply) parts.push(specs.voltage);
    if (specs.tolerance) parts.push(specs.tolerance);
    if (specs.tempCoeff) parts.push(specs.tempCoeff);
    if (specs.power) parts.push(specs.power);
    if (specs.temp && !specs.cpuSpeed && !specs.voltage) parts.push(specs.temp);
    specs.summary = parts.join(' · ');
    return specs;
  }

  function parseMinSupplyV(s) {
    const m = String(s || '').match(/(\d+(?:\.\d+)?)\s*V/i);
    return m ? parseFloat(m[1]) : null;
  }

  function buildSpecDiff(cur, alt) {
    if (!cur || !alt) return { summary: '', warnings: [] };
    const cs = cur.specs || {}, as = alt.specs || {};
    const diffs = [], warnings = [];
    const cmp = (key, label) => {
      if (cs[key] && as[key] && cs[key].replace(/\s+/g, '') !== as[key].replace(/\s+/g, '')) {
        diffs.push(`${label} ${cs[key]}→${as[key]}`);
      }
    };
    cmp('cpuSpeed', '主频');
    cmp('flash', 'Flash');
    cmp('ram', 'RAM');
    cmp('supply', '供电');
    cmp('voltage', '耐压');
    cmp('tolerance', '精度');
    cmp('tempCoeff', '温漂');
    cmp('power', '功率');
    if (cs.supply && as.supply) {
      const cMin = parseMinSupplyV(cs.supply), aMin = parseMinSupplyV(as.supply);
      if (cMin != null && aMin != null && aMin > cMin + 0.05) {
        warnings.push(`最低供电电压收窄（${cs.supply} → ${as.supply}）`);
      }
    }
    if (cs.voltage && as.voltage) {
      const cv = parseVoltageV(cs.voltage), av = parseVoltageV(as.voltage);
      if (cv != null && av != null && av < cv) warnings.push(`耐压降低（${cv}V → ${av}V）`);
    }
    return { summary: diffs.join(' · '), warnings };
  }

  function extractLedColor(text) {
    const s = String(text || '');
    if (/翠绿|绿色|绿光|green|GHC|GRN|\b0603G\b/i.test(s)) return ['绿', /绿|green|GHC|GRN|0603G|0805G|0402G/i];
    if (/红色|红光|红灯|\bred\b|RHC|SUR|\b0603R\b/i.test(s)) return ['红', /红|red|RHC|0603R|0805R|0402R/i];
    if (/蓝色|蓝光|蓝灯|blue|BHC|\b0603B\b/i.test(s)) return ['蓝', /蓝|blue|BHC|0603B|0805B|0402B/i];
    if (/黄色|黄光|琥珀|yellow|amber|YHC|\b0603Y\b/i.test(s)) return ['黄', /黄|琥珀|yellow|amber|YHC|0603Y|0805Y|0402Y/i];
    if (/白色|白光|白灯|white|WHC|\b0603W\b/i.test(s)) return ['白', /白|white|WHC|0603W|0805W|0402W/i];
    return ['', null];
  }

  function devMeta(dev) {
    if (!dev || typeof dev !== 'object') return null;
    const op = dev.otherProperty || {};
    const sup = String(dev.supplierId || op['Supplier Part'] || '').trim();
    const clsRaw = String(op['JLCPCB Part Class'] || '').toLowerCase();
    const partClass = /basic|基础/.test(clsRaw) ? 'basic' : (/extended|扩展/.test(clsRaw) ? 'extended' : 'unknown');
    const fpRaw = dev.footprintName || (dev.footprint && dev.footprint.name) || op['Supplier Footprint'] || '';
    const mpn = String(dev.manufacturerId || op['Manufacturer Part'] || dev.name || '').trim();
    const mfr = String(dev.manufacturer || op['Manufacturer'] || '').trim();
    const val = String(op.Value || op.value || '').trim();
    const ds = String(op.Datasheet || '').trim();
    const desc = String(dev.description || op.Description || '').trim();
    const specs = extractKeySpecs(op, desc);
    return {
      uuid: dev.uuid || '',
      libraryUuid: dev.libraryUuid || '',
      name: String(dev.name || mpn || ''),
      supplierId: sup,
      partClass,
      partClassLabel: partClass === 'basic' ? '基础库' : (partClass === 'extended' ? '扩展库' : '库类型未知'),
      footprint: fpRaw,
      pkg: normalizePkg(fpRaw),
      mpn,
      mfr,
      value: val,
      datasheet: ds,
      description: desc.slice(0, 90),
      specs,
    };
  }

  async function scanBomCostDown(board, edaRef, onProgress) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !api.lib_Device) throw new Error('当前环境未检测到嘉立创器件库 API（eda.lib_Device）。');
    const comps = ((board && board.components) || []).filter((c) => {
      const des = String(c.designator || '').trim();
      if (!des || /^(MH|H|MNT|FID|TP|HOLE|MARK)\d*$/i.test(des)) return false;
      const fp = String(c.footprint || '').trim();
      if (/QRCODE|QR[-_]?CODE|LOGO|FIDUCIAL|MOUNT.?HOLE|NPTH|TEST.?POINT/i.test(fp)) return false;
      return true;
    });
    const groups = new Map();
    for (const c of comps) {
      const pkg = normalizePkg(c.footprint);
      const rawKey = (c.supplierId || c.mpn || c.name || c.value || c.designator).trim();
      const gKey = `${rawKey.toUpperCase()}|${pkg}`;
      if (!groups.has(gKey)) {
        groups.set(gKey, {
          key: gKey,
          sample: c,
          designators: [],
          compIds: [],
          pkg,
          supplierId: String(c.supplierId || '').trim().toUpperCase(),
          mpn: String(c.mpn || '').trim(),
          name: String(c.name || '').trim(),
          value: String(c.value || '').trim(),
          role: c.role || inferRole(c),
        });
      }
      const g = groups.get(gKey);
      g.designators.push(c.designator);
      if (c.id) g.compIds.push(c.id);
    }

    const list = Array.from(groups.values()).slice(0, 40);
    const items = [];
    let basicCount = 0, extendedCount = 0, notFoundCount = 0, dropInCount = 0, reviewAltCount = 0;

    const lookupCache = new Map();
    const lookupByC = async (code) => {
      const key = String(code || '').trim().toUpperCase();
      if (!/^C\d+$/.test(key)) return null;
      if (lookupCache.has(key)) return lookupCache.get(key);
      let found = null;
      try {
        if (api.lib_Device.searchByProperties) {
          const r = await api.lib_Device.searchByProperties({ supplierId: key }, undefined, undefined, undefined, 2, 1);
          if (Array.isArray(r) && r.length) found = devMeta(r[0]);
        }
      } catch (_) {}
      if (!found) {
        try {
          if (api.lib_Device.getByLcscIds) {
            const r = await api.lib_Device.getByLcscIds(key);
            const first = Array.isArray(r) ? r[0] : (r && typeof r === 'object' ? (r[key] || Object.values(r)[0]) : null);
            if (first) found = devMeta(first);
          }
        } catch (_) {}
      }
      lookupCache.set(key, found);
      return found;
    };

    const searchCache = new Map();
    const searchDevs = async (kw, pageSize) => {
      if (!kw || !api.lib_Device.search) return [];
      const ck = `${kw}|${pageSize || 8}`;
      if (searchCache.has(ck)) return searchCache.get(ck);
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const r = await api.lib_Device.search(kw, undefined, undefined, undefined, pageSize || 8, 1);
          const out = Array.isArray(r) ? r.map(devMeta).filter(Boolean) : [];
          searchCache.set(ck, out);
          return out;
        } catch (e) {
          if (attempt === 0 && /DOCUMENT_NOT_READY|尚未初始化/i.test(String(e && (e.code || e.message) || e))) {
            await new Promise((res) => setTimeout(res, 1500));
            continue;
          }
          return [];
        }
      }
      return [];
    };

    // 并发预取全部已知 C 编号与常用基础库候选，大板扫描可提速约 3–5×（纯官方 searchByProperties 接口）
    const prefetchIds = new Set();
    for (const g of list) {
      if (/^C\d+$/.test(g.supplierId)) prefetchIds.add(g.supplierId);
      const normPkg = g.pkg || '';
      if ((g.role === 'resistor' || g.role === 'capacitor') && normPkg) {
        const pv = normalizePassiveVal(g.value || g.name);
        const kid = pv ? VERIFIED_BASIC_PASSIVES[`${normPkg}|${pv}`] : null;
        if (kid) prefetchIds.add(kid);
      }
    }
    if (prefetchIds.size >= 2 && api.lib_Device.searchByProperties) {
      const pArr = Array.from(prefetchIds);
      const CONC = 6;
      for (let i = 0; i < pArr.length; i += CONC) {
        await Promise.all(pArr.slice(i, i + CONC).map((code) => lookupByC(code)));
      }
    }

    for (let gi = 0; gi < list.length; gi++) {
      const g = list[gi];
      if (typeof onProgress === 'function') {
        try { onProgress(gi + 1, list.length, `${g.designators.slice(0, 3).join(',')} ${g.mpn || g.name || g.value || ''}`.trim()); } catch (_) {}
      }
      let cur = null;
      if (g.supplierId) cur = await lookupByC(g.supplierId);
      if (!cur && (g.mpn || g.name)) {
        const hits = await searchDevs(g.mpn || g.name, 4);
        cur = hits.find((h) => (g.mpn && h.mpn.toUpperCase() === g.mpn.toUpperCase()) || (g.pkg && h.pkg === g.pkg)) || hits[0] || null;
      }

      if (!cur) notFoundCount++;
      else if (cur.partClass === 'basic') basicCount++;
      else if (cur.partClass === 'extended') extendedCount++;

      const probeText = `${g.mpn} ${g.name} ${cur ? cur.mpn : ''}`.trim();
      const catHit = BOM_ALT_CATALOG.find((e) => e.re.test(probeText));
      let status = 'extended_no_alt';
      let note = '';
      let swapCand = null;
      const advisoryAlts = [];

      if (cur && cur.partClass === 'basic' && isRealLcscId(cur.supplierId)) {
        status = 'basic_ok';
        note = '已是嘉立创基础库，无 SMT 换料费。';
      } else {
        // 1. 先搜同封装、同规格的立创基础库直替（严格过滤 C99* 社区伪编号 + 仅限 Basic Part 且封装一致！）
        const searchTerms = [];
        let colorRe = null;
        const descVal = cur ? extractPassiveValFromDesc(cur.description) : '';
        const isLed = g.role === 'led' || /^LED\d*/i.test(g.designators[0] || '') || /发光二极管/i.test(cur ? cur.description : '');
        const isPptc = /^F\d+/i.test(g.designators[0] || '') || /自恢复保险丝|PPTC/i.test(`${g.mpn} ${g.name} ${cur ? cur.description : ''}`);
        const normPkg = g.pkg || (cur && cur.pkg) || '';
        // 0. 常用阻容/LED 优先查已核验基础库直替索引，并实时向系统库二次核验确认仍为 Basic Part + 同封装！
        if ((g.role === 'resistor' || g.role === 'capacitor') && normPkg) {
          const pVal = normalizePassiveVal(descVal || (cur && cur.value) || g.value || g.name);
          const knownId = pVal ? VERIFIED_BASIC_PASSIVES[`${normPkg}|${pVal}`] : null;
          if (knownId && (!cur || knownId !== cur.supplierId)) {
            const live = await lookupByC(knownId);
            if (live && live.partClass === 'basic' && isRealLcscId(live.supplierId) && live.pkg === normPkg) {
              swapCand = live;
            }
          }
        } else if (isLed && normPkg) {
          const [colCn] = extractLedColor(`${g.mpn} ${g.name} ${cur ? cur.description : ''}`);
          const colKey = colCn === '红' ? 'LED_R' : (colCn === '绿' ? 'LED_G' : (colCn === '蓝' ? 'LED_B' : (colCn === '黄' ? 'LED_Y' : (colCn === '白' ? 'LED_W' : ''))));
          const knownId = colKey ? VERIFIED_BASIC_PASSIVES[`${normPkg}|${colKey}`] : null;
          if (knownId && (!cur || knownId !== cur.supplierId)) {
            const live = await lookupByC(knownId);
            if (live && live.partClass === 'basic' && isRealLcscId(live.supplierId) && live.pkg === normPkg) {
              swapCand = live;
            }
          }
        }
        if (!swapCand) {
          if (g.role === 'resistor' || g.role === 'capacitor') {
            const val = g.value || descVal || (cur && cur.value) || g.name;
            if (val && normPkg) searchTerms.push(`${val} ${normPkg}`);
          } else if (isLed && normPkg) {
            const [colCn, colPat] = extractLedColor(`${g.mpn} ${g.name} ${cur ? cur.description : ''}`);
            colorRe = colPat;
            if (colCn) searchTerms.push(`LED ${normPkg} ${colCn}`);
            searchTerms.push(`KT-${normPkg}${colCn === '绿' ? 'G' : (colCn === '红' ? 'R' : (colCn === '蓝' ? 'B' : ''))}`);
          } else if (catHit && !catHit.crossPkg) {
            for (const a of catHit.alts) searchTerms.push(a);
          } else if (g.mpn || (cur && cur.mpn)) {
            searchTerms.push(g.mpn || cur.mpn);
          }
          for (const term of searchTerms.slice(0, 2)) {
            const cands = await searchDevs(term, 12);
            const pick = cands.find((d) =>
              d.partClass === 'basic' &&
              isRealLcscId(d.supplierId) &&
              (!cur || d.supplierId !== cur.supplierId) &&
              (!normPkg || d.pkg === normPkg) &&
              (!colorRe || colorRe.test(`${d.name} ${d.mpn} ${d.description}`))
            );
            if (pick) {
              swapCand = pick;
              break;
            }
          }
        }
        // 2. 再查跨系列/跨封装平替建议（同样排除 C99* 社区伪编号与自身料号，只展示绝不盲换）
        if (catHit && catHit.crossPkg) {
          for (const a of catHit.alts.slice(0, 2)) {
            const hits = await searchDevs(a, 6);
            const fresh = hits.filter((h) => isRealLcscId(h.supplierId) && (!cur || h.supplierId !== cur.supplierId));
            const best = fresh.find((h) => h.partClass === 'basic') || fresh[0] || null;
            if (best) advisoryAlts.push(best);
          }
        }
        // 3. 电容耐压防降额护卫：优先读取结构化 otherProperty['Voltage Rating']，兼容中文描述
        let deratingNote = '';
        if (swapCand && g.role === 'capacitor' && cur) {
          const vCur = parseVoltageV((cur.specs && cur.specs.voltage) || cur.description);
          const vAlt = parseVoltageV((swapCand.specs && swapCand.specs.voltage) || swapCand.description);
          if (vCur != null && vAlt != null && vAlt < vCur) {
            deratingNote = `⚠️ 耐压降额提醒：原件额定 ${vCur}V，基础库候选 ${swapCand.supplierId} 为 ${vAlt}V。请先确认所在电源轨电压 ≤ ${vAlt}V 且无需高压/车规裕量后再手动替换！`;
            advisoryAlts.unshift(swapCand);
            swapCand = null;
          }
        }
        if (isPptc && !swapCand && !advisoryAlts.length && g.pkg) {
          const hits = await searchDevs(`PPTC ${g.pkg}`, 6);
          const best = hits.find((h) => h.partClass === 'basic' && isRealLcscId(h.supplierId) && h.pkg === g.pkg);
          if (best) advisoryAlts.push(best);
        }
        if (swapCand) {
          status = 'drop_in_basic';
          dropInCount++;
          note = (catHit && catHit.note) || `已找到立创基础库同封装（${swapCand.pkg || g.pkg}）候选，可一键试换（核对耐压/精度/电流${isLed ? '/正向压降Vf' : ''}）。`;
        } else if (advisoryAlts.length) {
          status = 'review_alt';
          reviewAltCount++;
          note = deratingNote || (catHit && catHit.note) || '找到同封装参考候选，请人工核对保持电流/跳闸电流/耐压等关键参数后再替换。';
        } else if (!cur) {
          status = 'not_found';
          note = '未在立创系统库检索到此料号（可能是 AI 编造编号/无 C 编号/本地库器件），打板前请人工核实！';
        } else {
          status = 'extended_no_alt';
          note = isLed
            ? '当前 LED 为扩展库（已过滤 C99 社区伪编号），未命中同封装同色基础库直替。'
            : '当前为扩展库（已过滤 C99 社区伪编号），暂未自动命中同封装基础库平替（SMT 换料费与实时库存请以立创下单页为准）。';
        }
      }

      const swapDiff = (cur && swapCand) ? buildSpecDiff(cur, swapCand) : null;
      const advisoryWithDiff = advisoryAlts.map((a) => Object.assign({}, a, { specDiff: cur ? buildSpecDiff(cur, a) : { summary: '', warnings: [] } }));
      items.push({
        key: g.key,
        designators: g.designators,
        compIds: g.compIds,
        qty: g.designators.length,
        pkg: g.pkg || (cur && cur.pkg) || '',
        displayName: g.mpn || g.name || g.value || g.designators[0],
        currentSupplierId: g.supplierId || (cur && cur.supplierId) || '',
        current: cur,
        status,
        note,
        swapCandidate: swapCand ? Object.assign({}, swapCand, { specDiff: swapDiff || { summary: '', warnings: [] } }) : null,
        advisoryAlts: advisoryWithDiff,
      });
    }

    const order = { drop_in_basic: 0, not_found: 1, review_alt: 2, extended_no_alt: 3, basic_ok: 4 };
    items.sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9));

    // BOM 合单提示：同一封装 + 同一阻/容值却使用 ≥2 个不同立创编号（重复占 SMT 飞达料盘）
    const valGroups = new Map();
    for (const it of items) {
      const rawVal = (it.current && extractPassiveValFromDesc(it.current.description)) || (it.current && it.current.value) || '';
      if (!rawVal || !it.pkg) continue;
      const normVal = normalizePassiveVal(rawVal) || rawVal.toUpperCase();
      const vk = `${it.pkg}|${normVal}`;
      if (!valGroups.has(vk)) valGroups.set(vk, { pkg: it.pkg, val: rawVal, normVal, items: [] });
      valGroups.get(vk).items.push(it);
    }
    const consolidateTips = [];
    for (const vg of valGroups.values()) {
      const codes = new Set(vg.items.map((x) => x.currentSupplierId).filter(Boolean));
      if (vg.items.length >= 2 && codes.size >= 2) {
        consolidateTips.push(`${vg.val} (${vg.pkg}) 拆成了 ${codes.size} 种料号（${Array.from(codes).join(' / ')}），合并为同款基础库编号可减少 SMT 换料费。`);
      }
    }

    return {
      totalGroups: items.length,
      truncatedGroups: Math.max(0, groups.size - list.length),
      basicCount,
      extendedCount,
      notFoundCount,
      dropInCount,
      reviewAltCount,
      consolidateTips,
      estFeeSavedNote: dropInCount > 0
        ? `按嘉立创 SMT 换料费参考口径，替换掉这 ${dropInCount} 种扩展库/未入库物料约省 ¥${dropInCount * 20} 换料费（不含芯片差价，实时单价与库存请以立创商城下单页为准）。`
        : '实时单价、库存与最终 SMT 换料费请以嘉立创下单页为准（插件绝不编造价格）。',
      items,
    };
  }

  function renderBomCsv(bomReport) {
    const csvEsc = (v) => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const header = ['位号', '数量', '封装', '当前型号', '当前立创编号', '库类别', '当前关键参数', '状态', '推荐平替编号', '推荐型号', '推荐库类别', '参数差异', '核对说明', '规格书'];
    const rows = [header.map(csvEsc).join(',')];
    for (const it of (bomReport.items || [])) {
      const alt = it.swapCandidate || (it.advisoryAlts && it.advisoryAlts[0]) || null;
      const diffTxt = alt && alt.specDiff ? [alt.specDiff.summary, ...(alt.specDiff.warnings || [])].filter(Boolean).join('；') : '';
      rows.push([
        it.designators.join(' '),
        it.qty,
        it.pkg,
        it.displayName,
        it.currentSupplierId,
        it.current ? it.current.partClassLabel : '未命中',
        it.current && it.current.specs ? it.current.specs.summary : '',
        it.status,
        alt ? alt.supplierId : '',
        alt ? alt.mpn : '',
        alt ? alt.partClassLabel : '',
        diffTxt,
        it.note,
        alt ? (alt.datasheet || '') : (it.current ? (it.current.datasheet || '') : ''),
      ].map(csvEsc).join(','));
    }
    return '\uFEFF' + rows.join('\r\n');
  }

  function renderLcscOrderCsv(bomReport) {
    const csvEsc = (v) => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const header = ['商品编号', '型号', '封装', '品牌', '单套用量', '位号', '备注'];
    const rows = [header.map(csvEsc).join(',')];
    for (const it of (bomReport.items || [])) {
      const useSwap = it.status === 'drop_in_basic' && it.swapCandidate && it.swapCandidate.supplierId;
      let cid = '';
      let mpn = it.displayName || '';
      let pkg = it.pkg || '';
      let mfr = '';
      let note = '';
      if (useSwap) {
        const sc = it.swapCandidate;
        cid = sc.supplierId || '';
        mpn = sc.mpn || sc.name || it.displayName || '';
        pkg = sc.pkg || it.pkg || '';
        mfr = sc.mfr || '';
        const warns = (sc.specDiff && sc.specDiff.warnings && sc.specDiff.warnings.length) ? `；⚠️${sc.specDiff.warnings.join('；')}` : '';
        note = `已自动优选立创基础库直替${it.currentSupplierId ? `（原:${it.currentSupplierId}）` : ''}${warns}`;
      } else {
        cid = it.currentSupplierId || (it.current && it.current.supplierId) || '';
        mpn = (it.current && it.current.mpn) || it.displayName || '';
        mfr = (it.current && it.current.mfr) || '';
        if (it.status === 'basic_ok') {
          note = '基础库物料（下单前请在立创商城核对实时库存与交期）';
        } else if (it.status === 'review_alt') {
          const adv = (it.advisoryAlts && it.advisoryAlts[0]) || null;
          const warns = (adv && adv.specDiff && adv.specDiff.warnings && adv.specDiff.warnings.length) ? `（⚠️${adv.specDiff.warnings.join('；')}）` : '';
          note = `保留原型号；平替参考 ${adv ? `${adv.supplierId} ${adv.mpn}`.trim() : ''}${warns}，需核对参数/封装后手动更换`;
        } else if (it.status === 'not_found') {
          note = '未命中立创系统库，请在立创商城配单页手动补录 C 编号';
        } else {
          note = '扩展库物料（无同封装基础库直替，以立创商城实时报价为准）';
        }
      }
      rows.push([
        cid,
        mpn,
        pkg,
        mfr,
        it.qty,
        (it.designators || []).join(' '),
        note,
      ].map(csvEsc).join(','));
    }
    return '\uFEFF' + rows.join('\r\n');
  }

  async function swapOneBomItemIntoTx(api, item, candidate, tx) {
    if (!item || item.status !== 'drop_in_basic' || !candidate || !candidate.supplierId) return false;
    let count = 0;
    for (const cid of (item.compIds || [])) {
      const raw = await api.pcb_PrimitiveComponent.get(cid);
      if (!raw) continue;
      const wasLocked = safeGet(raw, 'getState_PrimitiveLock', 'primitiveLock') === true;
      const fromSupplierId = String(safeGet(raw, 'getState_SupplierId', 'supplierId') || '');
      const fromMpn = String(safeGet(raw, 'getState_ManufacturerId', 'manufacturerId') || '');
      const fromMfr = String(safeGet(raw, 'getState_Manufacturer', 'manufacturer') || '');
      const fromName = String(safeGet(raw, 'getState_Name', 'name') || '');
      const fromOther = Object.assign({}, safeGet(raw, 'getState_OtherProperty', 'otherProperty') || {});
      if (wasLocked) {
        try { await api.pcb_PrimitiveComponent.modify(cid, { primitiveLock: false }); } catch (_) {}
      }
      const nextOther = Object.assign({}, fromOther, {
        'Supplier Part': candidate.supplierId,
        'JLCPCB Part Class': 'Basic Part',
      });
      if (candidate.datasheet) nextOther.Datasheet = candidate.datasheet;
      await api.pcb_PrimitiveComponent.modify(cid, {
        supplierId: candidate.supplierId,
        manufacturerId: candidate.mpn || fromMpn,
        manufacturer: candidate.mfr || fromMfr,
        name: candidate.value || candidate.mpn || fromName,
        otherProperty: nextOther,
      });
      if (wasLocked) {
        try { await api.pcb_PrimitiveComponent.modify(cid, { primitiveLock: true }); } catch (_) {}
      }
      tx.swappedComps.push({ id: cid, fromSupplierId, fromMpn, fromMfr, fromName, fromOther, wasLocked });
      count++;
    }
    if (count > 0) {
      tx.actions.push(`[已试换基础库] ${item.designators.join(', ')} → ${candidate.supplierId} (${candidate.mpn || candidate.name}，${candidate.pkg || item.pkg})（请同步核对原理图位号与耐压/精度）`);
      return true;
    }
    return false;
  }

  async function applyBomSwapPreview(item, candidate, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !api.pcb_PrimitiveComponent || !api.pcb_PrimitiveComponent.modify || !api.pcb_PrimitiveComponent.get) {
      throw new Error('当前嘉立创版本未开放修改器件属性 API。');
    }
    if (!item || item.status !== 'drop_in_basic' || !candidate || !candidate.supplierId) {
      throw new Error('仅允许对「同封装 + 已命中立创基础库」的平替执行一键试换；跨封装方案请改原理图/PCB。');
    }
    const tx = { swappedComps: [], actions: [], skipped: [] };
    await swapOneBomItemIntoTx(api, item, candidate, tx);
    return tx;
  }

  async function applyBomBatchSwapPreview(items, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !api.pcb_PrimitiveComponent || !api.pcb_PrimitiveComponent.modify || !api.pcb_PrimitiveComponent.get) {
      throw new Error('当前嘉立创版本未开放修改器件属性 API。');
    }
    const tx = { swappedComps: [], actions: [], skipped: [] };
    for (const item of (items || [])) {
      if (!item || item.status !== 'drop_in_basic' || !item.swapCandidate || !item.swapCandidate.supplierId) continue;
      try {
        await swapOneBomItemIntoTx(api, item, item.swapCandidate, tx);
      } catch (err) {
        tx.skipped.push(`${item.designators.join(', ')}：${err && err.message ? err.message : String(err)}`);
      }
    }
    return tx;
  }

  async function rollbackBomSwap(tx, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !tx || !tx.swappedComps || !api.pcb_PrimitiveComponent || !api.pcb_PrimitiveComponent.modify) return { restored: 0 };
    for (const s of tx.swappedComps) {
      try {
        if (s.wasLocked) await api.pcb_PrimitiveComponent.modify(s.id, { primitiveLock: false });
        await api.pcb_PrimitiveComponent.modify(s.id, {
          supplierId: s.fromSupplierId,
          manufacturerId: s.fromMpn,
          manufacturer: s.fromMfr,
          name: s.fromName,
          otherProperty: s.fromOther,
        });
        if (s.wasLocked) await api.pcb_PrimitiveComponent.modify(s.id, { primitiveLock: true });
      } catch (_) {}
    }
    return { restored: tx.swappedComps.length };
  }

  // ============ 焊后上电点测单与故障反向追踪（直接移植本仓库 bringup_plan.py / fault_tracer.py，不重复造 iBOM 轮子） ============
  function inferNominalV(net) {
    const u = String(net || '').toUpperCase();
    if (/24\s*V/.test(u)) return 24.0;
    if (/12\s*V/.test(u)) return 12.0;
    if (/VBUS|5\s*V|5\.0\s*V|\bV5\b/.test(u)) return 5.0;
    if (/VBAT|3\.7\s*V|4\.2\s*V/.test(u)) return 3.7;
    if (/3V3|3\.3\s*V|V3P3/.test(u)) return 3.3;
    if (/2V8|2\.8\s*V/.test(u)) return 2.8;
    if (/2V5|2\.5\s*V/.test(u)) return 2.5;
    if (/1V8|1\.8\s*V/.test(u)) return 1.8;
    if (/1V2|1\.2\s*V/.test(u)) return 1.2;
    return null;
  }

  function bestProbePad(board, net) {
    const comps = (board && board.components) || [];
    const compMap = new Map(comps.map((c) => [c.designator, c]));
    const pads = ((board && board.pads) || []).filter((p) => p.net === net);
    if (!pads.length) return null;
    const score = (p) => {
      const des = String(p.designator || p.des || '');
      const comp = compMap.get(des);
      const role = (comp && comp.role) || (comp ? inferRole(comp) : '');
      const isTp = role === 'testpoint' || /^TP\d*/i.test(des) || (des === 'BOARD' && !p.hole && Math.max(p.w || 0, p.h || 0) >= 0.8);
      const isTht = p.layer === 12 || (p.hole && p.hole > 0);
      const area = Math.max(p.w || 0.4, 0.2) * Math.max(p.h || 0.4, 0.2);
      const isConn = role === 'connector' || /^J\d+/i.test(des);
      const isFineIc = role === 'ic' && area < 0.6;
      return (isTp ? 100 : 0) + (isConn ? 28 : 0) + (isTht ? 18 : 0) + (isFineIc ? -40 : 0) + Math.min(area * 8, 25);
    };
    const best = pads.slice().sort((a, b) => score(b) - score(a))[0];
    return {
      net,
      id: best.id || '',
      designator: best.designator || best.des || 'PAD',
      padNum: best.padNum || '',
      layer: best.layer || 1,
      x: round2(best.x),
      y: round2(best.y),
      label: `${best.designator || best.des || 'PAD'}.${best.padNum || '?'} @ (${round2(best.x)}, ${round2(best.y)}) mm`,
    };
  }

  function buildCompNetMap(board) {
    const map = new Map();
    for (const p of ((board && board.pads) || [])) {
      const des = String(p.designator || p.des || '').trim();
      if (!des || des === 'BOARD' || !p.net) continue;
      if (!map.has(des)) map.set(des, new Set());
      map.get(des).add(p.net);
    }
    return map;
  }

  function discoverPowerTree(board) {
    const comps = (board && board.components) || [];
    const compMap = new Map(comps.map((c) => [c.designator, Object.assign({}, c, { role: c.role || inferRole(c) })]));
    const compNets = buildCompNetMap(board);
    const allNets = new Set();
    for (const p of ((board && board.pads) || [])) if (p.net) allNets.add(p.net);
    const powerNets = Array.from(allNets).filter(isPowerNet).sort();
    const gndNets = Array.from(allNets).filter(isGndNet).sort();

    const rails = powerNets.map((pnet) => {
      const caps = [], ics = [], tps = [];
      for (const [des, nets] of compNets.entries()) {
        if (!nets.has(pnet)) continue;
        const c = compMap.get(des);
        if (!c) continue;
        if (c.role === 'capacitor' && Array.from(nets).some(isGndNet)) caps.push(des);
        else if (c.role === 'testpoint') tps.push(des);
        else if (c.role === 'ic' || c.role === 'regulator') ics.push(c.designator);
      }
      return {
        net: pnet,
        nominalV: inferNominalV(pnet),
        decouplingCaps: caps.sort(),
        connectedIcs: ics.sort().slice(0, 10),
        dedicatedTps: tps.sort(),
        probe: bestProbePad(board, pnet),
      };
    });

    const links = [];
    for (const [des, nets] of compNets.entries()) {
      const c = compMap.get(des);
      if (!c || (c.role !== 'regulator' && c.role !== 'protection' && c.role !== 'inductor')) continue;
      const hitPwr = Array.from(nets).filter(isPowerNet);
      if (hitPwr.length < 2) continue;
      hitPwr.sort((a, b) => (-(inferNominalV(a) || 0)) - (-(inferNominalV(b) || 0)) || (/\b(VBUS|VIN)\b/i.test(a) ? -1 : (/\b(VBUS|VIN)\b/i.test(b) ? 1 : 0)) || a.localeCompare(b));
      links.push({
        designator: des,
        component: `${des} ${c.mpn || c.name || ''}`.trim(),
        role: c.role,
        fromNet: hitPwr[0],
        toNet: hitPwr[hitPwr.length - 1],
      });
    }
    return { gndNets, powerRails: rails, powerLinks: links, gndProbe: gndNets.length ? bestProbePad(board, gndNets[0]) : null };
  }

  const SUSPECT_PRIO = {
    power_short: {
      capacitor: [1, 'MLCC 去耦电容（最易连锡、击穿或受热微裂短路）'],
      protection: [2, 'TVS / ESD / 保险丝保护器件（最易被静电击穿）'],
      regulator: [3, 'LDO / DC-DC 稳压器（输入输出击穿或焊反）'],
      connector: [4, '外部接口 / 排针（焊盘密集易连锡）'],
      ic: [5, '主控 / 外设 IC（引脚桥连或损坏）'],
      inductor: [6, '电感 / 磁珠'],
      led: [7, '指示灯 / 二极管'],
      resistor: [8, '偏置 / 限流电阻'],
    },
    power_missing: {
      protection: [1, '供电主干保险丝 / 保护管（先测两端是否导通或熔断）'],
      regulator: [2, 'LDO / DC-DC 稳压芯片（测 VIN / EN / VOUT）'],
      connector: [3, '电源输入接口（确认 5V/VIN 是否进入板卡）'],
      inductor: [4, '串联电感 / 磁珠（查虚焊或开路）'],
      resistor: [5, '供电配置电阻（如 CC 下拉 / 使能分压）'],
      capacitor: [6, '储能滤波电容'],
      led: [7, '电源指示灯'],
      ic: [8, '下游负载芯片（查是否过载拉垮）'],
    },
    signal: {
      resistor: [1, '上下拉 / 端接 / 限流电阻（查阻值、虚焊与漏焊）'],
      protection: [2, 'ESD / TVS 保护管（击穿会把信号拉死）'],
      connector: [3, '对外接口 / 排针（查线序交叉与连锡）'],
      crystal: [4, '晶振与起振回路（查负载电容与波形）'],
      regulator: [5, '供电稳压器（确认外设电源正常）'],
      ic: [6, '主控 / 外设芯片（查引脚虚焊、方向与供电）'],
      capacitor: [7, '滤波 / 耦合电容'],
    },
  };

  function rankSuspectsForNets(board, targetNets, mode, limit) {
    const comps = (board && board.components) || [];
    const compMap = new Map(comps.map((c) => [c.designator, Object.assign({}, c, { role: c.role || inferRole(c) })]));
    const compNets = buildCompNetMap(board);
    const tSet = new Set(targetNets || []);
    const table = mode === 'power_short' ? SUSPECT_PRIO.power_short : (mode === 'power_missing' ? SUSPECT_PRIO.power_missing : SUSPECT_PRIO.signal);
    const out = [];
    for (const [des, nets] of compNets.entries()) {
      const hitNets = Array.from(nets).filter((n) => tSet.has(n)).sort();
      if (!hitNets.length) continue;
      const c = compMap.get(des);
      if (!c) continue;
      const [bp, br] = table[c.role] || [10, '关联器件'];
      const bridgesGnd = Array.from(nets).some(isGndNet);
      const bridgesPwr = Array.from(nets).some(isPowerNet);
      let prio = bp;
      let reason = br;
      if (mode === 'power_short' && bridgesGnd) { prio -= 0.5; reason = `直接跨接目标电源与 GND；${br}`; }
      else if (mode === 'power_missing' && c.role === 'resistor' && hitNets.some((n) => /CC/i.test(n))) { prio = 2.5; reason = 'Type-C CC 下拉电阻（决定双头 C 线是否输出 5V）'; }
      else if (mode === 'i2c_fault' && c.role === 'resistor' && bridgesPwr) { prio = 0.5; reason = 'I2C 上拉电阻（核查虚焊与阻值）'; }
      else if (mode === 'usb_fault' && c.role === 'resistor' && bridgesGnd) { prio = 0.5; reason = 'Type-C CC 下拉电阻（应为独立 5.1 kΩ 到 GND）'; }
      else if (mode === 'can_rs485_fault' && c.role === 'resistor') { prio = 0.5; reason = '总线端接/偏置电阻（复核约 120 Ω）'; }
      const hitPad = ((board && board.pads) || []).find((p) => (p.designator || p.des) === des && tSet.has(p.net));
      out.push({
        priority: prio,
        designator: des,
        compId: c.id || '',
        label: `${des} ${c.mpn || c.name || ''}`.trim(),
        role: c.role,
        bridgesGnd,
        matchedNets: hitNets,
        x: round2(c.x),
        y: round2(c.y),
        probePadId: (hitPad && hitPad.id) || '',
        probePadNum: (hitPad && hitPad.padNum) || '',
        layer: (hitPad && hitPad.layer) || c.layer || 1,
        reason,
      });
    }
    out.sort((a, b) => a.priority - b.priority || a.designator.localeCompare(b.designator));
    return out.slice(0, limit || 10);
  }

  function buildBringupPlan(board, auditResult) {
    const pt = discoverPowerTree(board);
    const allNets = new Set();
    for (const p of ((board && board.pads) || [])) if (p.net) allNets.add(p.net);
    const netArr = Array.from(allNets).sort();
    const gndRef = pt.gndProbe ? pt.gndProbe.label : '任意大面积 GND 焊盘';

    const stage0 = pt.powerRails.map((r, i) => ({
      stepId: `S0-${i + 1}`,
      net: r.net,
      probe: r.probe,
      gndProbe: pt.gndProbe,
      gndRef,
      action: `断电蜂鸣档/200Ω档，红黑表笔分别点 ${r.net} 与 GND`,
      criteria: '不长鸣（>50 Ω；允许电容充电瞬响后回升）',
      suspects: rankSuspectsForNets(board, [r.net], 'power_short', 3),
    }));

    const orderedRails = pt.powerRails.slice().sort((a, b) => (-(a.nominalV || 0)) - (-(b.nominalV || 0)) || (/\b(VBUS|VIN)\b/i.test(a.net) ? -1 : (/\b(VBUS|VIN)\b/i.test(b.net) ? 1 : 0)) || a.net.localeCompare(b.net));
    const stage1 = orderedRails.map((r, i) => ({
      stepId: `S1-${i + 1}`,
      net: r.net,
      nominalV: r.nominalV,
      probe: r.probe,
      expected: r.nominalV ? `${r.nominalV.toFixed(2)} V ± 5% (${(r.nominalV * 0.95).toFixed(2)}~${(r.nominalV * 1.05).toFixed(2)} V)` : '对照原理图确认标称电压',
      action: `限流上电（直流电压档），黑笔 GND、红笔点 ${r.net}`,
    }));

    const stage2 = [];
    const comps = (board && board.components) || [];
    const xtals = comps.filter((c) => (c.role || inferRole(c)) === 'crystal');
    const i2cNets = netArr.filter((n) => RE_I2C.test(n));
    const ccNets = netArr.filter((n) => RE_USB_CC.test(n));
    const uartNets = netArr.filter((n) => /(^|[_-])(TXD?|RXD?|UART\d*[_-](TX|RX)|USART\d*[_-](TX|RX))\d*($|[_-])/i.test(n));
    const diffPairs = findDiffPairs(allNets);
    if (xtals.length) {
      const x0 = xtals[0];
      stage2.push({
        stepId: `S2-${stage2.length + 1}`,
        topic: '晶振起振确认',
        targets: xtals.map((c) => c.designator),
        net: '',
        probe: { id: x0.id || '', compId: x0.id || '', net: '', layer: x0.layer || 1, x: round2(x0.x), y: round2(x0.y), label: `${x0.designator} @ (${round2(x0.x)}, ${round2(x0.y)}) mm` },
        action: '示波器 10× 探头轻触 OSC_OUT 脚，核对频率与幅值。',
      });
    }
    if (i2cNets.length) stage2.push({ stepId: `S2-${stage2.length + 1}`, topic: 'I2C 空闲电平', targets: i2cNets.slice(0, 4), net: i2cNets[0], probe: bestProbePad(board, i2cNets[0]), action: '空闲时 SDA/SCL 静态电压应接近上拉电源（如 3.3V），确认无拉死。' });
    if (ccNets.length) stage2.push({ stepId: `S2-${stage2.length + 1}`, topic: 'Type-C CC 供电', targets: ccNets, net: ccNets[0], probe: bestProbePad(board, ccNets[0]), action: '双头 C-to-C 线正反插，确认 VBUS 均稳定出 5V。' });
    if (uartNets.length) stage2.push({ stepId: `S2-${stage2.length + 1}`, topic: 'UART 串口核对', targets: uartNets.slice(0, 4), net: uartNets[0], probe: bestProbePad(board, uartNets[0]), action: '核对 TX↔RX 交叉接法，统一波特率测试收发无乱码。' });
    if (diffPairs.length) stage2.push({ stepId: `S2-${stage2.length + 1}`, topic: '差分总线验证', targets: diffPairs.slice(0, 3).map((d) => `${d.netP}/${d.netN}`), net: diffPairs[0].netP, probe: bestProbePad(board, diffPairs[0].netP), action: 'USB 验证稳定枚举；CAN/RS485 断电测两线间端接阻值（单端约 120Ω / 双端约 60Ω）。' });

    const preBlockers = ((auditResult && auditResult.findings) || []).filter((f) => f.severity === 'P0' || f.severity === 'P1').slice(0, 5);
    return {
      boardName: (board && board.name) || 'PCB',
      powerTree: pt,
      preBlockers,
      stage0,
      stage1,
      stage2,
    };
  }

  function traceFaultInBoard(board, query, auditResult) {
    const q = String(query || '').trim();
    if (!q) return { query: '', mode: 'empty', modeLabel: '请输入症状、网络或位号', targetNets: [], chain: [], probe: null, gndProbe: null, suspects: [], steps: [], findings: [] };
    const qLow = q.toLowerCase();
    const qUp = q.toUpperCase();
    const pt = discoverPowerTree(board);
    const comps = (board && board.components) || [];
    const compMap = new Map(comps.map((c) => [c.designator, c]));
    const compNets = buildCompNetMap(board);
    const allNets = new Set();
    for (const p of ((board && board.pads) || [])) if (p.net) allNets.add(p.net);
    const netArr = Array.from(allNets).sort();

    let mode = 'fuzzy_lookup';
    const exactComp = comps.find((c) => String(c.designator || '').toUpperCase() === qUp) || null;
    const exactNet = netArr.find((n) => n.toUpperCase() === qUp) || null;

    if (/短路|short|蜂鸣|长鸣|发烫|冒烟|过流|拉死|0欧|0ω/.test(qLow)) mode = 'power_short';
    else if (/没电|没电压|无电压|无输出|0v|不上电|不供电|掉压|欠压|灯不亮|no power/.test(qLow)) mode = 'power_missing';
    else if (/usb|type-?c|c口|cc[12]|枚举|无法识别|识别不到|d\+|d-/.test(qLow)) mode = 'usb_fault';
    else if (/i2c|iic|sda|scl|oled|传感器|无响应|nack|读不到/.test(qLow)) mode = 'i2c_fault';
    else if (/can|rs485|485|差分|丢包/.test(qLow)) mode = 'can_rs485_fault';
    else if (/uart|usart|串口|乱码|晶振|osc|boot|nrst|reset|复位|死机|启动|swd|下载|烧录/.test(qLow)) mode = 'uart_boot_fault';
    else if (exactComp) mode = 'component_lookup';
    else if (exactNet) mode = isPowerNet(exactNet) ? 'power_short' : 'net_lookup';

    const matchRails = () => {
      const hit = pt.powerRails.filter((r) => {
        const ru = r.net.toUpperCase().replace(/^\+/, '');
        return r.net.toUpperCase() === qUp || (ru.length >= 2 && qUp.includes(ru));
      });
      if (hit.length) return hit;
      const vHint = /24\s*V/.test(qUp) ? 24 : (/12\s*V/.test(qUp) ? 12 : (/VBUS|5\s*V|\bV5\b/.test(qUp) ? 5 : (/3V3|3\.3\s*V|V3P3/.test(qUp) ? 3.3 : (/1V8|1\.8\s*V/.test(qUp) ? 1.8 : (/1V2|1\.2\s*V/.test(qUp) ? 1.2 : null)))));
      if (vHint != null) {
        const byV = pt.powerRails.filter((r) => r.nominalV === vHint);
        if (byV.length) return byV;
      }
      return pt.powerRails;
    };

    const walkUpstream = (net) => {
      const chain = [], seen = new Set([net]), qn = [net];
      while (qn.length) {
        const cur = qn.shift();
        for (const lk of pt.powerLinks) {
          if (lk.toNet === cur && !seen.has(lk.fromNet)) {
            seen.add(lk.fromNet);
            chain.unshift(lk);
            qn.push(lk.fromNet);
          }
        }
      }
      return chain;
    };

    let targetNets = [];
    const chain = [];
    const steps = [];
    const modeLabels = {
      power_short: '电源对地短路排查',
      power_missing: '供电缺失 / 掉压排查',
      usb_fault: 'USB / Type-C 枚举供电排查',
      i2c_fault: 'I2C 总线无响应排查',
      can_rs485_fault: 'CAN / RS485 总线排查',
      uart_boot_fault: '串口 / 时钟 / 启动排查',
      component_lookup: '器件反查',
      net_lookup: '网络反查',
      fuzzy_lookup: '关键词检索',
    };

    if (mode === 'component_lookup' && exactComp) {
      targetNets = Array.from(compNets.get(exactComp.designator) || []).filter((n) => !isGndNet(n));
      steps.push(`先定位 ${exactComp.designator} @ (${round2(exactComp.x)}, ${round2(exactComp.y)}) mm，目检方向（1脚圆点/极性）与连锡。`);
      if (targetNets.length) steps.push(`关联非地网络：${targetNets.slice(0, 6).join('、')}。`);
    } else if (mode === 'power_short') {
      const rails = matchRails();
      targetNets = rails.map((r) => r.net);
      for (const r of rails) for (const lk of walkUpstream(r.net)) chain.push(lk);
      steps.push(`严禁大电流直插！断电蜂鸣档测 ${targetNets.join(' / ') || '电源轨'} 对 GND 阻值。`);
      steps.push('优先目检/拆测跨接电源与 GND 的 MLCC 电容、TVS 管，其次 LDO 与主控。');
      if (chain.length) steps.push(`二分隔离法：可断开主干器件（${chain.map((x) => x.designator).join('、')}）区分前级/后级短路。`);
    } else if (mode === 'power_missing') {
      const rails = matchRails();
      targetNets = rails.map((r) => r.net);
      for (const r of rails) for (const lk of walkUpstream(r.net)) chain.push(lk);
      steps.push('先确认断电无短路，再限流上电从上游到下游逐级测电压（如 VBUS → 保险丝 → 稳压器输入/输出）。');
      if (chain.length) steps.push(`供电主干：${chain.map((lk) => `${lk.fromNet}→${lk.designator}→${lk.toNet}`).join(' | ')}`);
    } else if (mode === 'usb_fault') {
      targetNets = netArr.filter((n) => RE_USB_CC.test(n) || /USB|D[_+-]|DP|DM|VBUS/i.test(n));
      steps.push('双头 C-to-C 线确认 CC1/CC2 各有独立 5.1kΩ 到 GND（误共用单颗会导致 0V）。');
      steps.push('核查 DP/DM 走线通断、ESD 管是否击穿及芯片供电/晶振。');
    } else if (mode === 'i2c_fault') {
      targetNets = netArr.filter((n) => RE_I2C.test(n));
      steps.push('空闲测 SDA/SCL 静态电平应接近上拉电源；若被拉死查从机/ESD/连锡。');
      steps.push('确认上拉电阻存在且未虚焊（常规 2.2k~10kΩ）。');
    } else if (mode === 'can_rs485_fault') {
      targetNets = netArr.filter((n) => /CAN|485/i.test(n));
      steps.push('断电测差分两线间端接电阻（单端 120Ω / 双端约 60Ω）；核对 A/B 或 H/L 未接反。');
    } else if (mode === 'uart_boot_fault') {
      targetNets = netArr.filter((n) => /(TX|RX|UART|USART|OSC|XTAL|CLK|BOOT|NRST|RESET|SWD)/i.test(n));
      steps.push('先查晶振起振（OSC_OUT）、NRST 复位电平与 BOOT0 启动脚状态，再查串口 TX↔RX 交叉。');
    } else if (exactNet) {
      targetNets = [exactNet];
      steps.push(`已精确命中网络 ${exactNet}，按下方关联器件逐一排查通断与虚焊。`);
    } else {
      targetNets = netArr.filter((n) => n.toUpperCase().includes(qUp)).slice(0, 6);
      const hitComps = comps.filter((c) => `${c.designator} ${c.name} ${c.mpn}`.toUpperCase().includes(qUp)).slice(0, 3);
      for (const hc of hitComps) for (const n of (compNets.get(hc.designator) || [])) if (!isGndNet(n) && !targetNets.includes(n)) targetNets.push(n);
      steps.push(targetNets.length ? `匹配到 ${targetNets.length} 条相关网络，点击下方器件可直接定位画布。` : `未在当前网表命中「${q}」，请试试 3V3 短路 / 5V 没电 / USB 不识别 / 网络名 / 位号。`);
    }

    const uniqNets = Array.from(new Set(targetNets));
    const probe = uniqNets.length ? bestProbePad(board, uniqNets[0]) : null;
    const suspects = exactComp && mode === 'component_lookup'
      ? [{ priority: 0, designator: exactComp.designator, compId: exactComp.id || '', label: `${exactComp.designator} ${exactComp.mpn || exactComp.name || ''}`.trim(), role: exactComp.role || inferRole(exactComp), bridgesGnd: false, matchedNets: uniqNets, x: round2(exactComp.x), y: round2(exactComp.y), probePadId: '', probePadNum: '', layer: exactComp.layer || 1, reason: '精确命中的目标器件' }]
      : rankSuspectsForNets(board, uniqNets, mode, 10);
    const tSet = new Set(uniqNets);
    const findings = ((auditResult && auditResult.findings) || []).filter((f) => (f.nets || []).some((n) => tSet.has(n))).slice(0, 4);

    return {
      query: q,
      mode,
      modeLabel: modeLabels[mode] || mode,
      targetNets: uniqNets.slice(0, 8),
      chain,
      probe,
      gndProbe: pt.gndProbe,
      suspects,
      steps,
      findings,
    };
  }

  function evaluateProbeReading(step, rawValue) {
    const raw = String(rawValue == null ? '' : rawValue).trim();
    if (!step || !raw) return null;
    const sid = String(step.stepId || '');
    const low = raw.toLowerCase();
    if (sid.startsWith('S0')) {
      if (/(不响|不长鸣|未短路|无短路|开路|无穷|\bol\b|\bopen\b|inf)/i.test(raw)) {
        return { status: 'PASS', note: '无短路' };
      }
      if (/(短路|长鸣|导通|蜂鸣|哔|\bshort\b|\bbeep\b)/i.test(raw)) {
        return { status: 'FAIL', note: '疑似对地短路' };
      }
      const m = raw.match(/^(\d+(?:\.\d+)?)\s*(mΩ|mohm|MΩ|Mohm|kΩ|kohm|KΩ|Kohm|k|K|m|M|Ω|ohm|OHM|R|r)?$/);
      if (!m) return null;
      let ohm = parseFloat(m[1]);
      const u = m[2] || '';
      if (u === 'mΩ' || u === 'mohm') ohm *= 1e-3;
      else if (u === 'M' || u === 'm' || u === 'MΩ' || u === 'Mohm') ohm *= 1e6;
      else if (u === 'k' || u === 'K' || u === 'kΩ' || u === 'KΩ' || u === 'kohm' || u === 'Kohm') ohm *= 1e3;
      if (!Number.isFinite(ohm)) return null;
      return ohm < 50
        ? { status: 'FAIL', note: `实测 ${ohm < 10 ? ohm.toFixed(1) : Math.round(ohm)}Ω < 50Ω（疑似短路）` }
        : { status: 'PASS', note: `实测 ≥ 50Ω（无明显短路）` };
    }
    if (sid.startsWith('S1') && step.nominalV) {
      const m = low.match(/^(-?\d+(?:\.\d+)?)\s*(mv|v)?$/);
      if (!m) return null;
      let v = parseFloat(m[1]);
      if (m[2] === 'mv') v /= 1000;
      if (!Number.isFinite(v)) return null;
      const lo = step.nominalV * 0.95;
      const hi = step.nominalV * 1.05;
      if (v >= lo && v <= hi) return { status: 'PASS', note: `${v.toFixed(2)}V 在 ±5% 内` };
      return { status: 'FAIL', note: `${v.toFixed(2)}V ${v < lo ? '偏低' : '偏高'}（期望 ${lo.toFixed(2)}~${hi.toFixed(2)}V）` };
    }
    return null;
  }

  function renderBringupMarkdown(plan, probeRecords) {
    const rec = (probeRecords && typeof probeRecords === 'object') ? probeRecords : {};
    const readEntry = (sid) => {
      const v = rec[sid];
      if (!v) return { st: '', val: '' };
      if (typeof v === 'string') return { st: v, val: '' };
      return { st: String(v.st || ''), val: String(v.val || '') };
    };
    const allIds = [...(plan.stage0 || []), ...(plan.stage1 || []), ...(plan.stage2 || [])].map((s) => s.stepId);
    let passCnt = 0, failCnt = 0;
    allIds.forEach((id) => {
      const e = readEntry(id);
      if (e.st === 'PASS') passCnt++;
      else if (e.st === 'FAIL') failCnt++;
    });
    const box = (sid) => {
      const e = readEntry(sid);
      const mark = e.st === 'PASS' ? '[x]' : (e.st === 'FAIL' ? '[!]' : '[ ]');
      const tail = (e.st || e.val) ? ` — **${e.st || '已录'}**${e.val ? `（实测: \`${e.val}\`）` : ''}` : '';
      return { mark, tail };
    };
    const lines = [
      `# 上电防冒烟点测单（${plan.boardName}）`,
      '',
      '> 焊接找位号勾选请搭配开源 iBOM（`eext-interactive-html-bom`）；本单专注 **防冒烟点测 + 故障定位**。',
      allIds.length ? `> 当前进度：已测 **${passCnt + failCnt}/${allIds.length}** · 通过 **${passCnt}** · 异常 **${failCnt}**` : '',
      '',
    ].filter((ln, i, arr) => !(ln === '' && i > 0 && arr[i - 1] === ''));
    if (plan.powerTree.powerLinks.length) {
      lines.push('## 电源树拓扑');
      plan.powerTree.powerLinks.forEach((lk) => lines.push(`- \`${lk.fromNet}\` → **${lk.component}** → \`${lk.toNet}\``));
      lines.push('');
    }
    lines.push('## Stage 0：断电防冒烟（蜂鸣档测对地短路）');
    if (!plan.stage0.length) lines.push('- 未识别到电源轨');
    plan.stage0.forEach((s) => {
      const b = box(s.stepId);
      lines.push(`- ${b.mark} **${s.stepId} \`${s.net}\`**：推荐红笔 \`${s.probe ? s.probe.label : '未找到'}\` / 黑笔 \`${s.gndRef}\`（${s.criteria}）${b.tail}`);
      if (s.suspects.length) lines.push(`  - 若短路优先查：${s.suspects.map((x) => `\`${x.label}\``).join(' → ')}`);
    });
    lines.push('', '## Stage 1：限流上电逐级测电压');
    plan.stage1.forEach((s) => {
      const b = box(s.stepId);
      lines.push(`- ${b.mark} **${s.stepId} \`${s.net}\`**：点 \`${s.probe ? s.probe.label : '未找到'}\` → 预期 **${s.expected}**${b.tail}`);
    });
    if (plan.stage2.length) {
      lines.push('', '## Stage 2：时钟与通信核验');
      plan.stage2.forEach((s) => {
        const b = box(s.stepId);
        lines.push(`- ${b.mark} **${s.stepId} ${s.topic}**（${s.targets.join(', ')}）：${s.action}${b.tail}`);
      });
    }
    return lines.join('\n');
  }

  function renderBringupHtml(board, plan, auditResult, probeRecords) {
    const safeJson = (obj) => JSON.stringify(obj).replace(/<\//g, '<\\/').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');
    const escH = (s) => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    const pads = (board && board.pads) || [];
    const comps = (board && board.components) || [];
    const traces = (board && board.traces) || [];
    const vias = (board && board.vias) || [];
    let bbox = board && board.outlineBbox ? board.outlineBbox.slice() : null;
    if (!bbox) {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const p of pads) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y); }
      for (const t of traces) { x0 = Math.min(x0, t.x1, t.x2); y0 = Math.min(y0, t.y1, t.y2); x1 = Math.max(x1, t.x1, t.x2); y1 = Math.max(y1, t.y1, t.y2); }
      bbox = Number.isFinite(x0) ? [round2(x0 - 2), round2(y0 - 2), round2(x1 + 2), round2(y1 + 2)] : [0, 0, 80, 50];
    }
    const payload = {
      version: VERSION,
      boardName: (plan && plan.boardName) || (board && board.name) || 'PCB',
      bbox,
      comps: comps.slice(0, 600).map((c) => ({ d: c.designator || '', n: c.mpn || c.name || '', r: c.role || inferRole(c), x: round2(c.x), y: round2(c.y), l: c.layer || 1 })),
      pads: pads.slice(0, 2500).map((p) => ({ d: p.designator || p.des || '', n: p.padNum || '', net: p.net || '', x: round2(p.x), y: round2(p.y), w: round2(p.w || 0.7), h: round2(p.h || 0.7), l: p.layer || 1, ho: round2(p.hole || 0) })),
      traces: traces.slice(0, 4000).map((t) => ({ net: t.net || '', l: t.layer || 1, x1: round2(t.x1), y1: round2(t.y1), x2: round2(t.x2), y2: round2(t.y2), w: round2(t.w || 0.2) })),
      vias: vias.slice(0, 1500).map((v) => ({ net: v.net || '', x: round2(v.x), y: round2(v.y), d: round2(v.d || 0.55), hd: round2(v.hd || 0.3) })),
      plan: plan || buildBringupPlan(board || {}, auditResult),
      score: auditResult ? auditResult.score : null,
      initialRecords: (probeRecords && typeof probeRecords === 'object') ? probeRecords : {},
    };
    const title = `${payload.boardName} · 离线 2D 上电点测与排障工作台`;
    return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>${escH(title)}</title>
<style>
  *{box-sizing:border-box}
  body{margin:0;font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif;background:#0B1120;color:#E2E8F0;height:100vh;display:flex;flex-direction:column;overflow:hidden}
  .bar{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 16px;background:#0F172A;border-bottom:1px solid #1E293B;flex-wrap:wrap}
  .bar h1{margin:0;font-size:15px;color:#F8FAFC;display:flex;align-items:center;gap:8px}
  .pill{font-size:11px;padding:3px 9px;border-radius:99px;border:1px solid #334155;background:#1E293B;color:#CBD5E1;cursor:pointer;font-weight:600}
  .pill.on{background:#2563EB;border-color:#2563EB;color:#fff}
  .main{flex:1;display:grid;grid-template-columns:1.35fr 1fr;min-height:0}
  @media(max-width:900px){body{height:auto;overflow:auto}.main{grid-template-columns:1fr}.canvas-wrap{height:52vh}}
  .canvas-wrap{position:relative;background:#070B14;overflow:hidden;border-right:1px solid #1E293B;user-select:none}
  svg{width:100%;height:100%;cursor:grab;display:block}
  svg:active{cursor:grabbing}
  .hud{position:absolute;left:12px;bottom:12px;background:rgba(15,23,42,.92);border:1px solid #334155;border-radius:10px;padding:6px 10px;font-size:11px;color:#CBD5E1;pointer-events:none}
  .side{display:flex;flex-direction:column;min-height:0;background:#F8FAFC;color:#0F172A}
  .side-top{padding:10px 12px;background:#fff;border-bottom:1px solid #E2E8F0}
  .side-scroll{flex:1;overflow:auto;padding:10px 12px 24px}
  .card{background:#fff;border:1px solid #E2E8F0;border-left:4px solid #2563EB;border-radius:10px;padding:9px 11px;margin-bottom:8px;font-size:12px}
  .card.PASS{border-left-color:#059669;background:#F0FDF4}
  .card.FAIL{border-left-color:#DC2626;background:#FEF2F2}
  .row{margin-top:4px;color:#334155}
  .btn{border:1px solid #CBD5E1;background:#fff;color:#0F172A;border-radius:7px;padding:4px 9px;font-size:11px;font-weight:700;cursor:pointer}
  .btn.pri{background:#2563EB;border-color:#2563EB;color:#fff}
  .btn.ok{background:#059669;border-color:#059669;color:#fff}
  .btn.bad{background:#DC2626;border-color:#DC2626;color:#fff}
  input[type=text]{border:1px solid #CBD5E1;border-radius:7px;padding:5px 8px;font-size:12px}
  .sec-hd{font-size:12px;font-weight:800;color:#0F172A;margin:10px 0 6px}
  .chip{display:inline-block;padding:3px 9px;border-radius:99px;font-size:11px;border:1px solid #CBD5E1;background:#F8FAFC;cursor:pointer;margin:0 4px 4px 0;font-weight:600}
  .chip:hover{background:#EFF6FF;border-color:#2563EB;color:#2563EB}
  .trace-box{background:#EFF6FF;border:1px solid #93C5FD;border-radius:10px;padding:9px 11px;margin-bottom:10px;font-size:12px}
  .susp{background:#fff;border:1px solid #BFDBFE;border-radius:8px;padding:6px 9px;margin-top:6px;cursor:pointer}
  .susp:hover{border-color:#2563EB;background:#F8FAFC}
</style>
</head>
<body>
<div class="bar">
  <h1>⚡ ${escH(payload.boardName)} · 离线点测与排障工作台 <span style="font-size:11px;font-weight:500;color:#94A3B8">LCEDA-Bringup v${escH(VERSION)}（零网络 · 焊台直接用）</span></h1>
  <div style="display:flex;gap:6px;flex-wrap:wrap">
    <button class="pill on" id="tTop">顶层 L1</button>
    <button class="pill on" id="tBot">底层 L2</button>
    <button class="pill on" id="tSilk">丝印</button>
    <button class="pill" id="bFit">适应全板</button>
    <button class="pill" id="bClear">清高亮</button>
    <button class="pill on" id="bExpMd" style="background:#059669;border-color:#059669">导出实测单 .md</button>
  </div>
</div>
<div class="main">
  <div class="canvas-wrap">
    <svg id="svg" xmlns="http://www.w3.org/2000/svg"></svg>
    <div class="hud" id="hud">滚轮缩放 · 拖动平移 · 点击右侧测点或嫌疑器件即刻高亮红/黑表笔落点</div>
  </div>
  <div class="side">
    <div class="side-top">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;font-weight:700;margin-bottom:6px">
        <span id="progTxt">进度计算中…</span>
        <button class="btn" id="bReset">清空记录</button>
      </div>
      <div style="height:6px;background:#E2E8F0;border-radius:99px;overflow:hidden;margin-bottom:8px"><div id="progBar" style="height:100%;width:0%;background:#059669;transition:.2s"></div></div>
      <div style="display:flex;gap:6px;margin-bottom:6px">
        <input id="qIn" type="text" placeholder="故障反查：3V3 短路 / 5V 没电 / USB 不识别 / 位号" style="flex:1" />
        <button class="btn pri" id="bTrace">反查</button>
      </div>
      <div id="chips"></div>
    </div>
    <div class="side-scroll" id="sideBody"></div>
  </div>
</div>
<script>
(function(){
  const DATA = ${safeJson(payload)};
  const STORE_KEY = 'lceda_bringup_offline_' + (DATA.boardName || 'pcb');
  const RE_GND = /(^|[_+\\-])(GND|PGND|AGND|DGND|VSS|GNDA|GNDD|COM)\\d*($|[_+\\-])/i;
  let recs = Object.assign({}, DATA.initialRecords || {});
  try { const sv = localStorage.getItem(STORE_KEY); if (sv) recs = Object.assign(recs, JSON.parse(sv)); } catch(_) {}
  function saveRecs(){ try { localStorage.setItem(STORE_KEY, JSON.stringify(recs)); } catch(_) {} }
  function getRec(id){ const v = recs[id]; if (!v) return {st:'',val:'',note:''}; return typeof v==='string'?{st:v,val:'',note:''}:{st:v.st||'',val:v.val||'',note:v.note||''}; }
  function esc(s){ return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }

  const [bx0, by0, bx1, by1] = DATA.bbox;
  const bw = Math.max(10, bx1 - bx0), bh = Math.max(10, by1 - by0);
  const padM = Math.max(bw, bh) * 0.08;
  let vb = { x: bx0 - padM, y: -by1 - padM, w: bw + padM * 2, h: bh + padM * 2 };
  const initVb = Object.assign({}, vb);
  let showTop = true, showBot = true, showSilk = true;
  let hlNet = '', redPin = null, blkPin = null, suspPins = [];

  const svg = document.getElementById('svg');
  const hud = document.getElementById('hud');
  function applyVb(){ svg.setAttribute('viewBox', vb.x.toFixed(2)+' '+vb.y.toFixed(2)+' '+vb.w.toFixed(2)+' '+vb.h.toFixed(2)); }
  function focusPoint(x, y, span){
    const s = span || Math.max(14, Math.min(bw, bh) * 0.35);
    vb = { x: x - s * 0.65, y: -y - s * 0.5, w: s * 1.3, h: s };
    applyVb();
  }
  function drawBoard(){
    const parts = [];
    parts.push('<rect x="'+bx0+'" y="'+(-by1)+'" width="'+bw+'" height="'+bh+'" fill="#0F1A2E" stroke="#F59E0B" stroke-width="'+(Math.max(bw,bh)*0.004).toFixed(3)+'" rx="0.6"/>');
    for (const t of DATA.traces) {
      if (t.l === 1 && !showTop) continue;
      if (t.l === 2 && !showBot) continue;
      const isHl = hlNet && t.net === hlNet;
      const col = isHl ? '#FACC15' : (t.l === 1 ? '#E11D48' : (t.l === 2 ? '#2563EB' : '#059669'));
      const op = hlNet ? (isHl ? '1' : '0.2') : '0.82';
      parts.push('<line x1="'+t.x1+'" y1="'+(-t.y1)+'" x2="'+t.x2+'" y2="'+(-t.y2)+'" stroke="'+col+'" stroke-width="'+(isHl ? Math.max(t.w*1.6, 0.35) : Math.max(t.w, 0.14))+'" stroke-linecap="round" opacity="'+op+'"/>');
    }
    for (const v of DATA.vias) {
      const isHl = hlNet && v.net === hlNet;
      parts.push('<circle cx="'+v.x+'" cy="'+(-v.y)+'" r="'+(v.d/2)+'" fill="'+(isHl?'#FACC15':'#94A3B8')+'" opacity="'+(hlNet&&!isHl?'0.25':'0.9')+'"/>');
      parts.push('<circle cx="'+v.x+'" cy="'+(-v.y)+'" r="'+(v.hd/2)+'" fill="#070B14"/>');
    }
    for (const p of DATA.pads) {
      if (p.l === 1 && !showTop) continue;
      if (p.l === 2 && !showBot) continue;
      const isHl = hlNet && p.net === hlNet;
      const col = isHl ? '#FACC15' : (p.l === 12 ? '#F59E0B' : (p.l === 1 ? '#FB7185' : '#60A5FA'));
      const op = hlNet ? (isHl ? '1' : '0.22') : '0.92';
      parts.push('<rect x="'+(p.x-p.w/2).toFixed(2)+'" y="'+(-p.y-p.h/2).toFixed(2)+'" width="'+p.w+'" height="'+p.h+'" rx="0.12" fill="'+col+'" opacity="'+op+'"/>');
      if (p.ho > 0) parts.push('<circle cx="'+p.x+'" cy="'+(-p.y)+'" r="'+(p.ho/2)+'" fill="#070B14"/>');
    }
    if (showSilk) {
      const fs = Math.max(0.7, Math.min(1.8, Math.max(bw, bh) * 0.017));
      for (const c of DATA.comps) {
        if (!c.d) continue;
        parts.push('<text x="'+c.x+'" y="'+(-c.y)+'" fill="#E2E8F0" font-size="'+fs.toFixed(2)+'" text-anchor="middle" dominant-baseline="central" opacity="'+(hlNet?'0.55':'0.88')+'" font-family="Consolas,monospace">'+esc(c.d)+'</text>');
      }
    }
    const rPin = Math.max(0.9, Math.max(bw, bh) * 0.018);
    if (blkPin) {
      parts.push('<circle cx="'+blkPin.x+'" cy="'+(-blkPin.y)+'" r="'+(rPin*1.2)+'" fill="none" stroke="#94A3B8" stroke-width="'+(rPin*0.32)+'"/>');
      parts.push('<text x="'+blkPin.x+'" y="'+(-blkPin.y-rPin*1.5)+'" fill="#E2E8F0" font-size="'+(rPin*1.25)+'" font-weight="700" text-anchor="middle">⚫黑笔 '+esc(blkPin.designator||'')+'</text>');
    }
    if (redPin) {
      parts.push('<circle cx="'+redPin.x+'" cy="'+(-redPin.y)+'" r="'+(rPin*1.45)+'" fill="none" stroke="#EF4444" stroke-width="'+(rPin*0.38)+'"/>');
      parts.push('<circle cx="'+redPin.x+'" cy="'+(-redPin.y)+'" r="'+(rPin*0.42)+'" fill="#EF4444"/>');
      parts.push('<text x="'+redPin.x+'" y="'+(-redPin.y-rPin*1.8)+'" fill="#FCA5A5" font-size="'+(rPin*1.35)+'" font-weight="800" text-anchor="middle">🔴红笔 '+esc(redPin.designator||'')+'.'+esc(redPin.padNum||'')+'</text>');
    }
    suspPins.forEach((s, i) => {
      parts.push('<circle cx="'+s.x+'" cy="'+(-s.y)+'" r="'+(rPin*1.15)+'" fill="#EF4444" stroke="#fff" stroke-width="'+(rPin*0.2)+'"/>');
      parts.push('<text x="'+s.x+'" y="'+(-s.y)+'" fill="#fff" font-size="'+(rPin*1.05)+'" font-weight="800" text-anchor="middle" dominant-baseline="central">'+(i+1)+'</text>');
    });
    svg.innerHTML = parts.join('');
    applyVb();
  }

  let drag = null;
  svg.addEventListener('mousedown', (e) => { drag = { x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }; });
  window.addEventListener('mousemove', (e) => {
    if (!drag) return;
    const rect = svg.getBoundingClientRect();
    vb.x = drag.vx - (e.clientX - drag.x) * (vb.w / rect.width);
    vb.y = drag.vy - (e.clientY - drag.y) * (vb.h / rect.height);
    applyVb();
  });
  window.addEventListener('mouseup', () => { drag = null; });
  svg.addEventListener('wheel', (e) => {
    e.preventDefault();
    const f = e.deltaY > 0 ? 1.18 : 0.85;
    const rect = svg.getBoundingClientRect();
    const mx = vb.x + ((e.clientX - rect.left) / rect.width) * vb.w;
    const my = vb.y + ((e.clientY - rect.top) / rect.height) * vb.h;
    vb.w *= f; vb.h *= f; vb.x = mx - ((e.clientX - rect.left) / rect.width) * vb.w; vb.y = my - ((e.clientY - rect.top) / rect.height) * vb.h;
    applyVb();
  }, { passive: false });

  function evalVal(step, raw){
    const s = String(raw||'').trim(); if (!s) return null;
    if (step.stepId.startsWith('S0')) {
      if (/(不响|无短路|开路|ol|open|inf)/i.test(s)) return { st:'PASS', note:'无短路' };
      if (/(短路|长鸣|蜂鸣|short|beep)/i.test(s)) return { st:'FAIL', note:'疑似短路' };
      const m = s.match(/^(\\d+(?:\\.\\d+)?)\\s*(k|K|m|M|Ω|ohm|R)?$/);
      if (!m) return null;
      let v = parseFloat(m[1]); if (m[2]==='k'||m[2]==='K') v*=1e3; else if (m[2]==='M'||m[2]==='m') v*=1e6;
      return v < 50 ? { st:'FAIL', note:v+'Ω < 50Ω 短路' } : { st:'PASS', note:'≥50Ω 正常' };
    }
    if (step.stepId.startsWith('S1') && step.nominalV) {
      const m = s.toLowerCase().match(/^(-?\\d+(?:\\.\\d+)?)\\s*(mv|v)?$/); if (!m) return null;
      let v = parseFloat(m[1]); if (m[2]==='mv') v/=1000;
      const ok = v >= step.nominalV*0.95 && v <= step.nominalV*1.05;
      return { st: ok?'PASS':'FAIL', note: ok ? v.toFixed(2)+'V 正常' : v.toFixed(2)+'V 偏离 '+step.nominalV+'V' };
    }
    return null;
  }

  let curTrace = null;
  function runOfflineTrace(q){
    q = String(q||'').trim();
    if (!q) { curTrace = null; suspPins = []; renderSide(); drawBoard(); return; }
    const up = q.toUpperCase();
    const cNets = new Map();
    for (const p of DATA.pads) { if (!p.d || !p.net) continue; if (!cNets.has(p.d)) cNets.set(p.d, new Set()); cNets.get(p.d).add(p.net); }
    const allNets = Array.from(new Set(DATA.pads.map((p) => p.net).filter(Boolean)));
    let hits = [];
    if (/3V3|3\\.3/.test(up)) hits = allNets.filter((n) => /3V3|3\\.3|V3P3/i.test(n));
    else if (/5V|VBUS/.test(up)) hits = allNets.filter((n) => /5V|VBUS|V5/i.test(n));
    else if (/USB/.test(up)) hits = allNets.filter((n) => /USB|CC[12]|D[+-]|DP|DM|VBUS/i.test(n));
    else if (/I2C|IIC/.test(up)) hits = allNets.filter((n) => /I2C|IIC|SDA|SCL/i.test(n));
    else if (/晶振|XTAL|OSC/.test(up)) hits = allNets.filter((n) => /XTAL|OSC|HSE|LSE/i.test(n));
    else hits = allNets.filter((n) => n.toUpperCase().includes(up));
    const exactComp = DATA.comps.find((c) => c.d.toUpperCase() === up);
    if (!hits.length && exactComp) hits = Array.from(cNets.get(exactComp.d) || []).filter((n) => !RE_GND.test(n));
    const hSet = new Set(hits);
    const rankW = { capacitor: 100, protection: 95, regulator: 85, ic: 70, resistor: 55, connector: 45 };
    const susps = DATA.comps.filter((c) => {
      const ns = cNets.get(c.d); return ns && Array.from(ns).some((n) => hSet.has(n));
    }).map((c) => {
      const ns = Array.from(cNets.get(c.d) || []);
      const bridgesGnd = ns.some((n) => RE_GND.test(n));
      return Object.assign({}, c, { score: (rankW[c.r] || 30) + (bridgesGnd ? 35 : 0), bridgesGnd });
    }).sort((a, b) => b.score - a.score).slice(0, 8);
    curTrace = { q, nets: hits.slice(0, 6), susps };
    hlNet = hits[0] || '';
    suspPins = susps.slice(0, 5);
    redPin = null; blkPin = DATA.plan.powerTree.gndProbe || null;
    if (susps[0]) focusPoint(susps[0].x, susps[0].y);
    hud.textContent = '反查「'+q+'」· 命中网络：'+(hits.slice(0,4).join(' / ') || '无')+' · 红标 #1..#'+suspPins.length;
    drawBoard(); renderSide();
  }

  function renderSide(){
    const p = DATA.plan;
    const all = [...(p.stage0||[]), ...(p.stage1||[]), ...(p.stage2||[])];
    const pass = all.filter((s) => getRec(s.stepId).st === 'PASS').length;
    const fail = all.filter((s) => getRec(s.stepId).st === 'FAIL').length;
    document.getElementById('progTxt').textContent = '已测 '+(pass+fail)+'/'+all.length+'（过 '+pass+' · 挂 '+fail+'）';
    const bar = document.getElementById('progBar');
    bar.style.width = (all.length ? Math.round((pass+fail)/all.length*100) : 0) + '%';
    bar.style.background = fail ? '#DC2626' : '#059669';

    let html = '';
    if (curTrace) {
      html += '<div class="trace-box"><div style="font-weight:800;color:#1E3A8A">🧭 故障反查：'+esc(curTrace.q)+'</div><div class="row">涉及网络：<b>'+esc(curTrace.nets.join('、')||'未命中')+'</b></div>' +
        curTrace.susps.map((s, i) => '<div class="susp" data-si="'+i+'"><b>#'+(i+1)+' '+esc(s.d)+'</b> '+esc(s.n)+' ('+s.x+', '+s.y+' mm)'+(s.bridgesGnd?' · 跨接电源与地':'')+'</div>').join('') +
        '</div>';
    }
    if (p.powerTree && p.powerTree.powerLinks && p.powerTree.powerLinks.length) {
      html += '<div class="card" style="border-left-color:#0F172A"><b>🔌 电源树</b><div class="row">'+p.powerTree.powerLinks.map((lk) => '<code>'+esc(lk.fromNet)+'</code> → <b>'+esc(lk.designator)+'</b> → <code>'+esc(lk.toNet)+'</code>').join(' · ')+'</div></div>';
    }
    const renderStage = (title, list, phFn) => {
      if (!list || !list.length) return '';
      return '<div class="sec-hd">'+title+'</div>' + list.map((s) => {
        const r = getRec(s.stepId);
        return '<div class="card '+r.st+'">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px"><b>'+esc(s.stepId)+' · '+esc(s.net || s.topic)+'</b>' +
          '<span style="display:flex;gap:4px"><button class="btn mk '+(r.st==='PASS'?'ok':'')+'" data-id="'+esc(s.stepId)+'" data-st="PASS">过</button><button class="btn mk '+(r.st==='FAIL'?'bad':'')+'" data-id="'+esc(s.stepId)+'" data-st="FAIL">挂</button></span></div>' +
          '<div class="row">'+esc(s.action)+(s.expected?'（预期 '+esc(s.expected)+'）':'')+'</div>' +
          '<div style="display:flex;gap:6px;align-items:center;margin-top:6px;flex-wrap:wrap">' +
          '<input class="valIn" data-id="'+esc(s.stepId)+'" type="text" value="'+esc(r.val)+'" placeholder="'+esc(phFn(s))+'" style="width:120px" />' +
          (r.note?'<span style="font-size:11px;font-weight:700;color:'+(r.st==='FAIL'?'#DC2626':'#059669')+'">'+esc(r.note)+'</span>':'') +
          (s.probe?'<button class="btn locB" data-id="'+esc(s.stepId)+'">📍定位红黑表笔</button>':'') +
          '</div></div>';
      }).join('');
    };
    html += renderStage('Stage 0 · 断电测对地短路', p.stage0, () => '实测如 450Ω / OL');
    html += renderStage('Stage 1 · 限流上电测电压', p.stage1, (s) => s.nominalV ? '如 '+s.nominalV.toFixed(2)+'V' : '实测电压');
    html += renderStage('Stage 2 · 时钟与通信核验', p.stage2, () => '实测备注');
    document.getElementById('sideBody').innerHTML = html;

    document.querySelectorAll('.mk').forEach((b) => b.onclick = () => {
      const id = b.dataset.id, st = b.dataset.st, prev = getRec(id);
      recs[id] = { st: prev.st === st ? '' : st, val: prev.val, note: '' };
      saveRecs(); renderSide();
      if (recs[id].st === 'FAIL') { const sObj = all.find((x) => x.stepId === id); if (sObj && sObj.net) runOfflineTrace(sObj.net + (id.startsWith('S0')?' 短路':' 没电')); }
    });
    document.querySelectorAll('.valIn').forEach((inp) => {
      const commit = () => {
        const id = inp.dataset.id, sObj = all.find((x) => x.stepId === id), prev = getRec(id), j = evalVal(sObj, inp.value);
        recs[id] = j ? { st: j.st, val: inp.value.trim(), note: j.note } : { st: prev.st, val: inp.value.trim(), note: '' };
        saveRecs(); renderSide();
      };
      inp.onkeydown = (e) => { if (e.key === 'Enter') commit(); };
      inp.onblur = commit;
    });
    document.querySelectorAll('.locB').forEach((b) => b.onclick = () => {
      const s = all.find((x) => x.stepId === b.dataset.id); if (!s || !s.probe) return;
      hlNet = s.net || ''; redPin = s.probe; blkPin = s.gndProbe || p.powerTree.gndProbe || null; suspPins = [];
      focusPoint(s.probe.x, s.probe.y);
      hud.textContent = s.stepId + ' · 🔴红笔 ' + s.probe.label + (blkPin ? ' ｜ ⚫黑笔 ' + blkPin.label : '');
      drawBoard();
    });
    document.querySelectorAll('.susp').forEach((el) => el.onclick = () => {
      const s = curTrace && curTrace.susps[Number(el.dataset.si)]; if (!s) return;
      focusPoint(s.x, s.y, Math.max(10, Math.min(bw, bh) * 0.25));
      drawBoard();
    });
  }

  document.getElementById('chips').innerHTML = ['3V3 短路','5V 没电','USB 不识别','I2C 无响应','晶振不起振'].map((c) => '<span class="chip" data-q="'+c+'">'+c+'</span>').join('');
  document.querySelectorAll('.chip').forEach((c) => c.onclick = () => { document.getElementById('qIn').value = c.dataset.q; runOfflineTrace(c.dataset.q); });
  document.getElementById('bTrace').onclick = () => runOfflineTrace(document.getElementById('qIn').value);
  document.getElementById('qIn').onkeydown = (e) => { if (e.key === 'Enter') runOfflineTrace(e.target.value); };
  document.getElementById('tTop').onclick = (e) => { showTop = !showTop; e.target.classList.toggle('on', showTop); drawBoard(); };
  document.getElementById('tBot').onclick = (e) => { showBot = !showBot; e.target.classList.toggle('on', showBot); drawBoard(); };
  document.getElementById('tSilk').onclick = (e) => { showSilk = !showSilk; e.target.classList.toggle('on', showSilk); drawBoard(); };
  document.getElementById('bFit').onclick = () => { vb = Object.assign({}, initVb); applyVb(); };
  document.getElementById('bClear').onclick = () => { hlNet=''; redPin=null; blkPin=null; suspPins=[]; curTrace=null; hud.textContent='已清除高亮'; drawBoard(); renderSide(); };
  document.getElementById('bReset').onclick = () => { recs={}; saveRecs(); renderSide(); };
  document.getElementById('bExpMd').onclick = () => {
    const p = DATA.plan, lines = ['# 上电点测实测单（'+DATA.boardName+'）', ''];
    [...p.stage0, ...p.stage1, ...p.stage2].forEach((s) => {
      const r = getRec(s.stepId);
      lines.push('- ['+(r.st==='PASS'?'x':(r.st==='FAIL'?'!':' '))+'] **'+s.stepId+' '+(s.net||s.topic)+'**：'+(s.probe?s.probe.label:'')+(r.val?' — 实测 \`'+r.val+'\`':'')+(r.st?' ('+r.st+')':''));
    });
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([lines.join('\\n')], {type:'text/markdown;charset=utf-8'}));
    a.download = DATA.boardName + '_焊台实测单.md'; a.click();
  };

  drawBoard(); renderSide();
})();
</script>
</body>
</html>`;
  }

  async function focusProbeOnCanvas(target, edaRef) {
    const api = edaRef || ((typeof eda !== 'undefined') ? eda : ((typeof globalThis !== 'undefined') ? globalThis.eda : null));
    if (!api || !target) return false;
    try {
      if (api.pcb_Net && api.pcb_Net.unhighlightAllNets) await api.pcb_Net.unhighlightAllNets();
      if (api.pcb_SelectControl && api.pcb_SelectControl.clearSelected) await api.pcb_SelectControl.clearSelected();
    } catch (_) {}
    if (target.layer && (target.layer === 1 || target.layer === 2) && api.pcb_Layer && api.pcb_Layer.selectLayer) {
      try { await api.pcb_Layer.selectLayer(target.layer); } catch (_) {}
    }
    // 跳过整板 GND 地网络高亮，避免整张铺铜泛白遮挡焊盘视线
    if (target.net && !isGndNet(target.net) && api.pcb_Net && api.pcb_Net.highlightNet) {
      try { await api.pcb_Net.highlightNet(target.net); } catch (_) {}
    }
    const pid = target.id || target.probePadId || target.compId;
    if (pid && api.pcb_SelectControl && api.pcb_SelectControl.doSelectPrimitives) {
      try {
        await api.pcb_SelectControl.doSelectPrimitives([pid]);
        if (api.dmt_EditorControl && api.dmt_EditorControl.zoomToSelectedPrimitives) {
          await api.dmt_EditorControl.zoomToSelectedPrimitives();
        }
        return true;
      } catch (_) {}
    }
    if (target.x != null && target.y != null && api.dmt_EditorControl && api.dmt_EditorControl.zoomToRegion) {
      const pad = 4 / MIL_TO_MM;
      try {
        await api.dmt_EditorControl.zoomToRegion(target.x / MIL_TO_MM - pad, target.y / MIL_TO_MM + pad, target.x / MIL_TO_MM + pad, target.y / MIL_TO_MM - pad);
        return true;
      } catch (_) {}
    }
    return false;
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  const api = {
    VERSION,
    MIL_TO_MM,
    isGndNet,
    isPowerNet,
    decodeOhm,
    inferRole,
    parsePolygonToRing,
    supplementFromDocumentSource,
    buildAuditResult,
    findingKey,
    applyWaivers,
    extractBoardFromEda,
    focusFindingOnCanvas,
    focusBomItemOnCanvas,
    focusProbeOnCanvas,
    clearCanvasFocus,
    discoverPowerTree,
    bestProbePad,
    buildBringupPlan,
    traceFaultInBoard,
    evaluateProbeReading,
    renderBringupMarkdown,
    renderBringupHtml,
    renderMarkdownReport,
    renderAiFixPrompt,
    renderShareCardCanvas,
    formatDrcExplanation,
    parsePadHoleMm,
    parsePadSizeMm,
    buildCapRouteOptions,
    buildSerpentineBump,
    findSafeSpotsNear,
    findSafeSpotNear,
    buildThermalViaSpots,
    isViaSpotDfmClean,
    findNearbyBlockers,
    applyPreviewFixes,
    rollbackPreviewFixes,
    commitPreviewFixes,
    normalizePkg,
    normalizePassiveVal,
    parseVoltageV,
    extractKeySpecs,
    buildSpecDiff,
    ringAreaMm2,
    regionAreaMm2,
    isGndElementConnectedToRegion,
    isRealLcscId,
    extractPassiveValFromDesc,
    renderBomCsv,
    renderLcscOrderCsv,
    scanBomCostDown,
    applyBomSwapPreview,
    applyBomBatchSwapPreview,
    rollbackBomSwap,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  } else {
    root.BringupMirror = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
