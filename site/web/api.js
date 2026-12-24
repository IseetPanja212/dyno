// Stands in for the Windows side of Dyno. Model files are read in this tab. Only a Hugging Face link you paste goes anywhere, and only to Hugging Face.
import * as E from './engine.js';
import { DEFAULT_HW, QUANTS } from '../js/plan.js';
import { GPUS, matchGpu, cleanName, detectRenderer } from '../js/gpu.js';
import { pick } from './inside.js';

const files = E.EXAMPLES.map((m, i) => ({ name: m.name, path: `ex${i}`, bytes: m.weightBytes, source: 'Example', quant: m.quant, model: m }));
const seen = detectRenderer(), at = matchGpu(seen), card = at >= 0 ? GPUS[at] : null, gpu = card ? { name: cleanName(seen).replace(/^NVIDIA (GeForce )?/, ''), total_gb: card[1] } : null;
const found = card ? { vramGB: card[1], gpuBW: card[2] } : {};
let mine = {}, model = null, source = null, demo = null;
const hw = () => ({ ...DEFAULT_HW, ...found, ...mine });
const guess = () => (model ? { guess: { ...E.predict(model, hw()), source } } : {});
const setup = () => ({ hw: hw(), found, changed: Object.keys(mine).sort(), gpu, learned: { tests: 0, on: false, plain_off: null, learned_off: null, need: 3, odd: 0, points: [] },
  options: { gpus: GPUS, rams: E.RAMS, ssds: E.SSDS, ctx: E.CTX, quants: QUANTS }, files: files.map(({ model: _, ...f }) => f), ...guess() });
const show = (m, s) => { model = m; source = s; return guess(); }, wrong = (e) => ({ error: e.message });
const sample = async () => (demo ||= await (await fetch('app/demo.json')).json())[2];
let shown = false;

// Speed tests drive engines on the computer itself, which a web page can't do, so that screen says so and shows a sample result.
document.getElementById('side-test').insertAdjacentHTML('afterbegin', '<div class="webnote"><b>Tests need the Windows app</b><p>It runs LM Studio, Ollama and llama.cpp on your PC and times them. A web page can\'t do that, so this is a sample result.</p><a class="btn" href="https://apps.microsoft.com/detail/9N5XXKQ1FF55" target="_blank" rel="noopener">Get the free app</a></div>');

window.pywebview = { api: {
  async get_state() { show(files[0].model, { kind: 'file', path: files[0].path }); return { runs: [], mode: 'quick', bench: [], limit: 4, screen: 'predict', first: false }; },
  async toured() { return true; }, async detect() { return []; }, async past_runs() { return []; }, async remember() { return true; }, async stop() { return true; }, async reveal() { return true; }, async open_report() { return true; },
  async scan() { if (!gpu) setTimeout(() => { document.getElementById('gpu').innerHTML = '<b>Graphics card not recognized</b>Pick yours under Your computer.'; }); return { engines: [], gpu }; },
  async start() { return { error: 'Tests need the Windows app.' }; },
  async open_sample() { return sample(); }, async open_run() { return sample(); },
  async screen(name) { if (name === 'test' && !shown) { shown = true; setTimeout(() => document.getElementById('sample').click()); } return true; },
  async predict_setup() { return setup(); },
  async predict_file(path) { const f = files.find((x) => x.path === path); return show(f.model, { kind: 'file', path }); },
  async pick_file() {
    const got = await pick('.gguf', true); if (!got.length) return {};
    try { const m = await E.openFiles(got.sort((a, b) => (a.name < b.name ? -1 : 1))), f = { name: got[0].name.replace(/(-\d{5}-of-\d{5})?\.gguf$/i, ''), path: `own${files.length}`, bytes: got.reduce((n, x) => n + x.size, 0), source: 'This computer', quant: m.quant, model: m }; files.unshift(f); show(m, { kind: 'file', path: f.path }); return setup(); } catch (e) { return wrong(e); }
  },
  async predict_numbers(t, a, b) { try { return show(E.fromNumbers(t, a, b), { kind: 'numbers' }); } catch (e) { return wrong(e); } },
  async hf_look(t) {
    try { const [repo, file] = E.hfParse(t); if (file) return await this.predict_hf(repo, file); const list = await E.hfFiles(repo); return list.length ? { repo, list } : { error: `${repo} has no GGUF files. Search Hugging Face for the same name with GGUF at the end.` }; } catch (e) { return wrong(e); }
  },
  async predict_hf(repo, file) { try { return show(await E.hfModel(repo, file), { kind: 'hf', repo, file }); } catch (e) { return wrong(e); } },
  async open_hf(repo, file) { window.open(`https://huggingface.co/${repo}/blob/main/${file.split('/').map(encodeURIComponent).join('/')}`, '_blank', 'noopener'); return true; },
  async set_hw(p) { mine = p === null ? {} : { ...mine, ...E.cleanHw(p) }; return setup(); },
  async to_bench() { return { error: 'Timing a model needs the Windows app. It\'s free in the Microsoft Store.' }; },
  async report() { return true; },
} };
