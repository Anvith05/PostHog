/* =====================================================================
   chart.js — the trading terminal chart (TradingView Lightweight Charts,
   vendored in /vendor) + overlay for OR shading & risk-reward zones +
   small line/histogram factories used by Overview & Analytics.
   The chart consumes REAL engine candles only (/api/candles).
   ===================================================================== */
/* global LightweightCharts */
import { NY, nyToFakeSec, hhmm, istFromNyMinute, nyParts } from "./lib.js";

const GOLD = "#f0b34e", UP = "#00d18f", DOWN = "#ff4d5e", BLUE = "#6aa6ff";
const GRID = "#161c2c", TEXT = "#9aa5bd", BORDER = "#2c3654";

function baseOptions(h = 460) {
  return {
    layout: { background: { type: "solid", color: "transparent" }, textColor: TEXT, fontSize: 11,
              fontFamily: "'Segoe UI', system-ui, sans-serif" },
    grid: { vertLines: { color: GRID }, horzLines: { color: GRID } },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: { color: "#3b4a66", width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: "#1f2a40" },
      horzLine: { color: "#3b4a66", width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: "#1f2a40" } },
    rightPriceScale: { borderColor: BORDER, scaleMargins: { top: 0.1, bottom: 0.22 } },
    timeScale: { borderColor: BORDER, timeVisible: true, secondsVisible: false, rightOffset: 4 },
    handleScale: { axisPressedMouseMove: { time: true, price: false } },
    autoSize: false, height: h,
  };
}

/* ------------------------- main terminal chart ------------------------- */
export class TerminalChart {
  constructor(wrap, legendEl) {
    this.wrap = wrap;
    this.legend = legendEl;
    this.canvas = document.createElement("canvas");
    this.canvas.className = "chart-overlay";
    wrap.appendChild(this.canvas);
    this.chart = LightweightCharts.createChart(wrap, baseOptions());
    this.series = this.chart.addCandlestickSeries({
      upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN,
      wickUpColor: UP, wickDownColor: DOWN,
      priceLineColor: GOLD, priceLineStyle: LightweightCharts.LineStyle.Dotted,
      lastValueVisible: true, priceFormat: { type: "price", precision: 2, minMove: 0.01 },
    });
    this.priceLines = [];
    this.tf = 1;
    this.st = null;
    if (this.legend) this.legend.innerHTML = TerminalChart.legendDefault();
    this.chart.subscribeCrosshairMove((p) => this.onCross(p));
    this.chart.timeScale().subscribeVisibleLogicalRangeChange(() => this.drawOverlay());
    this._ro = new ResizeObserver(() => this.resize());
    this._ro.observe(wrap);
    this._onShown = () => setTimeout(() => this.resize(), 30);
    document.addEventListener("page:shown", this._onShown);
  }
  destroy() {
    try { this._ro.disconnect(); } catch {}
    try { document.removeEventListener("page:shown", this._onShown); } catch {}
    try { this.chart.remove(); } catch {}
    if (this.canvas && this.canvas.parentNode) this.canvas.parentNode.removeChild(this.canvas);
    this._dead = true;
  }
  resize() {
    const w = this.wrap.clientWidth, h = this.wrap.clientHeight || 460;
    if (w > 0 && h > 0) this.chart.applyOptions({ width: w, height: h });
    this.drawOverlay();
  }
  static legendDefault() { return `<b>XAU/USD</b><span class="dim">· hover for OHLC</span>`; }
  fit() { this.chart.timeScale().fitContent(); }

  setTf(tf, candles) {
    this.tf = tf;
    this.setData(candles);
  }
  setData(candles, bars = null) {
    const data = bars || aggregate(candles, this.tf);
    if (!data.length) { this.series.setData([]); return; }
    const prevLast = this._lastTime;
    this.series.setData(data);
    this._lastTime = data[data.length - 1].time;
    if (prevLast !== this._lastTime) this.chart.timeScale().scrollToRealTime();
    this._bars = data;
    requestAnimationFrame(() => this.drawOverlay());
  }
  updateState(st, candles, events) {
    this.st = st;
    if (candles) this.setData(candles);
    this.applyLevels();
    this.applyMarkers(events);
    requestAnimationFrame(() => this.drawOverlay());
  }

  clearLines() {
    for (const l of this.priceLines) { try { this.series.removePriceLine(l); } catch {} }
    this.priceLines = [];
  }
  line(price, color, title, dashed = false) {
    if (price == null || !Number.isFinite(+price)) return;
    this.priceLines.push(this.series.createPriceLine({
      price: +price, color, lineWidth: 1,
      lineStyle: dashed ? LightweightCharts.LineStyle.Dashed : LightweightCharts.LineStyle.Solid,
      axisLabelVisible: true, title,
    }));
  }
  applyLevels() {
    this.clearLines();
    const st = this.st;
    if (!st) return;
    if (st.range_high != null) {
      this.line(st.range_high, GOLD, "OR HIGH", true);
      this.line(st.range_low, GOLD, "OR LOW", true);
    }
    // Active order/position first; for a completed session fall back to the
    // levels the engine published in its SIGNAL_ORDER_PLACED event (real log).
    const o = st.position
      ? { order: st.position.entry, stop: st.position.stop, target: st.position.target }
      : st.order || this._loggedLevels();
    if (o) {
      this.line(o.order, BLUE, "ENTRY", false);
      this.line(o.stop, DOWN, "STOP", true);
      this.line(o.target, UP, "TARGET", true);
    }
  }
  _loggedLevels() {
    const sig = (this.st && this.st.events || []).filter((e) => e.type === "SIGNAL_ORDER_PLACED").slice(-1)[0];
    const p = sig && sig.payload;
    return p && p.order != null ? { order: p.order, stop: p.stop, target: p.target } : null;
  }
  applyMarkers(events) {
    const day = (this.st && this.st.virtual_day) || this._day || null;
    if (!events || !events.length || !day) { this.series.setMarkers([]); return; }
    const mk = [];
    for (const e of events) {
      if (!["SIGNAL_ORDER_PLACED", "ENTRY_FILLED", "EXIT"].includes(e.type)) continue;
      const t = nyToFakeSec(day, e.minute);
      if (e.type === "SIGNAL_ORDER_PLACED") mk.push({ time: t, position: e.payload.side === "BUY" ? "belowBar" : "aboveBar",
        color: GOLD, shape: e.payload.side === "BUY" ? "arrowUp" : "arrowDown", text: `SIGNAL ${e.payload.side}` });
      if (e.type === "ENTRY_FILLED") mk.push({ time: t, position: e.payload.side === "BUY" ? "belowBar" : "aboveBar",
        color: BLUE, shape: "circle", text: "FILL" });
      if (e.type === "EXIT") mk.push({ time: t, position: (e.payload.pnl_usd || 0) > 0 ? "aboveBar" : "belowBar",
        color: (e.payload.pnl_usd || 0) > 0 ? UP : DOWN, shape: "square", text: `EXIT ${e.payload.reason}` });
    }
    mk.sort((a, b) => a.time - b.time);
    this.series.setMarkers(mk);
  }

  /* overlay: OR shaded band + risk-reward zones (pure presentation) */
  drawOverlay() {
    const cv = this.canvas, wrap = this.wrap;
    const w = wrap.clientWidth, h = wrap.clientHeight;
    if (!w || !h) return;
    if (cv.width !== w * devicePixelRatio || cv.height !== h * devicePixelRatio) {
      cv.width = w * devicePixelRatio; cv.height = h * devicePixelRatio;
    }
    const ctx = cv.getContext("2d");
    ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const st = this.st;
    if (!st || !this._bars || !this._bars.length) return;
    const day = (st && st.virtual_day) || this._barsDay() || "";
    if (!day) return;
    const ts = this.chart.timeScale();
    const X = (minute) => ts.timeToCoordinate(nyToFakeSec(day, minute - (minute % (this.tf || 1))));
    const Y = (p) => this.series.priceToCoordinate(+p);
    const rect = (x1, x2, y1, y2, fill, stroke) => {
      if (x1 == null || x2 == null || y1 == null || y2 == null) return;
      ctx.fillStyle = fill; ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = 1; ctx.setLineDash([4, 4]); ctx.strokeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1)); ctx.setLineDash([]); }
    };
    if (st.range_high != null && st.range_low != null) {
      const x1 = X(NY.RANGE_MIN), x2 = X(NY.RANGE_MIN + 30);
      const yh = Y(st.range_high), yl = Y(st.range_low);
      if (x1 != null && x2 != null && yh != null && yl != null) {
        ctx.fillStyle = "rgba(227,179,65,0.07)";
        ctx.fillRect(x1, Math.min(yh, yl), x2 - x1, Math.abs(yl - yh));
        ctx.strokeStyle = "rgba(227,179,65,0.4)"; ctx.setLineDash([4, 4]); ctx.lineWidth = 1;
        ctx.strokeRect(x1, Math.min(yh, yl), x2 - x1, Math.abs(yl - yh));
        ctx.setLineDash([]);
        ctx.fillStyle = "rgba(227,179,65,0.8)"; ctx.font = "10px system-ui";
        ctx.fillText("09:30 OPENING RANGE", x1 + 4, Math.min(yh, yl) - 4);
      }
    }
    const o = st.position
      ? { entry: st.position.entry, stop: st.position.stop, target: st.position.target }
      : (() => { const l = st.order || this._loggedLevels(); return l ? { entry: l.entry ?? l.order, stop: l.stop, target: l.target } : null; })();
    if (o) {
      const fillEv = (st.events || []).find((e) => e.type === "ENTRY_FILLED");
      const sigEv = (st.events || []).find((e) => e.type === "SIGNAL_ORDER_PLACED");
      const exitEv = (st.events || []).find((e) => e.type === "EXIT");
      const startMin = fillEv ? fillEv.minute : sigEv ? sigEv.minute : null;
      const endMin = exitEv ? exitEv.minute : NY.EXIT_MIN;
      if (startMin != null) {
        const x1 = X(startMin), x2 = X(endMin);
        const ye = Y(o.entry), yt = Y(o.target), ys = Y(o.stop);
        if (x1 != null && x2 != null) {
          if (ye != null && yt != null) rect(x1, x2, ye, yt, "rgba(46,189,133,0.06)");
          if (ye != null && ys != null) rect(x1, x2, ye, ys, "rgba(246,70,93,0.06)");
          ctx.strokeStyle = "rgba(91,156,246,0.5)"; ctx.setLineDash([2, 3]);
          ctx.beginPath(); ctx.moveTo(x1, 0); ctx.lineTo(x1, h); ctx.stroke(); ctx.setLineDash([]);
        }
      }
    }
  }
  _barsDay() {
    // derive day from candle source stored on setData
    return this._day || null;
  }
  setDay(day) { this._day = day; }

  onCross(p) {
    if (!this.legend) return;
    if (!p || !p.time || !p.seriesData || !p.seriesData.get(this.series)) {
      this.legend.innerHTML = TerminalChart.legendDefault(); return;
    }
    const d = p.seriesData.get(this.series);
    const { off } = nyParts(Date.now());
    const min = this._minuteFromTime(p.time);
    const ist = istFromNyMinute(min, off);
    const chg = ((d.close - d.open) / d.open) * 100;
    this.legend.innerHTML =
      `<b>${hhmm(min)} NY</b><span class="dim">·</span><b>${ist} IST</b>` +
      `<span class="dim">O</span>${fmt(d.open)}<span class="dim">H</span>${fmt(d.high)}` +
      `<span class="dim">L</span>${fmt(d.low)}<span class="dim">C</span>${fmt(d.close)}` +
      `<span class="${chg >= 0 ? "up" : "down"}">${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%</span>`;
  }
  _minuteFromTime(fakeSec) {
    const tf = this.tf || 1;
    const minOfDay = Math.floor((fakeSec % 86400) / 60);
    return Math.floor(minOfDay / tf) * tf;
  }
}

const fmt = (x) => x == null ? "—" : (+x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/* re-import aggregation here to avoid circular deps in pages */
function aggregate(cs, tf) {
  if (!cs || !cs.length) return [];
  if (tf === 1) return cs.map((c) => ({ time: nyToFakeSec(c.day, c.minute), open: c.open, high: c.high, low: c.low, close: c.close }));
  const map = new Map();
  for (const c of cs) {
    const b = c.minute - (c.minute % tf);
    const key = c.day + "|" + b;
    let o = map.get(key);
    if (!o) map.set(key, { time: nyToFakeSec(c.day, b), open: c.open, high: c.high, low: c.low, close: c.close });
    else { o.high = Math.max(o.high, c.high); o.low = Math.min(o.low, c.low); o.close = c.close; }
  }
  return [...map.values()].sort((a, b) => a.time - b.time);
}
export { aggregate };

/* --------------------------- small chart factories --------------------- */
export function makeLineChart(el, data, color = BLUE, height = 180) {
  if (!el || !data || !data.length) { if (el) el.innerHTML = `<div class="empty small">No data yet.</div>`; return null; }
  el.innerHTML = "";
  const chart = LightweightCharts.createChart(el, { ...baseOptions(height),
    grid: { vertLines: { color: "transparent" }, horzLines: { color: GRID } },
    rightPriceScale: { visible: false }, timeScale: { borderColor: BORDER, timeVisible: false, secondsVisible: false },
    crosshair: { mode: LightweightCharts.CrosshairMode.Magnet } });
  const s = chart.addAreaSeries({ lineColor: color, topColor: color + "33", bottomColor: color + "05",
    lineWidth: 2, priceLineVisible: false, lastValueVisible: true });
  s.setData(data);
  const ro = new ResizeObserver(() => { const w = el.clientWidth; if (w > 0) chart.applyOptions({ width: w, height }); });
  ro.observe(el);
  chart.timeScale().fitContent();
  return chart;
}

export function makeHistChart(el, data, height = 180) {
  if (!el || !data || !data.length) { if (el) el.innerHTML = `<div class="empty small">No trades recorded yet.</div>`; return null; }
  el.innerHTML = "";
  const chart = LightweightCharts.createChart(el, { ...baseOptions(height),
    grid: { vertLines: { color: "transparent" }, horzLines: { color: GRID } },
    rightPriceScale: { visible: false }, timeScale: { borderColor: BORDER, timeVisible: false, secondsVisible: false } });
  const s = chart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price", precision: 0, minMove: 1 } });
  s.setData(data.map((d) => ({ time: d.time, value: d.value, color: d.value >= 0 ? UP : DOWN })));
  const ro = new ResizeObserver(() => { const w = el.clientWidth; if (w > 0) chart.applyOptions({ width: w, height }); });
  ro.observe(el);
  chart.timeScale().fitContent();
  return chart;
}
