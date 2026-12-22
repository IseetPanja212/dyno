// Dyno on Hugging Face: a small card on model pages that says how fast each file would run on this computer.
// It talks only to huggingface.co, and reads the start of one file (its description), never the model itself.
(() => {
  'use strict';
  const { el } = Dyno, E = DynoEngine;
  const NOT_MODELS = new Set(['datasets', 'spaces', 'docs', 'blog', 'api', 'models', 'collections', 'papers', 'settings', 'join', 'login', 'logout', 'organizations', 'pricing', 'tasks', 'learn', 'chat', 'enterprise', 'new', 'posts', 'search', 'notifications', 'inference', 'storage', 'support', 'terms-of-service', 'privacy', 'huggingface', 'buckets', 'kernels', 'changelog', 'brand', 'activity']);
  const QUANT = /(?:UD-)?(?:IQ\d\w*|Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32|MXFP4\w*)(?=[-_.]|$)/i, SPLIT = /-(\d{5})-of-(\d{5})(?=\.gguf$)/i;
  let host = null, root = null, now = '', open = false, state = null;

  const repoOf = (path) => { const m = /^\/([\w.-]+)\/([\w.-]+)(?:\/(?:tree|blob)\/.*)?\/?$/.exec(path); return m && !NOT_MODELS.has(m[1].toLowerCase()) ? `${m[1]}/${m[2]}` : ''; };

  // ---------- reading Hugging Face ----------
  async function files(repo) {
    const r = await fetch(`/api/models/${repo}/tree/main?recursive=true`);
    if (!r.ok) return [];
    const rows = await r.json(), size = new Map((Array.isArray(rows) ? rows : []).filter((x) => x && x.type === 'file' && typeof x.path === 'string').map((x) => [x.path, +x.size || 0]));
    const out = [];
    for (const path of size.keys()) {
      const m = SPLIT.exec(path);
      if (!/\.gguf$/i.test(path) || /mmproj|imatrix/i.test(path) || (m && +m[1] !== 1)) continue;
      const parts = m ? Array.from({ length: Math.min(500, +m[2]) }, (_, i) => path.replace(SPLIT, `-${String(i + 1).padStart(5, '0')}-of-${m[2]}`)) : [path];
      if (parts.some((p) => !size.get(p))) continue;
      const base = path.split('/').pop().replace(SPLIT, '').replace(/\.gguf$/i, ''), q = QUANT.exec(base);
      out.push({ parts, sizes: parts.map((p) => size.get(p)), bytes: parts.reduce((s, p) => s + size.get(p), 0), name: base, quant: q ? q[0].toUpperCase() : '' });
    }
    return out.sort((a, b) => b.bytes - a.bytes);
  }
  async function head(repo, path, size) {
    // The description at the start of a model file is a few megabytes. Fetch it in pieces and stop as soon as it can be read.
    const url = `/${repo}/resolve/main/${path.split('/').map(encodeURIComponent).join('/')}`;
    let have = new Uint8Array(0);
    for (let step = 4 << 20; have.length < Math.min(size, 96 << 20); step *= 2) {
      const to = Math.min(size, have.length + step) - 1, r = await fetch(url, { headers: { Range: `bytes=${have.length}-${to}` } });
      if (r.status !== 206) { r.body?.cancel(); throw new Error(r.status === 401 || r.status === 403 ? 'Sign in to Hugging Face, or accept this model\'s terms, to see its speed.' : 'Hugging Face didn\'t send the file\'s description. Reload the page to try again.'); }
      const more = new Uint8Array(await r.arrayBuffer()), all = new Uint8Array(have.length + more.length); all.set(have); all.set(more, have.length); have = all;
      try { return { name: path, ...E.parseHeader(have.buffer, size) }; } catch (e) { if (!(e instanceof E.NeedMore)) throw e; }
    }
    throw new Error('This model\'s description is too long to read here. The Dyno app can open it.');
  }
  const KEEP = ['weightBytes', 'moe', 'expertCount', 'expertUsed', 'expertBytes', 'embedBytes', 'layers', 'kvPerToken', 'contextLength', 'bitsPerWeight', 'params'];
  async function shape(repo, list) {
    // Every file in a repo is the same model at a different size, so one description covers them all.
    const ref = [...list].sort((a, b) => a.parts.length - b.parts.length || a.bytes - b.bytes)[0], key = `${repo}|${ref.parts[0]}|${ref.bytes}`;
    const { seen = {} } = await chrome.storage.local.get('seen');
    if (seen[key]) return seen[key].m;
    const read = []; for (let k = 0; k < ref.parts.length; k++) read.push(await head(repo, ref.parts[k], ref.sizes[k]));
    const s = E.summarize(read), m = Object.fromEntries(KEEP.map((k) => [k, s[k]]));
    if (!m.weightBytes || !m.layers) throw new Error('Dyno can\'t read this kind of model yet.');
    seen[key] = { m, at: Date.now() };
    const newest = Object.entries(seen).sort((a, b) => b[1].at - a[1].at).slice(0, 60);
    await chrome.storage.local.set({ seen: Object.fromEntries(newest) });
    return m;
  }

  // ---------- working out the speeds ----------
  function rate(list, m, pc) {
    const hw = Dyno.hardware(pc);
    const rows = list.map((f) => {
      const k = f.bytes / m.weightBytes, best = E.plan({ ...m, weightBytes: f.bytes, expertBytes: m.expertBytes * k, embedBytes: m.embedBytes * k }, hw).best;
      const mid = best ? (best.tps[0] + best.tps[1]) / 2 : 0;
      return { ...f, best, mid, onGpu: best?.key === 'gpu', say: best ? E.verdict(best) : { label: 'Won\'t fit', tone: 'no' } };
    });
    // The pick is the best quality that still runs well: bigger files are better, up to about 8 bits, where the gains stop.
    const good = rows.filter((r) => r.best && r.best.ok !== 'ssd' && r.mid >= 10 && r.bytes * 8 / m.params <= 9.5), fine = rows.filter((r) => r.best && r.mid >= 3);
    return { rows, pick: good[0] || fine.sort((a, b) => b.mid - a.mid)[0] || null };
  }
  const span = (t) => { const f = (x) => (x < 10 ? x.toFixed(1).replace(/\.0$/, '') : String(Math.round(x))); return f(t[0]) === f(t[1]) ? f(t[0]) : `${f(t[0])} to ${f(t[1])}`; };
  const size = (b) => (b >= 1e12 ? `${(b / 1e12).toFixed(1)} TB` : b >= 1e10 ? `${Math.round(b / 1e9)} GB` : b >= 1e8 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`);

  // ---------- the card ----------
  const CSS = `:host{all:initial}*{box-sizing:border-box}
  .card,.pill{position:fixed;right:18px;bottom:18px;z-index:2147483000;background:linear-gradient(180deg,#1b1e23,#111317);color:#f1ede3;box-shadow:0 0 0 1px rgba(255,255,255,.12),0 18px 50px -8px rgba(0,0,0,.6);font:400 14px/1.45 DynoText,system-ui,sans-serif;text-align:left}
  button,select,input{font:inherit;color:inherit}button{cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid #ff7a3c;outline-offset:2px}
  .pill{display:flex;align-items:center;gap:12px;border:0;border-radius:14px;padding:10px 18px 10px 12px;min-height:56px}.pill:hover{background:linear-gradient(180deg,#24282e,#15181c)}
  .pill b{display:block;font:700 19px/1.15 DynoHead,system-ui,sans-serif}.pill span{color:#b6bac1;font-size:13px}
  svg{width:40px;height:40px;flex:none;display:block}
  .card{width:372px;max-width:calc(100vw - 36px);max-height:min(640px,calc(100vh - 90px));border-radius:16px;display:flex;flex-direction:column;overflow:hidden}
  .top{display:flex;gap:14px;padding:18px 18px 14px;align-items:flex-start}.top svg{width:56px;height:56px}.top h2{font:700 24px/1.12 DynoHead,system-ui,sans-serif;margin:0 0 4px}.top p{margin:0;color:#c9ccd2}.top div{flex:1;min-width:0}
  .x{border:0;background:none;color:#b6bac1;width:32px;height:32px;margin:-6px -8px 0 0;font-size:20px;line-height:1;border-radius:8px;flex:none}.x:hover{background:rgba(255,255,255,.08);color:#fff}
  ul{list-style:none;margin:0;padding:0 10px;overflow:auto;scrollbar-width:thin;scrollbar-color:#3a4048 transparent;flex:1 1 auto;min-height:60px}
  li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 12px;padding:9px 8px;border-radius:9px}li.pick{background:rgba(255,122,60,.13);box-shadow:inset 0 0 0 1px rgba(255,122,60,.45)}
  li b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}li .r{font:700 16px/1.3 DynoHead,system-ui,sans-serif;text-align:right;white-space:nowrap}li small{color:#a4aab2;font-size:12.5px}li small.v{text-align:right}
  .good{color:#7be3a4}.warn{color:#ffc46b}.no{color:#ff9187}
  .foot{padding:12px 18px 14px;border-top:1px solid rgba(255,255,255,.09);color:#a4aab2;font-size:12.5px}.foot p{margin:0 0 4px}.foot button{border:0;background:none;padding:4px 0;color:#f1ede3;text-decoration:underline;text-underline-offset:3px}.foot a{color:#ffa274}
  .pc{padding:4px 18px 16px;display:grid;gap:12px}.pc label{display:grid;gap:5px;font-weight:600;font-size:13px}.pc select,.pc input{width:100%;min-height:38px;padding:0 10px;border-radius:8px;border:1px solid #3a4048;background:#0c0e11;font-weight:400}.pc select option{background:#16191d}
  .two{display:grid;grid-template-columns:1fr 1fr;gap:12px}.two[hidden]{display:none}.go{min-height:40px;border:0;border-radius:9px;background:#f1ede3;color:#0a0b0d;font-weight:600}.go:hover{background:#fff}.msg{margin:0;min-height:18px;color:#ffc46b}.msg:empty{display:none}.small{margin:0;color:#a4aab2;font-size:12.5px}
  @media(max-width:520px){.pill,.card{right:12px;bottom:12px}}`;
  const NS = 'http://www.w3.org/2000/svg';
  function dial(v) { // 0 to 60 tokens a second, like the app's gauges
    const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', '0 0 60 60'); svg.setAttribute('aria-hidden', 'true');
    const P = (x, r) => { const a = (-225 + (Math.min(60, x) / 60) * 270) * Math.PI / 180; return [30 + Math.cos(a) * r, 30 + Math.sin(a) * r]; }, arc = (to) => `M${P(0, 25)}A25 25 0 ${to > 40 ? 1 : 0} 1 ${P(to, 25)}`;
    const add = (d, stroke, w) => { const p = document.createElementNS(NS, 'path'); p.setAttribute('d', d); p.setAttribute('fill', 'none'); p.setAttribute('stroke', stroke); p.setAttribute('stroke-width', w); p.setAttribute('stroke-linecap', 'round'); svg.append(p); };
    add(arc(60), '#343941', 5); if (v > 0.5) add(arc(v), '#ff7a3c', 5); add(`M30 30L${P(v || 0, 17)}`, '#ff3b30', 3.5); add('M30 30h.01', '#f1ede3', 7); return svg;
  }
  async function fonts() {
    for (const [name, weight, file] of [['DynoHead', '700', 'barlow-semi-condensed-latin-700-normal'], ['DynoText', '400', 'public-sans-latin-400-normal'], ['DynoText', '600', 'public-sans-latin-600-normal']]) {
      try { const f = new FontFace(name, await (await fetch(chrome.runtime.getURL(`fonts/${file}.woff2`))).arrayBuffer(), { weight }); await f.load(); document.fonts.add(f); } catch { /* the system font does the job */ }
    }
  }
  function mount() {
    if (host?.isConnected) return;
    host = document.createElement('dyno-card'); root = host.attachShadow({ mode: 'closed' });
    const css = new CSSStyleSheet(); css.replaceSync(CSS); root.adoptedStyleSheets = [css];
    document.documentElement.append(host); fonts();
  }
  const away = () => { host?.remove(); host = root = null; state = null; };
  const show = (...n) => { const again = root.activeElement; root.replaceChildren(...n); if (again) (root.querySelector('.x') || root.querySelector('.pill'))?.focus({ preventScroll: true }); };
  const answer = (s) => { const p = s.pick; return !p ? ['Too big for this computer', 'None of these files would run well'] : [`About ${span(p.best.tps)} tokens a second`, `${p.quant || p.name}, ${size(p.bytes)}${p.onGpu ? ', fits on your graphics card' : ', shared with your processor'}`]; };

  function draw() {
    if (!state) return;
    mount();
    const s = state, ask = !Dyno.known(s.pc), rated = !ask && s.model ? rate(s.list, s.model, s.pc) : null;
    const [big, sub] = ask ? ['How fast on your PC?', 'Tell Dyno which graphics card you have'] : s.error ? ['No speed for this one', s.error] : !rated ? ['Working it out', 'Reading the model\'s description'] : answer(rated);
    if (!open) {
      const b = el('button', { className: 'pill', type: 'button' }, dial(rated?.pick?.mid || 0), el('div', {}, el('b', { textContent: big }), el('span', { textContent: s.error && !ask ? 'Open Dyno to see why' : sub })));
      b.setAttribute('aria-expanded', 'false'); b.onclick = () => { open = true; s.edit = false; draw(); }; show(b); return;
    }
    const x = el('button', { className: 'x', type: 'button', textContent: '\u00d7' }); x.setAttribute('aria-label', 'Close Dyno'); x.onclick = () => { open = false; draw(); };
    const top = el('div', { className: 'top' }, dial(rated?.pick?.mid || 0), el('div', {}, el('h2', { textContent: s.edit ? 'Your computer' : big }), el('p', { textContent: s.edit ? 'Dyno uses this to work out the speeds. It stays in your browser.' : sub })), x);
    const card = el('div', { className: 'card' }, top); card.setAttribute('role', 'dialog'); card.setAttribute('aria-label', 'Dyno'); card.onkeydown = (e) => { if (e.key === 'Escape') { e.stopPropagation(); x.click(); } };
    if (ask || s.edit) card.append(Dyno.form(s.pc, (pc) => { s.pc = pc; s.edit = false; draw(); }));
    else {
      if (rated) card.append(el('ul', {}, ...rated.rows.map((r) => el('li', { className: r === rated.pick ? 'pick' : '', title: r.name }, el('b', { textContent: r.quant || r.name }), el('span', { className: 'r', textContent: r.best ? `${span(r.best.tps)}` : 'No' }),
        el('small', { textContent: `${size(r.bytes)}${r === rated.pick ? ', best for your PC' : ''}` }), el('small', { className: `v ${r.say.tone}`, textContent: r.best ? `tokens a second, ${r.say.label.toLowerCase()}` : 'Won\'t fit' })))));
      const change = el('button', { type: 'button', textContent: s.pc.set ? 'Change' : 'Is this right?' }); change.onclick = () => { s.edit = true; draw(); };
      card.append(el('div', { className: 'foot' }, el('p', {}, `${Dyno.describe(s.pc)}. `, change), el('p', {}, 'These are estimates. Test it for real with the ', el('a', { href: 'https://iseetpanja212.github.io/dyno/', target: '_blank', rel: 'noopener noreferrer', textContent: 'free Dyno app' }), '.')));
    }
    show(card);
  }

  // ---------- following the page ----------
  async function visit() {
    const repo = repoOf(location.pathname);
    if (repo === now) return;
    now = repo; open = false; away();
    if (!repo) return;
    const mine = () => now === repo;
    try {
      const list = await files(repo); if (!mine() || !list.length) return;
      state = { repo, list, pc: await Dyno.load(), model: null, error: '', edit: false }; if (!mine()) return;
      draw();
      const m = await shape(repo, list); if (!mine() || !state) return;
      state.model = m;
    } catch (e) { if (!mine() || !state) return; state.error = e instanceof TypeError ? 'Couldn\'t reach the file. Reload the page to try again.' : e.message; }
    draw();
  }
  chrome.storage.onChanged.addListener((c, area) => { if (area === 'local' && c.pc && state) { state.pc = c.pc.newValue || state.pc; draw(); } });
  setInterval(() => { if (chrome.runtime?.id) visit(); }, 1000); // Hugging Face changes pages without a reload
  visit();
})();
