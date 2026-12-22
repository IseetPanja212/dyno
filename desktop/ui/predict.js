// The Predict screen: will a model run on this computer, and how fast, before testing or downloading it.
'use strict';
const P = { setup: null, tab: 'ways', busy: 0 };
S.guess = null;
const GB = 1024 ** 3;
const gbs = (b) => `${(b / GB).toFixed(b >= 100 * GB ? 0 : 1)} GB`;
const num = (x) => (x < 10 ? x.toFixed(1) : String(Math.round(x)));
const rate = (t) => (t ? `${num(t[0])} to ${num(t[1])}` : '');
const middle = (t) => Math.sqrt(t[0] * t[1]);

function setScreen(name, save = true) {
  S.screen = name === 'predict' ? 'predict' : 'test';
  document.querySelectorAll('.screens button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.s === S.screen)));
  $('test').hidden = $('side-test').hidden = S.screen !== 'test';
  $('predict').hidden = $('side-predict').hidden = S.screen !== 'predict';
  if (save) api().screen(S.screen);
  if (S.screen === 'predict') { drawGuess(); setup(); }
}
document.querySelectorAll('.screens button').forEach((b) => (b.onclick = () => setScreen(b.dataset.s)));

// ---------- asking Python. The newest question wins if several overlap.
async function ask(call, waiting) {
  const me = ++P.busy;
  if (waiting) { $('p-sub').textContent = waiting; $('p-answer').classList.add('wait'); }
  let r;
  try { r = await call(); } catch (e) { r = { error: `Something went wrong: ${e.message || e}` }; }
  if (me !== P.busy) return null;
  $('p-answer').classList.remove('wait');
  if (r.error) { toast(r.error); heading2(); return r; }
  if (r.hw) { P.setup = { ...P.setup, ...r }; }
  if (r.guess) S.guess = r.guess;
  drawGuess(); drawFiles();
  return r;
}
async function setup() {
  if (!P.setup) $('files').innerHTML = '<p class="hint">Looking for model files...</p>';
  const r = await api().predict_setup().catch((e) => ({ error: e.message || String(e) }));
  if (r.error) { $('files').innerHTML = `<p class="hint">${esc(r.error)}</p>`; return; }
  P.setup = r; if (r.guess) S.guess = r.guess;
  if (!$('n-bits').options.length) $('n-bits').innerHTML = r.options.quants.map(([n, b]) => `<option value="${b}"${n === 'Q4_K_M' ? ' selected' : ''}>${esc(n)}</option>`).join('');
  drawFiles(); drawGuess();
}

// ---------- left side
function light(bytes) {
  const h = P.setup.hw, card = Math.max(0, h.vramGB - h.vramReserveGB) * GB, ram = Math.max(0, h.ramGB - h.ramReserveGB) * GB;
  return bytes * 1.08 < card ? ['ok', 'Fits on the graphics card'] : bytes < card + ram ? ['meh', 'Runs partly on the processor'] : ['bad', 'Bigger than your memory'];
}
function rows(list, on, tag) {
  return list.map((f, i) => { const [c, t] = light(f.bytes);
    return `<button class="mod${on(f) ? ' on' : ''}" ${tag}="${i}" title="${esc(f.name)}. ${t}."><i class="${c}"></i><b>${esc(f.name)}</b><span>${gbs(f.bytes)}</span></button>`; }).join('');
}
function drawFiles() {
  const list = P.setup.files || [], src = (S.guess && S.guess.source) || {};
  $('files').innerHTML = list.length ? rows(list, (f) => f.path === src.path, 'data-f') : '<p class="hint">No models found in the LM Studio or Ollama folders. Use "Choose a file" if yours are somewhere else.</p>';
  $('files').querySelectorAll('button').forEach((b) => (b.onclick = () => ask(() => api().predict_file(list[+b.dataset.f].path), 'Reading the file...')));
}
$('pick').onclick = () => ask(() => api().pick_file());
$('hf').onsubmit = async (e) => {
  e.preventDefault(); const text = $('hf-in').value.trim(); if (!text) { $('hf-in').focus(); return; }
  $('hf-go').disabled = true; $('hf-go').textContent = 'Checking'; $('hf-list').innerHTML = '';
  const r = await ask(() => api().hf_look(text), 'Asking Hugging Face...');
  $('hf-go').disabled = false; $('hf-go').textContent = 'Check';
  if (!r || !r.list) return;
  heading2();
  $('hf-list').innerHTML = `<p class="hint">Pick a version of ${esc(r.repo)}</p>` + rows(r.list.map((f) => ({ ...f, name: f.quant || f.name })), () => false, 'data-h');
  $('hf-list').querySelectorAll('button').forEach((b) => (b.onclick = () => {
    $('hf-list').querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b));
    ask(() => api().predict_hf(r.repo, r.list[+b.dataset.h].file), 'Reading the start of the file on Hugging Face...');
  }));
};
$('nums').onsubmit = (e) => { e.preventDefault(); ask(() => api().predict_numbers($('n-total').value, $('n-active').value, $('n-bits').value)); };

// ---------- the dial, with the guess as a lit band
function heading2() {
  const g = S.guess; if (!g) { $('p-title').textContent = 'Will it run?'; $('p-sub').textContent = 'Pick a model on the left to see if it fits this computer and how fast it would be.'; return; }
  const m = g.model;
  $('p-title').textContent = m.name; $('p-title').title = m.name;
  $('p-sub').textContent = [m.params && !m.manual ? `${(m.params / 1e9).toFixed(m.params > 1e10 ? 0 : 1)} billion parameters` : '', m.quant, gbs(m.weightBytes), m.moe ? 'mixture of experts, so only part of it is used for each word' : ''].filter(Boolean).join(', ') + '.';
}
function dial(t) {
  const kept = MAX; setMax(t ? [t[1]] : []);
  const step = MAX <= 60 ? 10 : MAX <= 120 ? 20 : MAX <= 300 ? 50 : 100; let marks = '';
  for (let v = 0; v <= MAX + 0.01; v += step / 4) {
    const big = v % step === 0, [x1, y1] = pt(ang(v), big ? 150 : 156), [x2, y2] = pt(ang(v), 166);
    marks += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#f1ede3" stroke-width="${big ? 3 : 1.4}" opacity="${big ? 1 : .55}"/>`;
    if (big) { const [x, y] = pt(ang(v), 130); marks += `<text x="${x}" y="${y + 6}" text-anchor="middle" fill="#f1ede3" font-family="Barlow" font-weight="600" font-size="17">${v}</text>`; }
  }
  const a = t ? ang(t[0]) : 0, b = t ? Math.max(ang(t[1]), a + 3) : 0;
  $('p-gauge').innerHTML = `<div class="gcell"><div class="gauge"><svg viewBox="0 0 400 340" role="img" aria-label="${t ? `About ${rate(t)} tokens a second` : 'No speed yet'}">
    <circle cx="200" cy="200" r="190" fill="#16181d"/><circle cx="200" cy="200" r="182" fill="#121418" stroke="#262a31"/>
    <path d="${arc(178, A0, A1)}" fill="none" stroke="#1f2228" stroke-width="7" stroke-linecap="round"/>
    ${t ? `<path class="band" d="${arc(172, a, b)}" fill="none" stroke="#ff7a3c" stroke-width="20" opacity=".9"/>` : ''}${marks}
    <g class="needle" style="transform:rotate(${t ? ang(middle(t)) : A0}deg)"><path d="M196.5 112 L200 48 L203.5 112 Z" fill="#ff3b30"/></g></svg>
    <div class="read"><b>${t ? num(middle(t)) : '0.0'}</b><span>TOK/S</span></div><div class="who"><b>${t ? `Likely ${rate(t)}` : 'No model picked'}</b></div></div></div>`;
  MAX = kept;
}
function tank(title, used, room, words) {
  const n = 16, over = used > room * 1.0001, on = room > 0 ? Math.min(n, Math.ceil(n * used / room - 0.001)) : 0;
  return `<div class="box"><h3>${title}</h3><div class="fuel${over ? ' over' : ''}">${Array.from({ length: n }, (_, i) => `<i class="${i < on ? 'f' : ''}"></i>`).join('')}</div><div><span>${words}</span></div></div>`;
}
function drawGuess() {
  const g = S.guess; heading2();
  const w = g && g.ways.find((x) => x.key === g.best);
  dial(w && w.tps);
  $('p-test').disabled = !g || g.source.kind !== 'file'; $('p-hf').hidden = !g || g.source.kind !== 'hf';
  if (!g) {
    $('p-answer').innerHTML = '<p class="big">Find out before you download.</p><p>Paste a Hugging Face link and Dyno reads the first few megabytes of the file, enough to tell if the model fits and how fast it should write.</p><p>After each test, it compares the result with its guess and gets better at guessing for this computer.</p>';
    $('p-mem').innerHTML = '';
  } else {
    const t = g.words;
    $('p-answer').innerHTML = `<p class="big ${t.answer}">${esc(t.headline)}</p><p>${esc(t.line)}</p>${t.tips.length ? `<ul>${t.tips.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}`;
    const need = g.model.weightBytes + g.kv, on = w ? w.place : { vram: 0, ram: 0, ssd: 0 };
    $('p-mem').innerHTML = (g.room.vram ? tank('Graphics memory', w ? on.vram : need, g.room.vram, `${gbs(w ? on.vram : need)} of ${gbs(g.room.vram)} free`) : '')
      + tank('Ordinary memory', on.ram, g.room.ram, on.ram ? `${gbs(on.ram)} of ${gbs(g.room.ram)} free` : `None needed of ${gbs(g.room.ram)}`)
      + `<div class="box"><h3>Context</h3><div class="vs"><b>${g.ctx.toLocaleString()}</b> tokens, ${gbs(g.kv)}</div></div>`;
  }
  drawPanel();
}
$('p-hf').onclick = () => api().open_hf(S.guess.source.repo, S.guess.source.file);
$('p-test').onclick = async () => {
  if (S.running) { toast('A test is already running.'); setScreen('test'); return; }
  $('p-test').disabled = true; const r = await api().to_bench(); $('p-test').disabled = false;
  if (r.error) { toast(r.error); return; }
  S.engines = r.engines; S.bench = [r.target]; S.view = null; setScreen('test'); renderEngines(); remember(); idle();
  toast(`${r.target.model} is on the bench. Press Start to test it.`);
};

// ---------- the panel underneath
document.querySelectorAll('#p-tabs button').forEach((b) => (b.onclick = () => { P.tab = b.dataset.t; drawPanel(); }));
function mark(t) { document.querySelectorAll('#p-tabs button').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.t === t))); }
const NAMES = { gpu: 'All on the graphics card', layers: 'Split between card and processor', cpu: 'On the processor', cpumoe: 'Rarely used parts on the processor', stream: 'Streamed in pieces' };
function drawPanel() {
  const box = $('p-panel'), g = S.guess, s = P.setup;
  if (P.tab === 'pc' || (P.tab === 'ways' && !g)) { mark(g ? P.tab : 'pc'); return drawComputer(box, s); }
  mark(P.tab);
  if (P.tab === 'learn') return drawLearning(box, s);
  if (!g) { box.innerHTML = '<p class="hint">Pick a model on the left first.</p>'; return; }
  if (P.tab === 'ways') {
    box.innerHTML = `<table class="tasks wide"><thead><tr><th>How it's loaded</th><th>Tokens a second</th><th>Where the model sits</th><th>Works with</th></tr></thead><tbody>${g.ways.filter((w) => !(w.key === 'layers' && g.best === 'gpu')).map((w) => {
      const all = w.place.vram + w.place.ram + w.place.ssd || 1, p = [['v', w.place.vram, 'graphics'], ['r', w.place.ram, 'memory'], ['s', w.place.ssd, 'SSD']].filter((x) => x[1] > 0);
      return `<tr class="${w.key === g.best ? 'pick' : ''}"><th>${NAMES[w.key]}</th><td>${w.tps ? `<b class="lb">${rate(w.tps)}</b>` : '<b class="lb na">Doesn\'t fit</b>'}</td>
        <td>${w.tps ? `<div class="where">${p.map(([c, b]) => `<i class="${c}" style="width:${(100 * b / all).toFixed(1)}%"></i>`).join('')}</div><span>${p.map(([, b, n]) => `${gbs(b)} ${n}`).join(', ')}</span>` : `<span>${esc(w.note)}</span>`}</td><td><span>${esc(w.engines)}</span></td></tr>`; }).join('')}</tbody></table>`;
    return;
  }
  const cur = g.model.bitsPerWeight;
  const near = g.sizes.reduce((a, b) => (Math.abs(b.bpw - cur) < Math.abs(a.bpw - cur) ? b : a));
  box.innerHTML = `<p class="hint">The same model saved at other sizes. Smaller runs faster but answers get worse, noticeably so below about 3 bits.</p>
    <table class="tasks wide"><thead><tr><th>Version</th><th>Size</th><th>Tokens a second</th><th>How it would run</th></tr></thead><tbody>${g.sizes.map((q) => `<tr class="${q === near ? 'pick' : ''}"><th>${esc(q.name)}${q === near ? (g.model.manual || Math.abs(q.bpw - cur) < 0.15 ? ', this one' : ', closest to this one') : ''}</th><td>${gbs(q.bytes)}</td>
      <td><b class="lb ${q.way === 'gpu' ? 'ok' : q.tps && q.ok !== 'ssd' ? 'meh' : 'bad'}">${q.tps ? rate(q.tps) : "Won't run"}</b></td><td><span>${q.way ? NAMES[q.way] + (q.ok === 'ssd' ? ', part of it on the SSD' : '') : 'Too big for this computer'}</span></td></tr>`).join('')}</tbody></table>`;
}
function drawComputer(box, s) {
  if (!s) { box.innerHTML = '<p class="hint">Checking this computer...</p>'; return; }
  const h = s.hw, o = s.options, mine = new Set(s.changed);
  const from = (...k) => (k.some((x) => mine.has(x)) ? 'You changed this' : k.every((x) => x in (s.found || {})) ? 'Found on this computer' : 'Not found, so this is a typical value');
  const pick = (id, list, on, other) => `<select id="${id}" aria-label="${other}">${list.map((x, i) => `<option value="${i}"${on(x) ? ' selected' : ''}>${esc(x[0])}</option>`).join('')}${list.some(on) ? '' : '<option value="" selected>Other</option>'}</select>`;
  const field = (id, label, unit, val) => `<label class="num"><input id="${id}" type="number" step="any" min="0" value="${+(+val).toFixed(2)}" aria-label="${label}">${unit}</label>`;
  const cards = o.gpus.filter((x) => x[1] !== null);
  box.innerHTML = `<div class="pc">
    <div><h4>Graphics card</h4>${pick('h-gpu', cards, (x) => Math.abs(x[1] - h.vramGB) < 0.6 && x[2] === h.gpuBW && (!s.gpu || mine.has('vramGB') || mine.has('gpuBW') || x[0].startsWith(s.gpu.name.replace(' GPU', ''))), 'Graphics card')}<div class="two">${field('h-vramGB', 'Graphics memory', 'GB', h.vramGB)}${field('h-gpuBW', 'Graphics memory speed', 'GB/s', h.gpuBW)}</div><span>${s.gpu && !mine.has('vramGB') && !mine.has('gpuBW') ? `${esc(s.gpu.name)}. ` : ''}${from('vramGB', 'gpuBW')}</span></div>
    <div><h4>Memory</h4>${pick('h-ram', o.rams, (x) => Math.abs(x[1] - h.ramBW) < 0.06, 'Memory type')}<div class="two">${field('h-ramGB', 'Memory', 'GB', h.ramGB)}${field('h-ramBW', 'Memory speed', 'GB/s', h.ramBW)}</div><span>${from('ramGB', 'ramBW')}</span></div>
    <div><h4>SSD</h4>${pick('h-ssd', o.ssds, (x) => x[1] === h.ssdBW, 'SSD')}<span>${mine.has('ssdBW') ? 'You changed this' : 'Only matters when a model is bigger than your memory'}</span></div>
    <div><h4>Context</h4><select id="h-ctx" aria-label="Context length">${[...new Set([...o.ctx, h.ctx])].sort((a, b) => a - b).map((c) => `<option value="${c}"${c === h.ctx ? ' selected' : ''}>${c.toLocaleString()} tokens</option>`).join('')}</select><span>How much text the model keeps in mind. 8,192 is about 12 pages.</span></div>
    ${mine.size ? '<button class="btn" id="h-reset">Put back what was found</button>' : ''}</div>`;
  const save = (p) => ask(() => api().set_hw(p));
  $('h-gpu').onchange = (e) => { const x = cards[e.target.value]; if (x) save({ vramGB: x[1], gpuBW: x[2] }); };
  $('h-ram').onchange = (e) => { const x = o.rams[e.target.value]; if (x) save({ ramBW: x[1] }); };
  $('h-ssd').onchange = (e) => { const x = o.ssds[e.target.value]; if (x) save({ ssdBW: x[1] }); };
  $('h-ctx').onchange = (e) => save({ ctx: +e.target.value });
  ['vramGB', 'gpuBW', 'ramGB', 'ramBW'].forEach((k) => ($(`h-${k}`).onchange = (e) => { if (e.target.value !== '') save({ [k]: +e.target.value }); }));
  if (mine.size) $('h-reset').onclick = () => save(null);
}
function drawLearning(box, s) {
  const l = s && s.learned;
  if (!l || !l.tests) {
    box.innerHTML = `<div class="learn none"><p class="hd">No tests to learn from yet.</p><p>Guesses come from your hardware's published speeds, and real ones vary. Test a model that's on this computer and Dyno compares the result with its guess, then corrects the next one.</p>${l && l.odd ? `<p>${l.odd} test${l.odd === 1 ? ' was' : 's were'} left out, because the speed was so far off that something else was going on.</p>` : ''}</div>`; return;
  }
  const times = `${l.tests} model${l.tests === 1 ? '' : 's'}`;
  const hd = l.learned_off == null ? `Learning from ${times}. ${l.need} more to check it's helping.`
    : l.on ? `Off by ${l.learned_off}% on average, down from ${l.plain_off}%.` : `Off by ${l.plain_off}% on average.`;
  const why = l.learned_off == null ? 'The guess already leans toward what your tests showed. With three models tested, Dyno can check itself: it hides each one, guesses it from the rest and measures the miss.'
    : l.on ? `Measured fairly: each of the ${l.tests} was hidden and guessed from the others.` : 'Learning from your tests didn\'t beat the plain guess on models it hadn\'t seen, so the plain guess is still used.';
  const top = Math.max(...l.points.flatMap((p) => [p.measured, p.guess, p.learned])) * 1.08, X = (v) => 46 + v / top * 300, Y = (v) => 222 - v / top * 206;
  const tick = top > 150 ? 50 : top > 60 ? 20 : top > 25 ? 10 : 5; let grid = '';
  for (let v = 0; v <= top; v += tick) grid += `<line x1="46" x2="346" y1="${Y(v)}" y2="${Y(v)}" stroke="rgba(255,255,255,.06)"/><text x="38" y="${Y(v) + 4}" text-anchor="end">${v}</text><text x="${X(v)}" y="240" text-anchor="middle">${v}</text>`;
  box.innerHTML = `<div class="learn"><div><p class="hd">${hd}</p><p>${why}</p>${l.odd ? `<p>${l.odd} test${l.odd === 1 ? ' was' : 's were'} left out, because the speed was so far off that something else was going on.</p>` : ''}
    <table class="tasks"><thead><tr><th>Tested</th><th>First guess</th><th>After learning</th><th>Measured</th></tr></thead><tbody>${l.points.map((p) => `<tr><th title="${esc(p.name)}">${esc(p.name)}</th><td>${num(p.guess)}</td><td>${l.on ? num(p.learned) : 'Not used'}</td><td><b class="lb">${num(p.measured)}</b></td></tr>`).join('')}</tbody></table></div>
    <figure><svg viewBox="0 0 356 262" role="img" aria-label="Guessed speed against measured speed. Dots on the line were guessed exactly.">${grid}<line x1="${X(0)}" y1="${Y(0)}" x2="${X(top)}" y2="${Y(top)}" stroke="#7f858f" stroke-dasharray="4 5"/>
      ${l.points.map((p) => `<line x1="${X(p.guess)}" y1="${Y(p.measured)}" x2="${X(l.on ? p.learned : p.guess)}" y2="${Y(p.measured)}" stroke="#ff7a3c" opacity=".5" stroke-width="2"/><circle cx="${X(p.guess)}" cy="${Y(p.measured)}" r="5" fill="#0f1114" stroke="#7f858f" stroke-width="2"/>${l.on ? `<circle cx="${X(p.learned)}" cy="${Y(p.measured)}" r="5" fill="#ff7a3c"/>` : ''}`).join('')}
      <text x="196" y="258" text-anchor="middle">Guessed, tokens a second</text><text transform="translate(11 119) rotate(-90)" text-anchor="middle">Measured</text></svg>
      <figcaption><span><i class="o"></i>First guess</span>${l.on ? '<span><i></i>After learning</span>' : ''}<span><i class="d"></i>Exact</span></figcaption></figure></div>`;
}
