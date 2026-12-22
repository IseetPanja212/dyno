// Dyno window. Inside the app it talks to Python through window.pywebview.api,
// and Python calls dyno.progress / dyno.vram / dyno.finished / dyno.failed while a test runs.
// In a plain browser it runs a simulated test so the screens can be previewed and tested.
'use strict';
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
const COLORS = ['#ff7a3c', '#46c8ff', '#c7f464', '#d58bff'];
const S = { engines: [], gpu: null, mode: 'quick', bench: [], limit: 4, running: false, view: null, tab: 'means', screen: 'test' };

// ---------- browser stand-in
const mock = (() => {
  let timer = null, demo = null;
  const load = async () => demo || (demo = await fetch('demo.json').then((r) => r.json()));
  const n = () => Math.min(4, Math.max(1, +(new URLSearchParams(location.search).get('n') || 2)));
  const engines = [{ name: 'LM Studio', url: 'u1', up: true, models: ['qwen3-14b-instruct', 'gemma-3-12b'] }, { name: 'Ollama', url: 'u2', up: true, models: ['qwen3:14b'] }, { name: 'llama.cpp', url: 'u4', up: true, models: ['qwen3-14b-q4_k_m'] }, { name: 'Magnitude', url: 'u3', up: false, models: [] }];
  const benches = [['LM Studio', 'u1', 'qwen3-14b-instruct'], ['Ollama', 'u2', 'qwen3:14b'], ['llama.cpp', 'u4', 'qwen3-14b-q4_k_m'], ['LM Studio', 'u1', 'gemma-3-12b']];
  return {
    async get_state() { return { engines, gpu: { name: 'RTX 5070 Ti Laptop GPU', total_gb: 12 }, runs: [{ folder: 'x', started: '2026-12-18 22:05', mode: 'Full', engines: ['LM Studio', 'Ollama'] }], mode: 'quick', bench: benches.slice(0, n()).map(([name, url, model]) => ({ name, url, model })), limit: 4, screen: new URLSearchParams(location.search).has('predict') ? 'predict' : 'test', first: new URLSearchParams(location.search).has('first') }; },
    async toured() { return true; },
    async detect() { return engines; },
    async scan() { return { engines, gpu: { name: 'RTX 5070 Ti Laptop GPU', total_gb: 12 } }; },
    async remember() { return true; },
    async start(t) { const d = await load(); let step = 0; const per = 20, total = per * t.length; timer = setInterval(() => { step++; const e = Math.min(t.length - 1, Math.floor(step / per)); dyno.progress(step, total, `${t[e].name}: run ${step % per} of ${per}`, e, 30 + Math.random() * 12); dyno.vram(4 + Math.random() * 1.6); if (step >= total) { clearInterval(timer); dyno.finished(d[t.length]); } }, 80); return { ok: true }; },
    async stop() { clearInterval(timer); dyno.failed('Test stopped. Nothing was saved.'); return true; },
    async open_sample() { return (await load())[n()]; }, async open_run() { return (await load())[2]; }, async past_runs() { return []; },
    async open_report() { return true; }, async reveal() { return true; },
    async screen() { return true; }, async report() { return true; }, async open_hf() { return true; }, async pick_file() { return {}; },
    async predict_setup() { const p = (await load()).predict, i = new URLSearchParams(location.search).get('predict'); return { ...p.setup, ...(i ? { guess: p.guesses[+i - 1] } : {}) }; },
    async predict_file(path) { return { guess: (await load()).predict.guesses.find((g) => g.source.path === path) }; },
    async predict_numbers() { return { guess: (await load()).predict.guesses[0] }; },
    async hf_look(t) { return /\//.test(t) ? { repo: 'Qwen/Qwen3-8B-GGUF', list: [{ file: 'Qwen3-8B-Q4_K_M.gguf', name: 'Qwen3-8B-Q4_K_M', bytes: 5027783488, quant: 'Q4_K_M' }, { file: 'Qwen3-8B-Q8_0.gguf', name: 'Qwen3-8B-Q8_0', bytes: 8709518112, quant: 'Q8_0' }] } : { error: 'Paste a Hugging Face link, or a name like Qwen/Qwen3-8B-GGUF.' }; },
    async predict_hf(repo, file) { return { guess: { ...(await load()).predict.guesses[0], source: { kind: 'hf', repo, file } } }; },
    async set_hw(p) { const d = (await load()).predict; if (p) { Object.assign(d.setup.hw, p); d.setup.changed = [...new Set([...d.setup.changed, ...Object.keys(p)])]; } else d.setup.changed = []; return { ...d.setup, guess: S.guess }; },
    async to_bench() { return { engines, target: { name: 'LM Studio', url: 'u1', model: 'qwen3-14b-instruct' } }; },
  };
})();
// Inside the app (WebView2) this waits for Python. The stand-in is only for looking at the page in an ordinary browser.
const inApp = !!(window.chrome && window.chrome.webview);
const bridge = () => !!(window.pywebview && window.pywebview.api && window.pywebview.api.get_state);
const api = () => (inApp || bridge() ? window.pywebview.api : mock);
function toast(msg) { const t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('show'), 4000); }

// ---------- engines and the bench (up to four models)
const live = () => S.engines.filter((e) => e.up && e.models.length);
function renderEngines() {
  $('engines').innerHTML = S.engines.map((e) => `<div class="eng ${e.up && e.models.length ? 'up' : 'off'}"><i class="tl"></i>${esc(e.name)}<span>${e.up ? (e.models.length ? `${e.models.length} model${e.models.length === 1 ? '' : 's'}` : 'no model') : 'off'}</span></div>`).join('');
  renderBench();
}
function renderBench() {
  const up = live(), lock = S.running ? 'disabled' : '';
  S.bench = S.bench.filter((b) => up.some((e) => e.name === b.name)).slice(0, S.limit);
  $('bench').innerHTML = S.bench.map((b, i) => { const eng = up.find((e) => e.name === b.name);
    return `<div class="slot" style="--c:${COLORS[i]}"><i class="sw"></i>
      <select data-i="${i}" data-f="name" aria-label="Engine ${i + 1}" ${lock}>${up.map((e) => `<option${e.name === b.name ? ' selected' : ''}>${esc(e.name)}</option>`).join('')}</select>
      <button class="x" data-i="${i}" aria-label="Take ${esc(b.name)} off the bench" ${lock}>&times;</button>
      <select data-i="${i}" data-f="model" aria-label="Model ${i + 1}" ${lock}>${eng.models.map((m) => `<option${m === b.model ? ' selected' : ''}>${esc(m)}</option>`).join('')}</select></div>`; }).join('');
  $('bench-n').textContent = S.bench.length ? `${S.bench.length} of ${S.limit}` : '';
  $('add').hidden = !up.length || S.bench.length >= S.limit || S.running;
  $('bench').querySelectorAll('select').forEach((el) => (el.onchange = () => {
    const b = S.bench[+el.dataset.i];
    if (el.dataset.f === 'name') { const e = up.find((x) => x.name === el.value); Object.assign(b, { name: e.name, url: e.url, model: e.models[0] }); }
    else b.model = el.value;
    changed();
  }));
  $('bench').querySelectorAll('.x').forEach((el) => (el.onclick = () => { S.bench.splice(+el.dataset.i, 1); changed(); }));
  $('eng-hint').textContent = !up.length ? 'No engines found. Start LM Studio\'s server or Ollama with a model loaded, then press Look again.'
    : S.bench.length > 1 ? (new Set(S.bench.map((b) => b.model)).size === 1 || S.bench.every((b) => b.model.split(/[:\-]/)[0] === S.bench[0].model.split(/[:\-]/)[0]) ? 'Same model in each engine compares the engines. Different models compares the models.' : 'Different models: you\'re comparing the models, so check answers right as well as speed.')
    : S.bench.length ? 'Add a second engine or model to compare, or test this one on its own.' : 'Add a model to put it on the bench.';
  updateStart();
}
$('add').onclick = () => {
  const up = live(); if (!up.length || S.bench.length >= S.limit) return;
  // the next engine not on the bench yet, otherwise another model in one that is
  const e = up.find((x) => !S.bench.some((b) => b.name === x.name)) || up.find((x) => x.models.some((m) => !S.bench.some((b) => b.name === x.name && b.model === m))) || up[0];
  const m = e.models.find((x) => !S.bench.some((b) => b.name === e.name && b.model === x)) || e.models[0];
  S.bench.push({ name: e.name, url: e.url, model: m }); changed();
};
function changed() { renderBench(); remember(); idle(); }
function chosen() { return S.bench.slice(0, S.limit).map((b) => ({ ...b })); }
function remember() { api().remember(S.mode, S.bench); }
$('ai-report').onclick = () => api().report();
function updateStart() { $('start').disabled = S.running ? false : !chosen().length; $('start').innerHTML = S.running ? 'STOP' : 'START<br>TEST'; }
$('rescan').onclick = async () => { $('eng-hint').textContent = 'Looking for engines...'; S.engines = await api().detect(); renderEngines(); idle(); };
document.querySelectorAll('#mode b').forEach((b) => { const pick = () => { if (S.running) return; S.mode = b.dataset.m; document.querySelectorAll('#mode b').forEach((x) => x.classList.toggle('on', x === b)); remember(); idle(); }; b.onclick = pick; b.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } }; });
function labels(list) { return list.map((g) => (list.filter((x) => x.name === g.name).length > 1 ? `${g.name} (${g.model})` : g.name)); }
function short(list) { return list.map((g) => (list.filter((x) => x.name === g.name).length > 1 ? g.model : g.name)); }
const WAYS = ['', '', '', 'Three-way test', 'Four-way test'];
function heading(list) { return list.length > 2 ? WAYS[list.length] : labels(list).join(' vs '); }

// ---------- gauges
let MAX = 60;
const A0 = -120, A1 = 120;
const ang = (v) => A0 + (A1 - A0) * Math.min(v, MAX) / MAX;
const pt = (a, r) => { const t = (a - 90) * Math.PI / 180; return [200 + r * Math.cos(t), 200 + r * Math.sin(t)]; };
function arc(r, a, b) { const [x1, y1] = pt(a, r), [x2, y2] = pt(b, r); return `M${x1} ${y1}A${r} ${r} 0 ${b - a > 180 ? 1 : 0} 1 ${x2} ${y2}`; }
const L = Math.PI * 178 * (A1 - A0) / 180;
function gauges(list) {
  $('gauges').className = `gauges n${Math.max(1, list.length)}`;
  if (!list.length) { $('gauges').innerHTML = '<div class="none">Add a model on the left to put it on the bench.</div>'; return; }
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
      <div class="read"><b>0.0</b><span>TOK/S</span></div><div class="who"><b style="color:${col}">${esc(g.name)}</b><span>${esc(g.model)}${g.quant ? `, ${esc(g.quant)}` : ''}</span></div></div>`;
  }).map((h) => `<div class="gcell">${h}</div>`).join('');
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
  if (!sizes.length) { ch.innerHTML = ''; $('key').innerHTML = ''; return; }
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
  const nm = labels(engines);
  $('key').innerHTML = engines.map((e, k) => `<span><i style="background:${COLORS[k]}"></i>${esc(nm[k])}</span>`).join('');
}

// ---------- states
function idle() {
  if (S.running || S.view) return;
  const list = chosen(); setMax([]); gauges(list);
  $('title').textContent = list.length ? heading(list) : 'Ready to test';
  $('sub').textContent = list.length ? `${S.mode === 'full' ? 'Full' : 'Quick'} test, the same prompts and 25 checked questions for each.${list.length > 1 ? ' Dyno unloads the other models while it tests each one.' : ''} Close other heavy apps for fair numbers.` : 'Add up to four models on the left, then press Start.';
  panel(null);
}

// ---------- results panel: what it means, and the speed chart
function setTab(t) { S.tab = t; document.querySelectorAll('.chart .tabs button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.t === t))); panel(S.view); }
document.querySelectorAll('.chart .tabs button').forEach((b) => (b.onclick = () => setTab(b.dataset.t)));
const LBL = { Instant: 'ok', Comfortable: 'ok', Good: 'ok', Readable: 'meh', 'Thinks first': 'meh', Mixed: 'meh', Slow: 'bad', Poor: 'bad' };
function panel(v) {
  const has = !!(v && v.engines.length);
  $('ch-empty').hidden = has; $('means').hidden = !has || S.tab !== 'means'; $('ch').toggleAttribute('hidden', !has || S.tab !== 'speed');
  $('key').hidden = S.tab !== 'speed';
  if (!has) { $('means').innerHTML = ''; return; }
  const x = v.explain, es = v.engines.slice(0, 4), idx = Object.fromEntries(labels(es).map((n, k) => [n, k])), sh = short(es);
  const cell = (c) => `<td><b class="lb ${LBL[c.label] || 'na'}">${esc(c.label)}</b>${c.note ? `<span>${esc(c.note)}</span>` : ''}</td>`;
  $('means').innerHTML = `<div class="verdict"><p class="hd">${esc(x.headline)}</p>${(x.fair || []).length ? `<div class="fair"><b>Before you trust this</b>${x.fair.map((l) => `<p>${esc(l)}</p>`).join('')}</div>` : ''}${x.lines.map((l) => `<p>${esc(l)}</p>`).join('')}</div>
    <div class="side2"><table class="tasks"><thead><tr><th></th><th>Chatting</th><th>Long documents</th><th>Code</th></tr></thead><tbody>
      ${x.tasks.map((t) => `<tr><th title="${esc(t.name)}"><i style="background:${COLORS[idx[t.name] ?? 0]}"></i>${esc(sh[idx[t.name]] ?? t.name)}</th>${cell(t.chat)}${cell(t.long)}${cell(t.code)}</tr>`).join('')}</tbody></table>
      <div class="next"><h4>What to try next</h4><ul>${x.next.map((n) => `<li>${esc(n)}</li>`).join('')}</ul><button class="btn" id="to-predict">Check another model</button></div></div>`;
  $('to-predict').onclick = () => setScreen('predict');
}
function show(v) {
  S.view = v;
  const es = v.engines.slice(0, 4);
  setMax(es.map((e) => e.gen_tps)); gauges(es);
  requestAnimationFrame(() => requestAnimationFrame(() => es.forEach((e, k) => setGauge(k, e.gen_tps, true))));
  $('title').textContent = heading(es);
  $('sub').textContent = `${v.mode} test, ${v.started}.${v.folder ? '' : ' Sample run.'}`;
  const nm = short(es);
  $('answers').innerHTML = es.map((e, k) => `<b style="color:${COLORS[k]}">${e.right}</b> of ${e.asked} ${esc(nm[k])}`).join('<br>');
  $('first').innerHTML = es.map((e, k) => `<b style="color:${COLORS[k]}">${e.ttft != null ? e.ttft.toFixed(2) : '-'}</b> s ${esc(nm[k])}`).join('<br>');
  const errs = es.filter((e) => e.errors.length); if (errs.length) toast(`${errs.map((e) => e.name).join(' and ')} had errors during the test. See the full report.`);
  fuel(Math.max(0, ...es.map((e) => e.gpu_peak_gb || 0)) || null);
  chart(es); panel(v);
  $('acts').hidden = !v.folder;
}
$('start').onclick = async () => {
  if (S.running) { api().stop(); $('st-text').textContent = 'Stopping after the current reply...'; return; }
  const t = chosen(); if (!t.length) return;
  S.view = null; S.running = true; renderEngines(); updateStart();
  setMax([]); gauges(t); chart([]); panel(null); $('ch-empty').hidden = true; $('acts').hidden = true;
  $('answers').textContent = 'Counting after the test'; $('first').textContent = 'Measuring';
  $('title').textContent = heading(t); $('sub').textContent = 'Testing. Leave the computer alone for fair numbers.';
  $('status').hidden = false; $('st-text').textContent = 'Starting'; $('st-bar').style.width = '0%';
  const r = await api().start(t, S.mode); if (r.error) { dyno.failed(r.error); }
};
$('stop').onclick = () => $('start').click();
$('sample').onclick = async () => show(await api().open_sample());
$('report').onclick = () => S.view && api().open_report(S.view.folder);
$('folder').onclick = () => S.view && api().reveal(S.view.folder);

window.dyno = {
  progress(step, total, text, engine, tps) {
    // time left, once enough steps are done to judge by
    if (!step) S.t0 = Date.now();
    const left = step >= 3 && step < total ? ((Date.now() - S.t0) / step) * (total - step) / 1000 : 0;
    $('st-text').textContent = text + (left > 90 ? `. About ${Math.round(left / 60)} minutes left` : left > 5 ? `. About ${Math.max(5, Math.round(left / 5) * 5)} seconds left` : ''); $('st-bar').style.width = `${Math.round(100 * step / Math.max(1, total))}%`;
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
  S.mode = st.mode || 'quick'; S.limit = st.limit || 4; setScreen(st.screen || 'test', false);
  document.querySelectorAll('#mode b').forEach((x) => x.classList.toggle('on', x.dataset.m === S.mode));
  renderEngines(); fuel(null); idle(); loadRuns(st.runs); chart([]); panel(null);
  if (st.first) { Intro.play(() => Tour.welcome()); api().toured(); }
  $('eng-hint').textContent = 'Looking for engines...'; $('gpu').innerHTML = '<b>Checking your graphics card</b>'; $('fuel-t').textContent = '';
  // looking for engines and the graphics card can take a few seconds, so the window doesn't wait for it
  api().scan().then((r) => {
    S.engines = r.engines; S.gpu = r.gpu;
    S.bench = Array.isArray(st.bench) ? st.bench : [];
    if (!S.bench.length) S.bench = S.engines.filter((e) => e.up && e.models.length).slice(0, S.limit).map((e) => ({ name: e.name, url: e.url, model: e.models[0] }));
    $('gpu').innerHTML = S.gpu ? `<b>${esc(S.gpu.name)}</b>${S.gpu.total_gb} GB graphics memory` : '<b>No NVIDIA graphics card found</b>Speed tests still work. Memory use is shown for NVIDIA cards.';
    renderEngines(); if (!S.view) { fuel(null); idle(); }
  }).catch((e) => { $('eng-hint').textContent = `Couldn't look for engines: ${e.message || e}. Press Look again.`; });
  if (new URLSearchParams(location.search).has('sample')) $('sample').click();
}
// Start once Python's side is really there, however long that takes, and try again if the first call fails
(function boot() {
  if ((inApp && !bridge()) || typeof setScreen !== 'function' || typeof Tour === 'undefined') { setTimeout(boot, 20); return; } // the other scripts load after this file
  start().then(() => { window.appReady = true; window.appReadyAt = Date.now(); }).catch((e) => { console.error(e); start.done = false; setTimeout(boot, 500); });
})();
