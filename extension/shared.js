// What this computer has, and the small form for changing it. Used by the card on the page and by the toolbar popup.
'use strict';
const Dyno = (() => {
  const { GPUS, matchGpu, cleanName, detectRenderer } = DynoEngine;
  const RAM = [8, 16, 24, 32, 48, 64, 96, 128, 192], CTX = [[4096, '4K'], [8192, '8K'], [16384, '16K'], [32768, '32K']];
  const el = (tag, props = {}, ...kids) => { const n = document.createElement(tag); Object.assign(n, props); n.append(...kids); return n; };

  function guess() {
    const r = detectRenderer(), i = matchGpu(r);
    // Browsers never say how much memory a computer has, so 16 GB is a careful starting point until someone sets it.
    return { gpu: i >= 0 ? GPUS[i][0] : '', vram: i >= 0 ? GPUS[i][1] : 0, bw: i >= 0 ? GPUS[i][2] : 0, ram: 16, ctx: 8192, seen: cleanName(r), set: false };
  }
  async function load() { const { pc } = await chrome.storage.local.get('pc'); return pc && typeof pc === 'object' ? pc : guess(); }
  const save = (pc) => chrome.storage.local.set({ pc: { ...pc, set: true } });
  const hardware = (pc) => ({ vramGB: pc.vram, gpuBW: pc.bw || 1, ramGB: pc.ram, ctx: pc.ctx });
  const known = (pc) => !!pc.gpu;
  const describe = (pc) => `${pc.gpu.replace(/ \(.*/, '')}, ${pc.ram} GB RAM`;

  function form(pc, done) {
    const cur = { ...pc };
    const pick = (label, opts, value, change) => { const s = el('select', {}, ...opts.map(([v, t]) => el('option', { value: String(v), textContent: t }))); s.value = String(value); s.onchange = () => { change(s.value); }; return el('label', {}, label, s); };
    const num = (label, key, max) => { const i = el('input', { type: 'number', min: 0, max, value: cur[key] || '' }); i.oninput = () => { cur[key] = Math.max(0, Math.min(max, +i.value || 0)); }; return el('label', {}, label, i); };
    const own = el('div', { className: 'two' }, num('Its memory (GB)', 'vram', 512), num('Memory speed (GB/s)', 'bw', 10000));
    const OTHER = 'Other (type your own)';
    const gpu = pick('Graphics card', [['', 'Choose your card'], ...GPUS.map((g) => [g[0], g[0]])], cur.gpu, (v) => {
      cur.gpu = v; const g = GPUS.find((x) => x[0] === v); if (g && g[1] !== null) { cur.vram = g[1]; cur.bw = g[2]; } own.hidden = v !== OTHER;
    });
    own.hidden = cur.gpu !== OTHER;
    const go = el('button', { type: 'submit', className: 'go', textContent: 'Save' }), msg = el('p', { className: 'msg', role: 'status' });
    const f = el('form', { className: 'pc' }, ...(cur.seen && !cur.gpu ? [el('p', { className: 'small', textContent: `Your browser says: ${cur.seen}` })] : []), gpu, own,
      el('div', { className: 'two' }, pick('Memory (RAM)', RAM.map((r) => [r, `${r} GB`]), cur.ram, (v) => { cur.ram = +v; }), pick('Length of chat', CTX, cur.ctx, (v) => { cur.ctx = +v; })), go, msg);
    f.onsubmit = async (e) => {
      e.preventDefault();
      if (!cur.gpu) { msg.textContent = 'Choose your graphics card first. If you have none, pick "No graphics card".'; return; }
      if (cur.gpu === OTHER && !(cur.vram && cur.bw)) { msg.textContent = 'Fill in both numbers for your card. Its maker lists them on the product page.'; return; }
      await save(cur); msg.textContent = 'Saved'; done?.({ ...cur, set: true });
    };
    return f;
  }
  return { el, load, save, hardware, known, describe, form };
})();
