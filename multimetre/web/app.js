"use strict";
// Multimetre dashboard: vanilla JS, no external libraries, charts drawn on canvas.

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const NF1 = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });
const NF0 = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 });
const NF2 = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 2 });
const f1 = (v) => (v == null ? "–" : NF1.format(v));
const f0 = (v) => (v == null ? "–" : NF0.format(v));
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const cssv = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const tFmt = (ts, o) => new Date(ts * 1000).toLocaleString("tr-TR", o);
const hhmm = (ts) => tFmt(ts, { hour: "2-digit", minute: "2-digit" });
const full = (ts) => tFmt(ts, { day: "numeric", month: "short", year: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit" });
function dur(h) {
  if (h == null || !isFinite(h)) return "–";
  const m = Math.round(h * 60);
  return m >= 60 ? `${Math.floor(m / 60)} sa ${m % 60} dk` : `${m} dk`;
}
function bytesRate(b) {
  if (b == null) return "–";
  if (b >= 1048576) return NF1.format(b / 1048576) + " MB/sn";
  if (b >= 1024) return NF0.format(b / 1024) + " KB/sn";
  return NF0.format(b) + " B/sn";
}
async function api(p, opt) {
  const r = await fetch(p, opt);
  if (!r.ok) throw new Error(p + " " + r.status);
  return r.json();
}
const ICON = { good: "✓", warning: "!", serious: "!", critical: "!", neutral: "i" };
const badge = (level, text) => `<span class="badge"><span class="ico ${level}" aria-hidden="true">${ICON[level] || "i"}</span><span>${esc(text)}</span></span>`;
const SERIES = { cpu: "--s1", gpu: "--s2", sys: "--s3" };
const MARK_LEVEL = { shutdown: "critical", display: "serious", nvidia: "serious", amd: "serious", whea: "serious", thermal: "serious", appcrash: "neutral", apphang: "neutral" };

// ------------------------------------------------------------------ tabs
let tab = "simdi";
$$(".tabs button").forEach((b) => b.addEventListener("click", () => {
  tab = b.dataset.tab;
  $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
  $$(".tab").forEach((s) => s.classList.toggle("on", s.id === tab));
  history.replaceState(null, "", "#" + tab);
  load(tab);
}));
if (location.hash && $("#" + location.hash.slice(1))) {
  const b = $(`.tabs button[data-tab="${location.hash.slice(1)}"]`);
  if (b) setTimeout(() => b.click(), 0);
}

function load(t) {
  const fn = { simdi: loadNow, gecmis: loadHistory, kapanmalar: loadShutdowns, pil: loadBattery, uyarilar: loadAlerts }[t];
  if (fn) fn().catch((e) => console.error(e));
}

// ------------------------------------------------------------------ chart
// Line chart on canvas: one y-axis, 2px lines, recessive grid, crosshair tooltip,
// event marks as thin vertical lines with a dot on top.
function lineChart(canvas, o) {
  canvas._o = o;
  drawChart(canvas, null);
  if (!canvas._hover) {
    canvas._hover = true;
    canvas.addEventListener("mousemove", (e) => drawChart(canvas, e));
    canvas.addEventListener("mouseleave", () => { drawChart(canvas, null); $("#tip").hidden = true; });
  }
}
function niceMax(v) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (v <= m * p) return m * p;
  return 10 * p;
}
function drawChart(canvas, ev) {
  const o = canvas._o;
  if (!o) return;
  const dpr = window.devicePixelRatio || 1;
  const W = canvas.clientWidth, H = canvas.clientHeight;
  if (!W || !H) return;
  if (canvas.width !== Math.round(W * dpr)) { canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr); }
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, W, H);
  const L = 42, R = 12, T = 12, B = 22;
  const pw = W - L - R, ph = H - T - B;
  const rows = o.rows || [];
  const t0 = o.t0, t1 = o.t1;
  let ymax = o.yMaxMin || 1, ymin = o.yMin != null ? o.yMin : 0;
  for (const s of o.series) for (const r of rows) { const v = r[s.key]; if (v != null && v > ymax) ymax = v; }
  ymax = o.yMax != null ? o.yMax : niceMax(ymax);
  const X = (t) => L + ((t - t0) / (t1 - t0)) * pw;
  const Y = (v) => T + ph - ((v - ymin) / (ymax - ymin)) * ph;
  const txt2 = cssv("--text-secondary"), grid = cssv("--grid"), line = cssv("--line");
  c.font = "11px Segoe UI, system-ui, sans-serif";
  c.fillStyle = txt2; c.strokeStyle = grid; c.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const v = ymin + ((ymax - ymin) * i) / 4, y = Math.round(Y(v)) + 0.5;
    c.beginPath(); c.moveTo(L, y); c.lineTo(L + pw, y); c.stroke();
    c.textAlign = "right"; c.textBaseline = "middle"; c.fillText(NF0.format(v), L - 6, y);
  }
  c.strokeStyle = line; c.beginPath(); c.moveTo(L, T + ph + 0.5); c.lineTo(L + pw, T + ph + 0.5); c.stroke();
  // x ticks
  const span = t1 - t0;
  const step = span <= 3700 ? 600 : span <= 6.5 * 3600 ? 3600 : span <= 26 * 3600 ? 3 * 3600 : 86400;
  const tz = new Date().getTimezoneOffset() * 60;
  c.textAlign = "center"; c.textBaseline = "top"; c.fillStyle = txt2;
  for (let t = Math.ceil((t0 - tz) / step) * step + tz; t <= t1; t += step) {
    const x = X(t);
    if (x < L + 15 || x > L + pw - 15) continue;
    c.fillText(step >= 86400 ? tFmt(t, { day: "numeric", month: "short" }) : hhmm(t), x, T + ph + 5);
  }
  // marks
  for (const m of o.marks || []) {
    if (m.ts < t0 || m.ts > t1) continue;
    const x = Math.round(X(m.ts)) + 0.5;
    const col = cssv("--" + (MARK_LEVEL[m.kind] || "neutral"));
    c.strokeStyle = col; c.globalAlpha = 0.55; c.beginPath(); c.moveTo(x, T); c.lineTo(x, T + ph); c.stroke();
    c.globalAlpha = 1; c.fillStyle = col; c.beginPath(); c.arc(x, T, 4, 0, 7); c.fill();
  }
  // series
  const gap = o.gapS || 60;
  c.lineWidth = 2; c.lineJoin = "round"; c.lineCap = "round";
  for (const s of o.series) {
    c.strokeStyle = cssv(s.color);
    c.beginPath();
    let pen = false, lastT = null;
    for (const r of rows) {
      const v = r[s.key];
      if (v == null || (lastT != null && r.ts - lastT > gap)) pen = false;
      if (v != null) {
        const x = X(r.ts), y = Y(Math.min(Math.max(v, ymin), ymax));
        if (pen) c.lineTo(x, y); else c.moveTo(x, y);
        pen = true;
      }
      lastT = r.ts;
    }
    c.stroke();
  }
  if (!rows.length) {
    c.fillStyle = txt2; c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText(o.empty || "Bu aralıkta kayıt yok", L + pw / 2, T + ph / 2);
  }
  // hover
  const tip = $("#tip");
  if (!ev || !rows.length) return;
  const rect = canvas.getBoundingClientRect();
  const mx = ev.clientX - rect.left;
  if (mx < L || mx > L + pw) { tip.hidden = true; return; }
  const tt = t0 + ((mx - L) / pw) * (t1 - t0);
  let lo = 0, hi = rows.length - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (rows[mid].ts < tt) lo = mid; else hi = mid; }
  const r = Math.abs(rows[lo].ts - tt) < Math.abs(rows[hi].ts - tt) ? rows[lo] : rows[hi];
  const x = Math.round(X(r.ts)) + 0.5;
  c.strokeStyle = txt2; c.lineWidth = 1; c.setLineDash([3, 3]);
  c.beginPath(); c.moveTo(x, T); c.lineTo(x, T + ph); c.stroke(); c.setLineDash([]);
  let html = `<b>${esc(tFmt(r.ts, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" }))}</b>`;
  for (const s of o.series) {
    const v = r[s.key];
    if (v != null) {
      c.fillStyle = cssv(s.color); c.strokeStyle = cssv("--surface-1"); c.lineWidth = 2;
      c.beginPath(); c.arc(X(r.ts), Y(Math.min(v, ymax)), 4, 0, 7); c.fill(); c.stroke();
    }
    html += `<div class="row"><span><i style="background:${cssv(s.color)}"></i>${esc(s.label)}</span><b>${v == null ? "–" : NF1.format(v) + " " + s.unit}</b></div>`;
  }
  const near = (o.marks || []).filter((m) => Math.abs(X(m.ts) - mx) < 6);
  for (const m of near) html += `<div>${badge(MARK_LEVEL[m.kind] || "neutral", hhmm(m.ts) + " " + m.text)}</div>`;
  if (o.extra) html += o.extra(r);
  tip.innerHTML = html; tip.hidden = false;
  const tx = ev.clientX + 14, tw = tip.offsetWidth;
  tip.style.left = (tx + tw > window.innerWidth ? ev.clientX - tw - 14 : tx) + "px";
  tip.style.top = Math.max(8, ev.clientY - 20) + "px";
}
function legend(el, series) {
  el.innerHTML = series.map((s) => `<span><i style="background:${cssv(s.color)}"></i>${esc(s.label)}</span>`).join("");
}
function spark(canvas, vals, color) {
  const dpr = window.devicePixelRatio || 1, W = canvas.clientWidth, H = canvas.clientHeight;
  if (!W) return;
  canvas.width = W * dpr; canvas.height = H * dpr;
  const c = canvas.getContext("2d"); c.setTransform(dpr, 0, 0, dpr, 0, 0);
  const v = vals.filter((x) => x != null);
  if (v.length < 2) return;
  let lo = Math.min(...v), hi = Math.max(...v);
  if (hi - lo < 4) { lo -= 2; hi += 2; }
  c.strokeStyle = cssv(color); c.lineWidth = 2; c.lineJoin = "round"; c.beginPath();
  let pen = false;
  vals.forEach((x, i) => {
    if (x == null) { pen = false; return; }
    const px = (i / (vals.length - 1)) * (W - 2) + 1, py = H - 2 - ((x - lo) / (hi - lo)) * (H - 4);
    if (pen) c.lineTo(px, py); else c.moveTo(px, py);
    pen = true;
  });
  c.stroke();
}

// ------------------------------------------------------------------ Şimdi
let lastNow = null;
async function loadNow() {
  const d = await api("/api/now");
  lastNow = d;
  renderHeader(d);
  const s = d.sample;
  if (!s) { $("#neden").innerHTML = "<li>İlk ölçüm bekleniyor…</li>"; return; }
  const onBatt = s.on_ac === 0;

  // badges
  const bs = d.badges || [];
  $("#rozetler").innerHTML = bs.length ? bs.map((b) => badge(b.level, b.text)).join("") : badge("good", "Şu an bir sorun görünmüyor");

  // power tile
  if (onBatt) {
    const w = d.draw_avg_w != null ? d.draw_avg_w : s.draw_w;
    $("#v-guc").innerHTML = `${f0(w)}<small>W</small>`;
    $("#s-guc").innerHTML = `Pilden · tahmini kalan <b>${dur(d.runtime_h)}</b> · pil %${f0(s.batt_pct)}<br>anlık ${f1(s.draw_w)} W, son 2 dk ortalaması ${f1(d.draw_avg_w)} W`;
  } else {
    $("#v-guc").innerHTML = "Prizde";
    $("#s-guc").innerHTML = s.charge_w ? `Şarj oluyor: ${f1(s.charge_w)} W · pil %${f0(s.batt_pct)}<br>Prizdeyken toplam çekiş ölçülemiyor.`
      : `Pil %${f0(s.batt_pct)}${s.batt_pct >= 99 ? " (dolu)" : ""}<br>Prizdeyken toplam çekiş ölçülemiyor; yalnız pildeyken görünür.`;
  }
  // cpu temp
  $("#v-cput").innerHTML = s.cpu_temp == null ? "–" : `${f0(s.cpu_temp)}<small>°C</small>`;
  const zones = Object.entries(s.zones || {}).map(([k, v]) => `${k.replace(/^_(SB|TZ)\./, "")} ${f0(v)}°`).join(", ");
  const thr = s.throttled ? `<b>Isıdan yavaşlama var</b> (sınır %${f0(s.passive_limit)})` : "Yavaşlama yok";
  $("#s-cput").innerHTML = `${thr}<br><span title="ACPI termal bölgeleri">Bölgeler: ${esc(zones || "–")}</span>`;
  spark($("#sp-cput"), (d.recent || []).map((r) => r.cpu_temp), SERIES.cpu);
  // gpu
  if (s.nvml) {
    $("#v-gpu").innerHTML = `${f0(s.gpu_temp)}<small>°C</small>`;
    $("#s-gpu").innerHTML = `${f1(s.gpu_w)} W · yük %${f0(s.gpu_util)} · P${s.gpu_pstate ?? "?"} · ${f0(s.gpu_clk)} MHz<br>${s.dgpu_display ? "Ekranı bu kart sürüyor (Optimus kapalı)" : "Ekranı dahili kart sürüyor"}`;
  } else if (s.nv_dstate === 3) {
    $("#v-gpu").innerHTML = "Uyuyor";
    $("#s-gpu").innerHTML = "Kart derin uykuda (D3), güç harcamıyor.<br>Uyandırmamak için sorgulanmıyor.";
  } else {
    $("#v-gpu").innerHTML = "–";
    $("#s-gpu").innerHTML = `Pilde, kartı uyandırmamak için sorgulanmadı.<br>Windows'a göre kart yükü %${f1(s.nv_util)}`;
  }
  // cpu load
  $("#v-cpu").innerHTML = `%${f0(s.cpu_pct)}`;
  $("#s-cpu").innerHTML = `${s.cpu_mhz ? NF2.format(s.cpu_mhz / 1000) + " GHz ortalama" : "frekans –"} · en yüklü çekirdek %${f0(s.core_max)}`;
  $("#cores").innerHTML = (s.cores || []).map((v) => `<i style="height:${Math.max(3, v)}%" title="%${f0(v)}"></i>`).join("");
  // ram
  const tot = d.static.ram_total_mb;
  $("#v-ram").innerHTML = `%${f0(s.mem_pct)}`;
  $("#s-ram").innerHTML = `${NF1.format(s.mem_used_mb / 1024)} / ${NF1.format(tot / 1024)} GB kullanımda<br>Ayrılan (commit) %${f0(s.commit_pct)} · ${f1(s.commit_gb)} GB`;

  $("#neden").innerHTML = (d.explain || []).map((l) => `<li>${esc(l)}</li>`).join("");

  // tables
  const maxCpu = Math.max(1, ...(d.top_cpu || []).map((a) => a.cpu));
  $("#tb-cpu").innerHTML = `<tr><th>Uygulama</th><th class="n">İşlemci</th><th></th><th class="n">Bellek</th></tr>` +
    (d.top_cpu || []).filter((a) => a.cpu > 0).map((a) => `<tr><td>${esc(a.n)}</td><td class="n">%${NF1.format(a.cpu)}</td><td><div class="bar"><i style="width:${(a.cpu / maxCpu) * 100}%;background:${cssv(SERIES.cpu)}"></i></div></td><td class="n">${f0(a.mem)} MB</td></tr>`).join("") ||
    `<tr><td colspan="4" class="muted">Ölçülüyor…</td></tr>`;
  const eng = { "3D": "çizim/3B", VideoDecode: "video çözme", VideoEncode: "video kodlama", Copy: "kopyalama", Compute: "hesaplama" };
  $("#tb-gpu").innerHTML = `<tr><th>Uygulama</th><th>Kart</th><th class="n">Yük</th><th>İş</th></tr>` +
    ((d.top_gpu || []).map((a) => `<tr><td>${esc(a.n)}</td><td>${a.ga === "NVIDIA" ? "NVIDIA" : a.ga === "AMD" ? "AMD 610M" : esc(a.ga)}</td><td class="n">%${NF1.format(a.gpu)}</td><td>${esc(eng[a.ge] || a.ge || "")}</td></tr>`).join("") ||
      `<tr><td colspan="4" class="muted">Şu an ekran kartını kullanan uygulama yok.</td></tr>`);
  $("#tb-mem").innerHTML = `<tr><th>Uygulama</th><th class="n">Bellek</th></tr>` +
    (d.top_mem || []).map((a) => `<tr><td>${esc(a.n)}</td><td class="n">${NF1.format(a.mem / 1024)} GB</td></tr>`).join("");

  // system facts
  const ad = (d.static.adapters || []).map((a) => a.name).join(" + ");
  const ovl = { verimli: "En iyi güç verimliliği", dengeli: "Dengeli", performans: "En iyi performans" };
  const dst = (x) => (x === 0 ? "açık (D0)" : x === 3 ? "uykuda (D3)" : x == null ? "?" : "D" + x);
  const up = s.uptime_s;
  const kv = [
    ["İşlemci", d.static.cpu_name], ["Ekran kartları", ad],
    ["Ekran", `${s.hz ? s.hz + " Hz" : "–"}${s.dgpu_display ? " · NVIDIA sürüyor" : ""}`],
    ["Güç planı", s.plan || "–"], ["Windows güç modu", ovl[s.overlay] || s.overlay || "–"],
    ["NVIDIA kartı", dst(s.nv_dstate) + (s.nv_util ? ` · yük %${f1(s.nv_util)}` : "")],
    ["AMD 610M", dst(s.amd_dstate) + (s.amd_util ? ` · yük %${f1(s.amd_util)}` : "")],
    ["Pil voltajı", s.voltage_mv ? NF2.format(s.voltage_mv / 1000) + " V" : "–"],
    ["Disk", `okuma ${bytesRate(s.disk_r_bps)} · yazma ${bytesRate(s.disk_w_bps)}`],
    ["Ağ", `↓ ${bytesRate(s.net_rx_bps)} · ↑ ${bytesRate(s.net_tx_bps)}`],
    ["Açık kalma süresi", up ? dur(up / 3600) : "–"],
  ];
  if (s.meter_w != null) kv.push(["ACPI güç ölçer", f1(s.meter_w) + " W"]);
  $("#sistem").innerHTML = kv.map(([k, v]) => `<div><span class="k">${esc(k)}</span><span>${esc(v)}</span></div>`).join("");
  loadPil(false);
}

function renderHeader(d) {
  const s = d.sample;
  $("#kaynak").textContent = !s ? "" : s.on_ac === 0 ? `Pilde · %${f0(s.batt_pct)}` : `Prizde · %${f0(s.batt_pct)}`;
  $("#guncel").textContent = s ? "son ölçüm " + tFmt(s.ts, { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
  const p = d.paused_until;
  $("#duraklat").textContent = p ? `Duraklatıldı (${hhmm(p)}'e kadar) · Devam et` : "Duraklat 1 saat";
  $("#duraklat").dataset.paused = p ? "1" : "";
  const o = d.overhead || {};
  $("#altbilgi").textContent = `Multimetre'nin kendi yükü: işlemcinin ortalama %${NF2.format(o.cpu_pct_total || 0)}'i, ${f0(o.rss_mb)} MB bellek (${f0(o.private_mb)} MB özel). Veriler yalnızca bu bilgisayarda tutulur.`;
}
$("#duraklat").addEventListener("click", async () => {
  const paused = $("#duraklat").dataset.paused === "1";
  await api("/api/pause", { method: "POST", headers: { "X-Multimetre": "1", "Content-Type": "application/json" }, body: JSON.stringify({ seconds: paused ? 0 : 3600 }) });
  loadNow();
});

// pil modu card (only when ..\pil\pilmodu.py exists)
let pilT = 0;
async function loadPil(force) {
  if (!force && Date.now() - pilT < 30000) return;
  pilT = Date.now();
  let d;
  try { d = await api("/api/pil"); } catch (e) { return; }
  const card = $("#pilmodu");
  if (!d.var) { card.hidden = true; return; }
  card.hidden = false;
  if (!d.ok) { $("#pilmodu-durum").innerHTML = `<span class="k">Durum</span><span>okunamadı: ${esc(d.hata || "")}</span>`; return; }
  const u = d.durum || {};
  const names = { tasarruf: "Tasarruf", guc: "Güç", otomatik: "Otomatik" };
  const rows = [["Mod", names[u.mod] || u.mod], ["Kaynak", u.kaynak === "pil" ? "Pil" : (u.kaynak === "fis" || u.kaynak === "priz") ? "Fişte" : u.kaynak],
    ["Güç planı", u.plan], ["Ekran", u.hz ? u.hz + " Hz" : null],
    ["Ekran kartı", u.dgpu_direkt === true ? "NVIDIA (Optimus kapalı)" : u.dgpu_direkt === false ? "Hibrit (Optimus açık)" : null]];
  $("#pilmodu-durum").innerHTML = rows.filter((r) => r[1] != null).map(([k, v]) => `<span class="k">${esc(k)}</span><span>${esc(v)}</span>`).join("") +
    ((u.uyarilar || []).length ? `<span class="k">Notlar</span><span>${u.uyarilar.map(esc).join("<br>")}</span>` : "");
  $$("#pilmodu button").forEach((b) => b.classList.toggle("on", b.dataset.mod === u.mod));
}
$$("#pilmodu button").forEach((b) => b.addEventListener("click", async () => {
  $("#pilmodu-sonuc").textContent = "Uygulanıyor…";
  $$("#pilmodu button").forEach((x) => (x.disabled = true));
  try {
    const r = await api("/api/pil/mod", { method: "POST", headers: { "X-Multimetre": "1", "Content-Type": "application/json" }, body: JSON.stringify({ mod: b.dataset.mod }) });
    $("#pilmodu-sonuc").textContent = r.ok ? "Uygulandı." + (r.cikti ? " " + r.cikti.slice(0, 200) : "") : "Olmadı: " + (r.hata || r.cikti || "");
  } catch (e) { $("#pilmodu-sonuc").textContent = "Olmadı: " + e.message; }
  $$("#pilmodu button").forEach((x) => (x.disabled = false));
  loadPil(true);
}));

// ------------------------------------------------------------------ Geçmiş
let range = "1h", histData = null;
$$("#aralik button").forEach((b) => b.addEventListener("click", () => {
  range = b.dataset.r;
  $$("#aralik button").forEach((x) => x.classList.toggle("on", x === b));
  loadHistory();
}));
async function loadHistory() {
  const d = await api("/api/history?range=" + range);
  histData = d;
  drawHistory();
}
function drawHistory() {
  const d = histData;
  if (!d) return;
  const rows = d.rows, marks = d.marks;
  const step = rows.length > 1 ? (rows[rows.length - 1].ts - rows[0].ts) / (rows.length - 1) : 60;
  const gap = Math.max(d.source === "ham" ? 3 * d.interval.batt + 5 : 180, step * 3);
  const base = { rows, t0: d.t0, t1: d.t1, marks, gapS: gap };
  const isMin = d.source === "dakika";
  const sic = [{ key: "cpu_temp", label: "İşlemci", color: SERIES.cpu, unit: "°C" }, { key: "gpu_temp", label: "NVIDIA ekran kartı", color: SERIES.gpu, unit: "°C" }];
  legend($("#lg-sic"), sic);
  lineChart($("#c-sic"), { ...base, series: sic, yMaxMin: 60, yMin: 20,
    extra: isMin ? (r) => `<div class="muted">dakika içi en yüksek: işlemci ${f0(r.cpu_temp_max)}°, kart ${f0(r.gpu_temp_max)}°</div>` : null });
  const guc = [{ key: "draw_w", label: "Pilden toplam çekiş", color: SERIES.sys, unit: "W" }, { key: "gpu_w", label: "NVIDIA kartı", color: SERIES.gpu, unit: "W" }];
  legend($("#lg-guc"), guc);
  lineChart($("#c-guc"), { ...base, series: guc, yMaxMin: 40 });
  const yuk = [{ key: "cpu_pct", label: "İşlemci", color: SERIES.cpu, unit: "%" }, { key: "nv_util", label: "NVIDIA kartı", color: SERIES.gpu, unit: "%" }];
  legend($("#lg-yuk"), yuk);
  lineChart($("#c-yuk"), { ...base, series: yuk, yMax: 100 });
  const pil = [{ key: "batt_pct", label: "Pil", color: SERIES.sys, unit: "%" }];
  $("#lg-pil").innerHTML = "";
  lineChart($("#c-pil"), { ...base, series: pil, yMax: 100,
    extra: (r) => `<div class="muted">${r.on_ac == null ? "" : r.on_ac >= 0.5 ? "Prizde" : "Pilde"}</div>` });
  $("#h-bilgi").textContent = `${rows.length} nokta · ${isMin ? "dakikalık özetlerden" : "ham ölçümlerden"} · ${marks.length} olay`;
  const last = rows.slice(-60).reverse();
  $("#h-tablo").innerHTML = `<tr><th>Zaman</th><th class="n">İşlemci °C</th><th class="n">Kart °C</th><th class="n">Çekiş W</th><th class="n">Kart W</th><th class="n">İşlemci %</th><th class="n">Kart %</th><th class="n">Pil %</th></tr>` +
    last.map((r) => `<tr><td>${esc(tFmt(r.ts, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }))}</td><td class="n">${f0(r.cpu_temp)}</td><td class="n">${f0(r.gpu_temp)}</td><td class="n">${f1(r.draw_w)}</td><td class="n">${f1(r.gpu_w)}</td><td class="n">${f0(r.cpu_pct)}</td><td class="n">${f0(r.nv_util)}</td><td class="n">${f0(r.batt_pct)}</td></tr>`).join("");
}
window.addEventListener("resize", () => { if (tab === "gecmis") drawHistory(); });

// ------------------------------------------------------------------ Kapanmalar
async function loadShutdowns() {
  const d = await api("/api/shutdowns");
  const since = d.monitor_since;
  $("#k-bilgi").textContent = (since ? `Multimetre ${full(since)} tarihinden beri kayıt alıyor. ` : "") +
    `Windows'un "beklenmeyen kapanma" kayıtları (Kernel-Power 41) aşağıda. Kayıt varsa, kapanmadan önceki son 5 dakika gösterilir.`;
  const list = $("#k-liste");
  if (!d.shutdowns.length) { list.innerHTML = `<div class="card">${badge("good", "Kayıtlı beklenmeyen kapanma yok.")}</div>`; }
  else list.innerHTML = d.shutdowns.map((sd, i) => {
    const t = sd.crash_ts || sd.boot_ts;
    const ok = sd.status === "ok";
    const lv = ok ? (/ısınma/.test(sd.verdict) ? "critical" : "serious") : "neutral";
    return `<div class="card sd ${ok ? "ok" : ""}">
      <div class="hdr"><span class="when">${esc(full(t))}</span>${badge(lv, sd.verdict || "")}
      <span class="muted small">yeniden açılış ${esc(full(sd.boot_ts))}</span></div>
      <ul>${(sd.lines || []).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
      ${ok && sd.window && sd.window.length ? `<div class="grid2"><div><div class="legend small" id="lg-k${i}"></div><div class="mini"><canvas id="ck${i}a"></canvas></div></div><div><div class="legend small" id="lg-k${i}b"></div><div class="mini"><canvas id="ck${i}b"></canvas></div></div></div>` : ""}
    </div>`;
  }).join("");
  d.shutdowns.forEach((sd, i) => {
    if (sd.status !== "ok" || !sd.window || !sd.window.length) return;
    const w = sd.window, t1 = (sd.crash_ts || w[w.length - 1].ts) + 10, t0 = Math.min(w[0].ts, t1 - 300);
    const marks = [{ ts: sd.crash_ts || w[w.length - 1].ts, kind: "shutdown", text: "kapanma" }];
    const appsAt = (r) => (r.apps && r.apps.length ? `<div class="muted">${r.apps.slice(0, 3).map((a) => esc(a.n) + (a.gpu ? ` (kart %${f0(a.gpu)})` : a.cpu ? ` (%${f1(a.cpu)})` : "")).join(", ")}</div>` : "");
    const sa = [{ key: "cpu_temp", label: "İşlemci °C", color: SERIES.cpu, unit: "°C" }, { key: "gpu_temp", label: "Kart °C", color: SERIES.gpu, unit: "°C" }];
    legend($(`#lg-k${i}`), sa);
    lineChart($(`#ck${i}a`), { rows: w, t0, t1, series: sa, yMaxMin: 60, yMin: 20, marks, gapS: 60, extra: appsAt });
    const sb = [{ key: "draw_w", label: "Pilden çekiş W", color: SERIES.sys, unit: "W" }, { key: "gpu_w", label: "Kart W", color: SERIES.gpu, unit: "W" }];
    legend($(`#lg-k${i}b`), sb);
    lineChart($(`#ck${i}b`), { rows: w, t0, t1, series: sb, yMaxMin: 40, marks, gapS: 60, extra: appsAt });
  });
  // WER grouped by code
  const g = {};
  for (const r of d.wer) { const k = r.code; (g[k] = g[k] || { desc: r.desc, n: 0, last: 0 }); g[k].n++; g[k].last = Math.max(g[k].last, r.ts || 0); }
  const gl = Object.values(g).sort((a, b) => b.last - a.last);
  $("#k-wer").innerHTML = `<tr><th>Rapor</th><th class="n">Adet</th><th>En yeni dosya</th></tr>` +
    (gl.map((r) => `<tr><td>${esc(r.desc)}</td><td class="n">${r.n}</td><td>${r.last ? esc(full(r.last)) : "–"}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">Rapor yok.</td></tr>`);
  $("#k-olay").innerHTML = `<tr><th>Zaman</th><th>Olay</th></tr>` +
    (d.driver_events.slice(0, 40).map((e) => `<tr><td>${esc(full(e.ts))}</td><td>${esc(e.summary)}</td></tr>`).join("") || `<tr><td colspan="2" class="muted">Olay yok.</td></tr>`);
}

// ------------------------------------------------------------------ Pil sağlığı
async function loadBattery() {
  const d = await api("/api/battery");
  const st = d.static || {};
  const wh = (m) => (m ? NF1.format(m / 1000) + " Wh" : "–");
  const same = st.design_mwh && st.full_mwh && st.design_mwh === st.full_mwh;
  const tiles = [
    ["Tasarım kapasitesi", wh(st.design_mwh), st.chemistry ? "Kimya: " + st.chemistry : ""],
    ["Tam şarj kapasitesi", wh(d.full_mwh), same ? "Pil denetleyicisi tasarım değeriyle aynısını bildiriyor; gerçek yıpranma görünmeyebilir." : ""],
    ["Pil sağlığı", d.health_pct ? "%" + f0(d.health_pct) : "–", "tam şarj ÷ tasarım"],
    ["Şarj döngüsü", st.cycle_count ? f0(st.cycle_count) : "okunamıyor", st.cycle_count ? "" : "Pil denetleyicisi döngü sayısını bildirmiyor (0)."],
    ["Şu an", `%${f0(d.now.batt_pct)}`, `${d.now.on_ac === 0 ? "pilde, " + f1(d.now.draw_w) + " W çekiyor" : "prizde"}${d.now.voltage_mv ? " · " + NF2.format(d.now.voltage_mv / 1000) + " V" : ""}`],
  ];
  $("#p-tiles").innerHTML = tiles.map(([l, v, s]) => `<div class="tile"><div class="lbl">${esc(l)}</div><div class="big" style="font-size:28px">${esc(v)}</div><div class="sub">${esc(s)}</div></div>`).join("");
  $("#p-gun").innerHTML = `<tr><th>Gün</th><th class="n">Pilde</th><th class="n">Ort. çekiş</th><th class="n">Saatte</th><th class="n">Tam pille</th></tr>` +
    (d.daily.map((r) => `<tr><td>${esc(new Date(r.day + "T12:00").toLocaleDateString("tr-TR", { day: "numeric", month: "short", weekday: "short" }))}</td><td class="n">${dur(r.hours_on_batt)}</td><td class="n">${f1(r.avg_w)} W</td><td class="n">%${f1(r.pct_per_h)}</td><td class="n">${dur(r.runtime_h)}</td></tr>`).join("") ||
      `<tr><td colspan="5" class="muted">Henüz pilde geçen dakika kaydı yok.</td></tr>`);
  // runtime trend
  const rows = d.daily.slice().reverse().map((r) => ({ ts: new Date(r.day + "T12:00").getTime() / 1000, v: r.runtime_h }));
  const now = Date.now() / 1000;
  lineChart($("#c-sure"), { rows, t0: Math.min(now - 7 * 86400, rows.length ? rows[0].ts - 43200 : now), t1: now + 43200,
    series: [{ key: "v", label: "Tam pille süre", color: SERIES.sys, unit: "saat" }], yMaxMin: 3, gapS: 3 * 86400, empty: "Henüz pil verisi yok" });
  const apps = d.apps7 || [];
  const mx = Math.max(1, ...apps.map((a) => a.share));
  $("#p-app").innerHTML = `<tr><th>Uygulama</th><th class="n">Pay</th><th></th><th class="n">İşlemci süresi</th><th class="n">NVIDIA kartı</th><th class="n">AMD kartı</th></tr>` +
    (apps.map((a) => `<tr><td>${esc(a.n)}</td><td class="n">%${f1(a.share)}</td><td><div class="bar"><i style="width:${(a.share / mx) * 100}%;background:${cssv(SERIES.sys)}"></i></div></td><td class="n">${f1(a.cpu_min)} dk</td><td class="n">${f1(a.gpu_nv_min)} dk</td><td class="n">${f1(a.gpu_amd_min)} dk</td></tr>`).join("") ||
      `<tr><td colspan="6" class="muted">Henüz pilde geçen dakika kaydı yok.</td></tr>`);
}

// ------------------------------------------------------------------ Uyarılar
let evFilter = "";
const EV_GROUP = { shutdown: "kapanma", unexpected: "kapanma", display: "surucu", nvidia: "surucu", amd: "surucu", whea: "surucu", thermal: "surucu", thermal_info: "surucu", appcrash: "uygulama", apphang: "uygulama" };
$$("#olay-filtre button").forEach((b) => b.addEventListener("click", () => {
  evFilter = b.dataset.k;
  $$("#olay-filtre button").forEach((x) => x.classList.toggle("on", x === b));
  loadAlerts();
}));
async function loadAlerts() {
  const [st, ev] = await Promise.all([api("/api/status"), api("/api/events?days=30")]);
  const al = (st.alerts || []).slice().reverse();
  $("#u-son").innerHTML = `<tr><th>Zaman</th><th>Uyarı</th></tr>` +
    (al.map((a) => `<tr><td>${esc(full(a.ts))}</td><td><b>${esc(a.title)}</b><br><span class="muted">${esc(a.msg)}</span></td></tr>`).join("") ||
      `<tr><td colspan="2" class="muted">Multimetre bu oturumda henüz uyarı göndermedi.</td></tr>`);
  const c = st.config;
  const kv = [["İşlemci sıcaklığı", `≥ ${c.cpu_temp_c} °C, ${c.cpu_temp_hold_s} sn boyunca`], ["Ekran kartı sıcaklığı", `≥ ${c.gpu_temp_c} °C`],
    ["Isıdan yavaşlama", `${c.throttle_hold_s} sn sürerse`], ["Pilde yüksek çekiş", `> ${c.batt_draw_w} W, ${Math.round(c.batt_draw_hold_s / 60)} dk boyunca`],
    ["Pil azaldı", `≤ %${c.batt_low_pct}`], ["Beklenmeyen kapanma", "açılışta, kısa adli özetle"],
    ["Tekrar", `aynı uyarı en erken ${c.alert_cooldown_min} dk sonra; saatte en çok ${c.alert_max_per_hour}`],
    ["Bildirimler", c.toasts ? "açık" : "kapalı"]];
  $("#u-esik").innerHTML = kv.map(([k, v]) => `<span class="k">${esc(k)}</span><span>${esc(v)}</span>`).join("");
  $("#u-yol").textContent = (st.db || "").replace(/multimetre\.db$/, "config.json");
  const evs = ev.events.filter((e) => !evFilter || EV_GROUP[e.kind] === evFilter);
  const lv = (k) => ({ shutdown: "critical", unexpected: "critical", appcrash: "neutral", apphang: "neutral", thermal_info: "neutral" }[k] || "serious");
  $("#u-olay").innerHTML = `<tr><th>Zaman</th><th>Olay</th><th>Kaynak</th></tr>` +
    (evs.map((e) => `<tr><td>${esc(full(e.ts))}</td><td>${badge(lv(e.kind), e.summary)}</td><td class="muted">${esc(e.provider)} ${e.event_id}</td></tr>`).join("") ||
      `<tr><td colspan="3" class="muted">Olay yok.</td></tr>`);
}

// ------------------------------------------------------------------ polling
load("simdi");
setInterval(() => {
  if (document.hidden) return;
  if (tab === "simdi") loadNow().catch(() => {});
  else api("/api/now").then(renderHeader).catch(() => {});
}, 5000);
setInterval(() => { if (!document.hidden && tab === "gecmis") loadHistory().catch(() => {}); }, 60000);
