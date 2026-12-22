import { readGGUF, summarize } from './gguf.js';
import { plan, whatIf, manualModel, QUANTS, DEFAULT_HW, gb, fmtTps, verdict } from './plan.js';
import { GPUS, matchGpu, cleanName, detectRenderer } from './gpu.js';

const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = document.createElement(tag); Object.assign(n, props); n.append(...kids); return n; };

const RAMS = [['DDR5-5600, two sticks', 89.6], ['DDR5-6400, two sticks', 102.4], ['DDR5-4800, two sticks', 76.8], ['DDR4-3200, two sticks', 51.2], ['Other', null]];
const SSDS = [['PCIe 4.0 NVMe', 7], ['PCIe 5.0 NVMe', 12], ['PCIe 3.0 NVMe', 3.5], ['SATA SSD', 0.55], ['Other', null]];
const LINKS = [['PCIe 4.0 x8 (most gaming laptops)', 16], ['PCIe 4.0 x16 (most desktops)', 32], ['PCIe 5.0 x16', 64], ['PCIe 5.0 x8', 32]];
const CTX = [2048, 4096, 8192, 16384, 32768, 65536, 131072];

const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage unavailable */ } }
};

let model = null;
const savedHw = store.get('fit-hw', null);
let hw = { ...DEFAULT_HW, ...(savedHw || {}) };

function fillSelect(id, items, label = x => x[0], value = (x, i) => String(i)) {
  $(id).replaceChildren(...items.map((x, i) => new Option(label(x), value(x, i))));
}

function initInputs() {
  fillSelect('gpu', GPUS);
  fillSelect('ram', RAMS);
  fillSelect('ssd', SSDS);
  fillSelect('pcieBW', LINKS, x => x[0], x => String(x[1]));
  fillSelect('ctx', CTX, x => `${x.toLocaleString()} (${x >= 1024 ? Math.round(x / 1024) + 'K' : x})`, x => String(x));
  fillSelect('m-bpw', QUANTS, x => `${x[0]} (${x[1]})`, x => String(x[1]));
  $('m-bpw').value = '4.89';

  const setNum = (id, v) => { $(id).value = v; };
  setNum('vramGB', hw.vramGB); setNum('gpuBW', hw.gpuBW); setNum('ramGB', hw.ramGB);
  setNum('ramBW', hw.ramBW); setNum('ssdBW', hw.ssdBW);
  $('pcieBW').value = String(hw.pcieBW); if (!$('pcieBW').value) $('pcieBW').value = '16';
  $('ctx').value = String(hw.ctx); if (!$('ctx').value) $('ctx').value = '8192';
  $('reuse').value = hw.reuse;
  const match = (list, pred) => { const i = list.findIndex(pred); return String(i === -1 ? list.length - 1 : i); };
  $('gpu').value = match(GPUS, g => g[1] === hw.vramGB && g[2] === hw.gpuBW);
  $('ram').value = match(RAMS, r => r[1] === hw.ramBW);
  $('ssd').value = match(SSDS, s => s[1] === hw.ssdBW);

  // First visit: try to recognise the graphics card from what the browser reports.
  const renderer = detectRenderer();
  const idx = matchGpu(renderer);
  const name = cleanName(renderer);
  if (idx >= 0) {
    $('gpu-found').textContent = `Detected: ${name}`;
    if (!savedHw) { $('gpu').value = String(idx); setNum('vramGB', GPUS[idx][1]); setNum('gpuBW', GPUS[idx][2]); }
  } else if (/nvidia|amd|radeon|intel|apple/i.test(name) && !/swiftshader|llvmpipe/i.test(name)) {
    $('gpu-found').textContent = `Detected: ${name}. It's not in the list, so enter its video memory and speed.`;
  }
  $('gpu').addEventListener('change', () => { const g = GPUS[$('gpu').value]; if (g[1] !== null) { setNum('vramGB', g[1]); setNum('gpuBW', g[2]); } readHw(); });
  $('ram').addEventListener('change', () => { const r = RAMS[$('ram').value]; if (r[1]) setNum('ramBW', r[1]); readHw(); });
  $('ssd').addEventListener('change', () => { const s = SSDS[$('ssd').value]; if (s[1]) setNum('ssdBW', s[1]); readHw(); });
  for (const id of ['vramGB', 'gpuBW', 'ramGB', 'ramBW', 'ssdBW']) $(id).addEventListener('input', () => {
    if (id === 'vramGB' || id === 'gpuBW') $('gpu').value = String(GPUS.length - 1);
    if (id === 'ramBW') $('ram').value = String(RAMS.length - 1);
    if (id === 'ssdBW') $('ssd').value = String(SSDS.length - 1);
    readHw();
  });
  for (const id of ['pcieBW', 'ctx', 'reuse']) $(id).addEventListener('change', readHw);
}

function readHw() {
  const n = id => { const v = parseFloat($(id).value); return Number.isFinite(v) ? v : 0; };
  hw = { ...hw, vramGB: n('vramGB'), gpuBW: Math.max(1, n('gpuBW')), ramGB: n('ramGB'), ramBW: Math.max(1, n('ramBW')),
    ssdBW: Math.max(0.05, n('ssdBW')), pcieBW: n('pcieBW') || 16, ctx: parseInt($('ctx').value, 10) || 8192, reuse: $('reuse').value };
  store.set('fit-hw', { vramGB: hw.vramGB, gpuBW: hw.gpuBW, ramGB: hw.ramGB, ramBW: hw.ramBW, ssdBW: hw.ssdBW, pcieBW: hw.pcieBW, ctx: hw.ctx, reuse: hw.reuse });
  if (model) render();
}

// ---------- loading a model ----------
async function openFiles(files) {
  const list = [...files].filter(f => /\.gguf$/i.test(f.name));
  if (!list.length) { msg('Pick a .gguf file.', true); return; }
  msg(`Reading ${list.length > 1 ? `${list.length} files` : list[0].name}...`);
  try {
    const parts = [];
    for (const f of list.sort((a, b) => a.name.localeCompare(b.name))) parts.push(await readGGUF(f));
    model = summarize(parts);
    const split = /-(\d{5})-of-(\d{5})\.gguf$/i.exec(list[0].name);
    if (split && list.length < +split[2]) msg(`This model comes in ${+split[2]} parts and you picked ${list.length}. Select all of them together for a full plan.`, true);
    else msg(`Read ${model.tensorCount.toLocaleString()} tensors from the header.`);
    render();
  } catch (e) {
    msg(e.message || 'Could not read that file.', true);
  }
}
function msg(text, err = false) { $('file-msg').textContent = text; $('file-msg').className = 'msg' + (err ? ' err' : ''); }

function useManual(totalB, activeB, bpw) {
  if (!(totalB > 0) || !(activeB > 0)) { msg('Enter the total and active parameter counts.', true); return; }
  model = manualModel({ totalB, activeB: Math.min(activeB, totalB), bpw });
  msg('Planned from the numbers you entered.');
  render();
}

// ---------- rendering ----------
const pct = x => `${Math.round(x * 100)}%`;

function render() {
  const p = plan(model, hw);
  $('results').hidden = false;
  $('r-name').textContent = model.name;
  const typeText = model.moe
    ? (model.manual ? `Mixture of experts: ${Math.round((model.expertUsed / model.expertCount) * 1000) / 10}% of expert weights used per token` : `Mixture of experts: ${model.expertCount} experts, ${model.expertUsed} used per token${model.sharedExperts ? `, plus ${model.sharedExperts} shared` : ''}`)
    : 'Dense model: every weight is used for every token';
  $('r-sub').textContent = `${model.arch}${model.quant ? ` \u00b7 mostly ${model.quant}` : ''} \u00b7 ${typeText}`;
  const facts = [
    ['Weights', gb(model.weightBytes)],
    ['Parameters', model.params ? `${(model.params / 1e9).toFixed(model.params > 1e10 ? 0 : 1)}B` : '-'],
    ['Bits per weight', model.bitsPerWeight.toFixed(2)],
    ['Read per token', gb(p.active)],
    ['Context memory', `${gb(p.kv)} at ${hw.ctx.toLocaleString()}`],
    [model.moe ? 'Experts share' : 'Layers', model.moe ? pct(model.expertBytes / model.weightBytes) : String(model.layers || '-')]
  ];
  $('r-facts').replaceChildren(...facts.map(([k, v]) => el('div', {}, el('dt', { textContent: k }), el('dd', { textContent: v }))));

  const best = p.best;
  const box = $('r-best');
  if (!best) {
    box.className = 'card best no';
    box.replaceChildren(el('h2', { textContent: "This model won't run on this computer" }),
      el('p', { textContent: 'Try a smaller quantization from the table below, a shorter context, or more video memory.' }));
  } else {
    const v = verdict(best);
    box.className = 'card best' + (v.tone === 'good' ? '' : ` ${v.tone}`);
    const ctx = p.maxContext;
    box.replaceChildren(
      el('h2', { textContent: `Best bet: ${best.label[0].toLowerCase() + best.label.slice(1)}, about ${fmtTps(best.tps)} tokens per second` }),
      el('p', { textContent: `${v.label}. Works with ${best.engines}.` + (ctx ? ` Context up to about ${Math.min(ctx, model.contextLength || ctx).toLocaleString()} tokens fits in video memory with this setup.` : '') }));
  }

  $('r-rows').replaceChildren(...p.strategies.map(s => {
    const v = verdict(s);
    const total = s.place.vram + s.place.ram + s.place.ssd || 1;
    const bar = el('div', { className: 'bar', title: 'Where the model sits' },
      ...(s.ok === 'no' ? [] : [['v', s.place.vram], ['r', s.place.ram], ['s', s.place.ssd]]).filter(x => x[1] > 0).map(([c, b]) => {
        const seg = el('div', { className: `seg ${c}` }); seg.style.width = `${(b / total) * 100}%`; return seg;
      }));
    const place = [s.place.vram && `${gb(s.place.vram)} video`, s.place.ram && `${gb(s.place.ram)} RAM`, s.place.ssd && `${gb(s.place.ssd)} SSD`].filter(Boolean).join(' \u00b7 ');
    return el('div', { className: 'row' + (s === best ? ' top-pick' : '') },
      el('div', {}, el('h3', { textContent: s.label }), el('div', { className: 'eng', textContent: s.engines })),
      el('div', { className: 'tps' }, s.tps ? fmtTps(s.tps) : '-', el('small', { textContent: s.tps ? 'tokens/sec' : '' }), el('span', { className: `badge ${v.tone}`, textContent: v.label })),
      el('div', {}, bar, el('div', { className: 'place', textContent: s.ok === 'no' ? 'Does not fit' : place })),
      el('p', { className: 'note', textContent: s.note }));
  }));
  if (!model.moe) {
    $('r-rows').append(el('p', { className: 'fine', textContent: "Expert streaming (Magnitude's approach) only works on mixture-of-experts models, so it isn't listed for this one." }));
  }

  $('r-quants').replaceChildren(...whatIf(model, hw).map(q => el('tr', { className: q.current ? 'current' : '' },
    el('td', { textContent: q.current ? `This file${model.quant ? ` (mostly ${model.quant})` : ''}` : q.name }), el('td', { textContent: q.bpw.toFixed(2) }),
    el('td', { textContent: gb(q.bytes) }), el('td', { textContent: q.best ? q.best.label : "Won't run" }),
    el('td', { textContent: q.best ? fmtTps(q.best.tps) : '-' }))));
}

// ---------- wiring ----------
initInputs();
$('file').addEventListener('change', e => { if (e.target.files.length) openFiles(e.target.files); });
const drop = $('drop');
['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, () => drop.classList.remove('over')));
drop.addEventListener('drop', e => { e.preventDefault(); if (e.dataTransfer.files.length) openFiles(e.dataTransfer.files); });
$('m-go').addEventListener('click', () => useManual(parseFloat($('m-total').value), parseFloat($('m-active').value), parseFloat($('m-bpw').value)));
document.querySelectorAll('[data-ex]').forEach(b => b.addEventListener('click', () => {
  const [t, a, bpw] = b.dataset.ex.split(',').map(Number);
  $('m-total').value = t; $('m-active').value = a; $('m-bpw').value = String(bpw);
  useManual(t, a, bpw);
}));
