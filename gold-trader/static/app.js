const $ = id => document.getElementById(id);
const fmt = (x, d=2) => x==null ? "—" : Number(x).toLocaleString("en-US",{minimumFractionDigits:d, maximumFractionDigits:d});

async function jget(u){ const r = await fetch(u); if(!r.ok) throw new Error(await r.text()); return r.json(); }

let lastCandles = [];

function drawChart(){
  const cv = $("chart"), ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height, pad = {l:46, r:10, t:14, b:22};
  const cs = lastCandles.slice(-90);
  if(!cs.length){ ctx.clearRect(0,0,W,H); return; }
  let lo = Math.min(...cs.map(c=>c.low)), hi = Math.max(...cs.map(c=>c.high));
  const st = window.__state || {};
  if(st.range_high){ lo = Math.min(lo, st.range_low); hi = Math.max(hi, st.range_high); }
  if(st.order){ lo = Math.min(lo, st.order.stop, st.order.target); hi = Math.max(hi, st.order.stop, st.order.target); }
  const span = (hi-lo)||1; lo -= span*0.04; hi += span*0.04;
  const X = i => pad.l + i*(W-pad.l-pad.r)/Math.max(cs.length-1,1);
  const Y = p => pad.t + (hi-p)*(H-pad.t-pad.b)/(hi-lo);
  ctx.clearRect(0,0,W,H);
  // grid
  ctx.strokeStyle = "#1a2130"; ctx.fillStyle = "#5b6679"; ctx.font = "10px sans-serif";
  for(let k=0;k<=4;k++){ const p = lo+(hi-lo)*k/4, y=Y(p);
    ctx.beginPath(); ctx.moveTo(pad.l,y); ctx.lineTo(W-pad.r,y); ctx.stroke();
    ctx.fillText(p.toFixed(0), 2, y+3); }
  // candles
  const w = Math.max(2, (W-pad.l-pad.r)/cs.length*0.6);
  cs.forEach((c,i)=>{
    const up = c.close>=c.open;
    ctx.strokeStyle = up ? "#3fb27f" : "#e05555"; ctx.fillStyle = ctx.strokeStyle;
    ctx.beginPath(); ctx.moveTo(X(i), Y(c.high)); ctx.lineTo(X(i), Y(c.low)); ctx.stroke();
    const y1=Y(Math.max(c.open,c.close)), y2=Y(Math.min(c.open,c.close));
    ctx.fillRect(X(i)-w/2, y1, w, Math.max(1,y2-y1));
  });
  // 09:30 range lines
  if(st.range_high){
    ctx.strokeStyle="#e8b64c"; ctx.setLineDash([4,4]);
    [[st.range_high],[st.range_low]].forEach(([p])=>{ ctx.beginPath(); ctx.moveTo(pad.l,Y(p)); ctx.lineTo(W-pad.r,Y(p)); ctx.stroke(); });
    ctx.fillStyle="#e8b64c"; ctx.fillText("09:30 range", W-pad.r-90, Y(st.range_high)-4);
    ctx.setLineDash([]);
  }
  // order levels
  if(st.order){
    const o=st.order;
    ctx.setLineDash([]);
    [["ENTRY",o.order,"#7fb3ff"],["STOP",o.stop,"#e05555"],["TARGET",o.target,"#3fb27f"]].forEach(([lab,p,col])=>{
      ctx.strokeStyle=col; ctx.beginPath(); ctx.moveTo(pad.l,Y(p)); ctx.lineTo(W-pad.r,Y(p)); ctx.stroke();
      ctx.fillStyle=col; ctx.fillText(`${lab} ${p.toFixed(2)}`, pad.l+4, Y(p)-4);
    });
  }
  // session marker
  ctx.fillStyle="#5b6679"; ctx.fillText("NY 09:30 = 19:00/20:00 IST", pad.l, H-6);
}

function render(st){
  window.__state = st;
  $("mode").textContent = st.mode + (st.virtual_day ? ` · day ${st.virtual_day}` : "");
  $("ny").textContent = st.ny_time; $("ist").textContent = st.ist_time;
  $("spot").textContent = fmt(st.spot);
  const b = $("banner");
  if(st.mode.startsWith("replay")){ b.classList.remove("hidden");
    b.textContent = "▶ DEMO REPLAY — real 2026 FTMO minute data on an accelerated clock (~2 min per trading day). Switch to a live feed with GOLD_FEED=binance|dukascopy|goldapi|yahoo when you deploy."; }
  else b.classList.add("hidden");
  $("feedline").textContent = `feed: ${st.feed_name} ${st.feed_ok?"✓":"✗ unreachable"} · telegram: ${st.telegram?"ON":"off"}`;
  $("a-tg").textContent = st.telegram ? "connected" : "off";

  // range card
  $("r-high").textContent = fmt(st.range_high); $("r-low").textContent = fmt(st.range_low);
  const h = (st.range_high&&st.range_low)? (st.range_high-st.range_low) : null;
  $("r-h").textContent = fmt(h);
  const need = 10*(st.config?.spread ?? 0.45);
  $("r-f").textContent = h==null ? "—" : (h>=need ? `PASS (≥ $${need.toFixed(2)})` : `FAIL (needs ≥ $${need.toFixed(2)})`);
  $("r-f").style.color = (h!=null && h>=need) ? "#3fb27f" : "#e05555";
  $("r-s").textContent = st.state;

  // account
  $("a-eq").textContent = "$"+fmt(st.equity);
  $("a-t").textContent = `${st.stats.trades} / ${st.stats.wins}`;
  $("a-p").textContent = (st.stats.pnl_usd>=0?"+":"")+"$"+fmt(st.stats.pnl_usd);
  $("a-p").style.color = st.stats.pnl_usd>=0 ? "#3fb27f" : "#e05555";
  $("a-risk").textContent = `${((st.config?.risk_pct??0.01)*100).toFixed(1)}% = $${fmt((st.config?.equity??5000)*(st.config?.risk_pct??0.01),0)}`;

  // signal card
  const sb = $("signal-body"), card = $("signal-card");
  const pos = st.position, od = st.order;
  const signalHTML = (side, entry, stop, target, r, oz, extra="") => `
    <div class="side ${side==='BUY'?'buy':'sell'}">${side==='BUY'?'🟢 BUY':'🔴 SELL'} @ ${fmt(entry)}</div>
    <div class="levels">
      <div class="level"><label>ENTRY (stop-order)</label><b>${fmt(entry)}</b></div>
      <div class="level stop"><label>STOP-LOSS</label><b>${fmt(stop)}</b></div>
      <div class="level target"><label>TARGET (1:3)</label><b>${fmt(target)}</b></div>
    </div>
    <div class="meta"><span class="pill">R = $${fmt(r)}</span><span class="pill">Size ${oz} oz</span><span class="pill">Risk $${fmt(oz*r,0)} (1%)</span><span class="pill">RR 1:3</span>${extra}</div>`;
  if(pos && !pos.done){
    sb.innerHTML = signalHTML(pos.direction===1?"BUY":"SELL", pos.entry, pos.stop, pos.target, pos.R, pos.oz,
      `<span class="pill">IN TRADE → exit ${pos.reason}</span>`);
    card.style.borderColor = pos.direction===1 ? "#3fb27f" : "#e05555";
  } else if(od){
    const left = Math.max(0, od.expires_min - st.ny_minute);
    sb.innerHTML = signalHTML(od.side, od.order, od.stop, od.target, od.R, od.oz,
      `<span class="pill">⏱ order valid ${left} more min (09:59 NY cap)</span>`);
    card.style.borderColor = "#e8b64c";
  } else if(st.state.startsWith("SKIPPED") || st.state==="NO_CONFIRM" || st.state==="DAY_DEAD" || st.state==="ORDER_EXPIRED" || st.state==="ORDER_REJECTED"){
    sb.innerHTML = `<div class="muted">No trade today — ${st.state.replace(/_/g," ").toLowerCase()}.</div>`;
    card.style.borderColor = "var(--line)";
  } else if(st.state==="TRADED"){
    const p = pos;
    sb.innerHTML = `<div class="side ${p.pnlR>0?'buy':'sell'}">${p.pnlR>0?"✅":"🛑"} CLOSED ${p.reason.toUpperCase()}</div>
      <div class="levels"><div class="level"><label>EXIT</label><b>${fmt(p.exit_px)}</b></div>
      <div class="level ${p.pnlR>0?'target':'stop'}"><label>P&L</label><b>${p.net_usd>0?"+":""}$${fmt(p.net_usd)}</b></div>
      <div class="level"><label>R</label><b>${p.pnlR>0?"+":""}${p.pnlR.toFixed(2)}R</b></div></div>
      <div class="muted">Next signal: the next 09:30 NY candle (19:30/20:30 IST).</div>`;
    card.style.borderColor = "var(--line)";
  } else {
    sb.innerHTML = `<div class="muted">State: ${st.state}. Watching for the 09:30 NY candle (19:30 / 20:30 IST)…</div>`;
    card.style.borderColor = "var(--line)";
  }

  // events
  $("events").innerHTML = (st.events||[]).slice().reverse().map(e=>{
    const p = e.payload||{};
    let txt = e.type.replaceAll("_"," ");
    if(e.type==="SIGNAL_ORDER_PLACED") txt = `SIGNAL ${p.side} @ ${p.order} · SL ${p.stop} · TP ${p.target} · ${p.oz} oz`;
    if(e.type==="RANGE_SET") txt = `09:30 range ${p.range_low}–${p.range_high} (H=$${p.height}) — filter passed`;
    if(e.type==="FILTER_FAIL") txt = `range $${p.range} < 10× spread ($${p.need}) — day skipped`;
    if(e.type==="ENTRY_FILLED") txt = `FILLED ${p.side} @ ${p.entry}`;
    if(e.type==="EXIT") txt = `EXIT ${p.reason} @ ${p.exit} → ${p.pnl_usd>0?"+":""}$${p.pnl_usd} (${p.pnl_R>0?"+":""}${p.pnl_R}R)`;
    const ist = e.ist || "";
    return `<li><span class="t">${ist}</span>${txt}</li>`;
  }).join("") || "<li class='muted'>No events yet.</li>";
}

async function refresh(){
  try{
    const [st, cs, tr] = await Promise.all([jget("/api/state"), jget("/api/candles?n=90"), jget("/api/trades")]);
    lastCandles = cs; render(st); drawChart();
    const tb = $("trades").querySelector("tbody");
    tb.innerHTML = tr.trades.map(t=>`<tr>
      <td>${t.day}</td><td class="${t.side==='BUY'?'buy':'sell'}">${t.side}</td><td>${fmt(t.entry)}</td>
      <td>${fmt(t.stop)}</td><td>${fmt(t.target)}</td><td>${fmt(t.exit)}</td><td>${t.reason}</td>
      <td class="${t.r>0?'pos':'neg'}">${t.r>0?"+":""}${t.r.toFixed(2)}R</td>
      <td class="${t.pnl_usd>0?'pos':'neg'}">${t.pnl_usd>0?"+":""}$${fmt(t.pnl_usd)}</td>
      <td>$${fmt(t.equity_after,0)}</td></tr>`).join("") || `<tr><td colspan="10" class="muted">No trades yet.</td></tr>`;
  }catch(e){ console.error(e); }
}
refresh(); setInterval(refresh, 1000);
