// Dyno window. Inside the app it talks to Python through window.pywebview.api,
// and Python calls dyno.progress / dyno.vram / dyno.finished / dyno.failed while a test runs.
// In a plain browser it runs a simulated test so the screens can be previewed and tested.
'use strict';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const COLORS = ['#ff7a3c', '#46c8ff', '#c7f464'];
const S = { engines: [], gpu: null, mode: 'quick', picks: {}, running: false, view: null, live: [] };

// ---------- browser stand-in
const mock = (() => {
  const sample = { started: '2026-12-21 19:42', mode: 'Full', folder: '', engines: [
    { name: 'LM Studio', model: 'qwen3-14b-instruct', gen_tps: 41.2, ttft: 0.38, right: 21, asked: 25, gpu_peak_gb: 5.6, errors: [], by_size: [{ size: 'Short question', gen_tps: 41.8, ttft: 0.38 }, { size: 'Medium summary', gen_tps: 41.2, ttft: 0.51 }, { size: 'Long document', gen_tps: 39.9, ttft: 0.72 }] },
    { name: 'Ollama', model: 'qwen3:14b', gen_tps: 35.7, ttft: 0.52, right: 21, asked: 25, gpu_peak_gb: 5.6, errors: [], by_size: [{ size: 'Short question', gen_tps: 36.2, ttft: 0.52 }, { size: 'Medium summary', gen_tps: 35.7, ttft: 0.7 }, { size: 'Long document', gen_tps: 34.6, ttft: 0.99 }] }] };
  let timer = null;
  return {
    async get_state() { return { engines: [{ name: 'LM Studio', url: 'u1', up: true, models: ['qwen3-14b-instruct', 'gemma-3-12b'] }, { name: 'Ollama', url: 'u2', up: true, models: ['qwen3:14b'] }, { name: 'Magnitude', url: 'u3', up: false, models: [] }, { name: 'llama.cpp', url: 'u4', up: false, models: [] }], gpu: { name: 'RTX 5070 Ti Laptop GPU', total_gb: 12 }, runs: [{ folder: 'x', started: '2026-12-18 22:05', mode: 'Full', engines: ['LM Studio', 'Ollama'] }], mode: 'quick', picks: {} }; },
    async detect() { return (await this.get_state()).engines; },
    async remember() { return true; },
    async start(t) { let step = 0; const total = 40; timer = setInterval(() => { step++; const e = step < 20 ? 0 : 1; dyno.progress(step, total, `${t[e].name}: run ${step % 20} of 20`, e, 30 + Math.random() * 12); dyno.vram(4 + Math.random() * 1.6); if (step >= total) { clearInterval(timer); dyno.finished(sample); } }, 120); return { ok: true }; },
    async stop() { clearInterval(timer); dyno.failed('Test stopped. Nothing was saved.'); return true; },
    async open_sample() { return sample; }, async open_run() { return sample; }, async past_runs() { return []; }, async open_report() { return true; }, async reveal() { return true; },
  };
})();
const api = () => (window.pywebview && window.pywebview.api) || mock;
function toast(msg) { const t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('show'), 4000); }

// ---------- engines
function renderEngines() {
  $('engines').innerHTML = S.engines.map((e, i) => e.up && e.models.length ? `<div class="eng up"><label><input type="checkbox" data-i="${i}" ${S.picks[e.name] !== undefined || !Object.keys(S.picks).length ? 'checked' : ''} ${S.running ? 'disabled' : ''}><i class="tl"></i>${esc(e.name)}</label><span>${e.models.length} model${e.models.length === 1 ? '' : 's'}</span>
    <select data-i="${i}" aria-label="Model for ${esc(e.name)}" ${S.running ? 'disabled' : ''}>${e.models.map((m) => `<option${S.picks[e.name] === m ? ' selected' : ''}>${esc(m)}</option>`).join('')}</select></div>`
    : `<div class="eng off"><i class="tl"></i>${esc(e.name)}<span>${e.up ? 'no model' : 'off'}</span></div>`).join('');
  const up = S.engines.filter((e) => e.up && e.models.length).length;
  $('eng-hint').textContent = up ? (up > 1 ? 'Load the same model in each engine for a fair comparison.' : 'Start a second engine to compare, or test this one on its own.') : 'No engines found. Start LM Studio\'s server or Ollama with a model loaded, then press Look again.';
  $('engines').querySelectorAll('input,select').forEach((el) => (el.onchange = () => { remember(); idle(); }));
  updateStart();
}
function chosen() {
  return [...$('engines').querySelectorAll('input:checked')].slice(0, 3).map((cb) => { const e = S.engines[+cb.dataset.i]; return { name: e.name, url: e.url, model: $('engines').querySelector(`select[data-i="${cb.dataset.i}"]`).value }; });
}
function remember() { const p = {}; chosen().forEach((t) => (p[t.name] = t.model)); S.picks = p; api().remember(S.mode, p); }
function updateStart() { $('start').disabled = S.running ? false : !chosen().length; $('start').innerHTML = S.running ? 'STOP' : 'START<br>TEST'; }
$('rescan').onclick = async () => { $('eng-hint').textContent = 'Looking for engines...'; S.engines = await api().detect(); renderEngines(); idle(); };
document.querySelectorAll('#mode b').forEach((b) => { const pick = () => { if (S.running) return; S.mode = b.dataset.m; document.querySelectorAll('#mode b').forEach((x) => x.classList.toggle('on', x === b)); remember(); }; b.onclick = pick; b.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } }; });

// ---------- gauges
let MAX = 60;
const A0 = -120, A1 = 120;
const ang = (v) => A0 + (A1 - A0) * Math.min(v, MAX) / MAX;
const pt = (a, r) => { const t = (a - 90) * Math.PI / 180; return [200 + r * Math.cos(t), 200 + r * Math.sin(t)]; };
function arc(r, a, b) { const [x1, y1] = pt(a, r), [x2, y2] = pt(b, r); return `M${x1} ${y1}A${r} ${r} 0 ${b - a > 180 ? 1 : 0} 1 ${x2} ${y2}`; }
const L = Math.PI * 178 * (A1 - A0) / 180;
function gauges(list) {
  if (!list.length) { $('gauges').innerHTML = '<div class="none">Pick an engine on the left to put it on the bench.</div>'; return; }
  const step = MAX <= 60 ? 10 : MAX <= 120 ? 20 : 50;
  $('gauges').innerHTML = list.map((g, k) => {
    let t = '';
    for (let v = 0; v <= MAX; v += step / 4) {
      const big = v % step === 0, [x1, y1] = pt(ang(v), big ? 150 : 156), [x2, y2] = pt(ang(v), 166), red = v >= MAX * 0.85;
      t += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${red ? '#ff3b30' : '#f1ede3'}" stroke-width="${big ? 3 : 1.4}" opacity="${big ? 1 : .55}"/>`;
      if (big) { const [x, y] = pt(ang(v), 130); t += `<text x="${x}" y="${y + 6}" text-anchor="middle" fill="#f1ede3" font-family="Barlow" font-weight="600" font-size="17">${v}</text>`; }
    }
    const col = COLORS[k];
    return `<div class="gauge" data-k="${k}"><svg viewBox="0 0 400 340"><defs><radialGradient id="f${k}" cx="50%" cy="45%"><stop offset="0" stop-color="#1a1d22"/><stop offset="1" stop-color="#0d0f12"/></radialGradient></defs>
      <circle cx="200" cy="200" r="190" fill="#16181d"/><circle cx="200" cy="200" r="182" fill="url(#f${k})" stroke="#262a31"/>
      <path d="${arc(178, A0, A1)}" fill="none" stroke="#1f2228" stroke-width="7" stroke-linecap="round"/>
      <path class="fill" d="${arc(178, A0, A1)}" fill="none" stroke="${col}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${L}" stroke-dashoffset="${L}" style="filter:drop-shadow(0 0 6px ${col})"/>
      <path d="${arc(161, ang(MAX * 0.85), A1)}" fill="none" stroke="#ff3b30" stroke-width="10" opacity=".25"/>${t}
      <g class="needle" style="transform:rotate(${A0}deg)"><path d="M196.5 112 L200 48 L203.5 112 Z" fill="#ff3b30" style="filter:drop-shadow(0 0 4px rgba(255,59,48,.8))"/></g></svg>
      <div class="read"><b>0.0</b><span>TOK/S</span></div><div class="who"><b style="color:${col}">${esc(g.name)}</b><span>${esc(g.model)}</span></div></div>`;
  }).join('');
}
function setGauge(k, v, count) {
  const g = document.querySelector(`.gauge[data-k="${k}"]`); if (!g || v == null) return;
  g.querySelector('.needle').style.transform = `rotate(${ang(v)}deg)`;
  g.querySelector('.fill').style.strokeDashoffset = L * (1 - Math.min(v, MAX) / MAX);
  const b = g.querySelector('.read b');
  if (!count || still) { b.textContent = v.toFixed(1); return; }
  const t0 = performance.now(), go = (n) => { const k2 = Math.min(1, (n - t0) / 1800), e = 1 - Math.pow(1 - k2, 3); b.textContent = (v * e).toFixed(1); if (k2 < 1) requestAnimationFrame(go); };
  requestAnimationFrame(go);
}
function setMax(values) { const m = Math.max(0, ...values.filter((x) => x != null)); MAX = m <= 48 ? 60 : Math.ceil(m * 1.25 / 20) * 20; }

// ---------- memory gauge
function fuel(gb) {
  const total = (S.gpu && S.gpu.total_gb) || 16, n = 16, on = gb == null ? 0 : Math.round(n * Math.min(gb, total) / total);
  $('fuel').innerHTML = Array.from({ length: n }, (_, i) => `<i class="${i < on ? 'f' : ''}"></i>`).join('');
  $('fuel-t').textContent = gb == null ? (S.gpu ? `${total} GB card` : 'No NVIDIA card found') : `${gb.toFixed(1)} of ${total} GB`;
}

// ---------- chart
function chart(engines) {
  const ch = $('ch'), sizes = engines[0] ? engines[0].by_size.map((s) => s.size) : [];
  if (!sizes.length) { ch.innerHTML = ''; $('ch-empty').hidden = false; $('key').innerHTML = ''; return; }
  $('ch-empty').hidden = true;
  const vals = engines.flatMap((e) => e.by_size.map((s) => s.gen_tps)).filter((x) => x != null);
  const lo = Math.max(0, Math.floor(Math.min(...vals) * 0.8 / 5) * 5), hi = Math.ceil(Math.max(...vals) * 1.1 / 5) * 5 || 10;
  const xs = sizes.map((_, i) => sizes.length === 1 ? 450 : 60 + i * (780 / (sizes.length - 1)));
  const y = (v) => 190 - (v - lo) / (hi - lo) * 170;
  const curve = (d) => d.map((v, i) => (i ? 'L' : 'M') + `${xs[i]} ${y(v)}`).join(' ');
  const step = Math.max(5, Math.round((hi - lo) / 6 / 5) * 5);
  let g = ''; for (let v = lo; v <= hi; v += step) g += `<line x1="40" x2="880" y1="${y(v)}" y2="${y(v)}" stroke="rgba(255,255,255,.06)"/><text x="30" y="${y(v) + 4}" fill="#7f858f" font-size="11" text-anchor="end" font-family="Public">${v}</text>`;
  sizes.forEach((l, i) => { g += `<line x1="${xs[i]}" x2="${xs[i]}" y1="10" y2="190" stroke="rgba(255,255,255,.05)"/><text x="${xs[i]}" y="205" fill="#7f858f" font-size="11" text-anchor="${i === 0 ? 'start' : i === sizes.length - 1 ? 'end' : 'middle'}" font-family="Public">${esc(l)}</text>`; });
  const lines = engines.map((e, k) => { const d = e.by_size.map((s) => s.gen_tps ?? 0), c = COLORS[k];
    return `<path class="${still ? '' : 'draw'}" d="${curve(d)}" fill="none" stroke="${c}" stroke-width="3" style="filter:drop-shadow(0 0 5px ${c}88)"/>` +
      d.map((v, i) => `<circle cx="${xs[i]}" cy="${y(v)}" r="4.5" fill="${c}"/><text x="${xs[i] + (i === d.length - 1 && d.length > 1 ? -8 : 8)}" y="${y(v) - 9}" fill="${c}" font-size="13" font-family="Barlow" font-weight="600" text-anchor="${i === d.length - 1 && d.length > 1 ? 'end' : 'start'}">${v.toFixed(1)}</text>`).join(''); }).join('');
  ch.innerHTML = g + lines;
  if (still) ch.querySelectorAll('path').forEach((p) => p.classList.add('draw'));
  $('key').innerHTML = engines.map((e, k) => `<span><i style="background:${COLORS[k]}"></i>${esc(e.name)}</span>`).join('');
}

// ---------- states
function idle() {
  if (S.running || S.view) return;
  const list = chosen(); setMax([]); gauges(list);
  $('title').textContent = list.length > 1 ? list.map((t) => t.name).join(' vs ') : list.length ? list[0].name : 'Ready to test';
  $('sub').textContent = list.length ? `${S.mode === 'full' ? 'Full' : 'Quick'} test, the same prompts and 25 checked questions for each engine. Close other heavy apps for fair numbers.` : 'Pick the engines on the left, load the same model in each, then press Start.';
}
function show(v) {
  S.view = v;
  const es = v.engines.slice(0, 3);
  setMax(es.map((e) => e.gen_tps)); gauges(es);
  requestAnimationFrame(() => requestAnimationFrame(() => es.forEach((e, k) => setGauge(k, e.gen_tps, true))));
  const best = [...es].sort((a, b) => (b.gen_tps || 0) - (a.gen_tps || 0));
  $('title').textContent = es.map((e) => e.name).join(' vs ');
  let sub = `${v.mode} test, ${v.started}.`;
  if (es.length > 1 && best[0].gen_tps && best[1].gen_tps) sub += ` ${best[0].name} wrote ${Math.round((best[0].gen_tps / best[1].gen_tps - 1) * 100)}% faster than ${best[1].name}.`;
  const rights = es.map((e) => e.right); if (es.length > 1 && rights.every((r) => r === rights[0])) sub += ` Both got ${rights[0]} of ${es[0].asked} answers right.`;
  if (!v.folder) sub += ' Sample run.';
  $('sub').textContent = sub;
  $('answers').innerHTML = es.map((e, k) => `<b style="color:${COLORS[k]}">${e.right}</b> of ${e.asked} ${esc(e.name)}`).join('<br>');
  $('first').innerHTML = es.map((e, k) => `<b style="color:${COLORS[k]}">${e.ttft != null ? e.ttft.toFixed(2) : '-'}</b> s ${esc(e.name)}`).join('<br>');
  const errs = es.filter((e) => e.errors.length); if (errs.length) toast(`${errs.map((e) => e.name).join(' and ')} had errors during the test. See the full report.`);
  fuel(es[0] && es[0].gpu_peak_gb);
  chart(es);
  $('acts').hidden = !v.folder;
}
$('start').onclick = async () => {
  if (S.running) { api().stop(); $('st-text').textContent = 'Stopping after the current reply...'; return; }
  const t = chosen(); if (!t.length) return;
  S.view = null; S.running = true; renderEngines(); updateStart();
  setMax([]); gauges(t); chart([]); $('ch-empty').hidden = true; $('acts').hidden = true;
  $('answers').textContent = 'Counting after the test'; $('first').textContent = 'Measuring';
  $('title').textContent = t.map((x) => x.name).join(' vs '); $('sub').textContent = 'Testing. Leave the computer alone for fair numbers.';
  $('status').hidden = false; $('st-text').textContent = 'Starting'; $('st-bar').style.width = '0%';
  const r = await api().start(t, S.mode); if (r.error) { dyno.failed(r.error); }
};
$('stop').onclick = () => $('start').click();
$('sample').onclick = async () => show(await api().open_sample());
$('report').onclick = () => S.view && api().open_report(S.view.folder);
$('folder').onclick = () => S.view && api().reveal(S.view.folder);

window.dyno = {
  progress(step, total, text, engine, tps) {
    $('st-text').textContent = text; $('st-bar').style.width = `${Math.round(100 * step / Math.max(1, total))}%`;
    if (tps) { if (tps > MAX * 0.95) { setMax([tps]); gauges(chosen()); } setGauge(engine, tps, false); }
  },
  vram(gb) { fuel(gb); },
  finished(v) { S.running = false; $('status').hidden = true; renderEngines(); updateStart(); show(v); loadRuns(); },
  failed(msg) { S.running = false; $('status').hidden = true; renderEngines(); updateStart(); S.view = null; idle(); toast(msg); },
};

// ---------- past runs
async function loadRuns(list) {
  const runs = list || await api().past_runs();
  $('runs').innerHTML = runs.length ? runs.map((r, i) => `<div class="run" tabindex="0" data-i="${i}">${esc(r.started.slice(5).replace('-', '/'))}<span>${esc(r.mode)}, ${r.engines.length} engine${r.engines.length === 1 ? '' : 's'}</span></div>`).join('') : '<p class="hint">Finished tests are saved in Documents\\Dyno and show up here.</p>';
  $('runs').querySelectorAll('.run').forEach((el) => { const open = async () => { if (S.running) return; const v = await api().open_run(runs[+el.dataset.i].folder); if (v.error) toast(v.error); else { document.querySelectorAll('.run').forEach((x) => x.classList.toggle('on', x === el)); show(v); } }; el.onclick = open; el.onkeydown = (e) => { if (e.key === 'Enter') open(); }; });
}

// ---------- start
async function start() {
  if (start.done) return; start.done = true;
  const st = await api().get_state();
  S.engines = st.engines; S.gpu = st.gpu; S.mode = st.mode || 'quick'; S.picks = st.picks || {};
  document.querySelectorAll('#mode b').forEach((x) => x.classList.toggle('on', x.dataset.m === S.mode));
  $('gpu').innerHTML = st.gpu ? `<b>${esc(st.gpu.name)}</b>${st.gpu.total_gb} GB graphics memory` : '<b>No NVIDIA graphics card found</b>Speed tests still work. Memory use is shown for NVIDIA cards.';
  renderEngines(); fuel(null); idle(); loadRuns(st.runs); chart([]);
  if (new URLSearchParams(location.search).has('sample')) $('sample').click();
}
if (window.pywebview) start(); else { addEventListener('pywebviewready', start); setTimeout(() => { if (!window.pywebview) start(); }, 400); }
