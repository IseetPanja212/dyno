// Writes tests/planner-answers.json: the website planner's results, which the Windows app's Python planner must match.
//   python tools/make_samples.py /tmp/gguf-samples && node tools/make_answers.mjs /tmp/gguf-samples
import { openAsBlob, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readGGUF, summarize } from '../site/js/gguf.js';
import { plan, whatIf, manualModel } from '../site/js/plan.js';
import { GPUS } from '../site/js/gpu.js';

const dir = process.argv[2] || '/tmp/gguf-samples';
const open = async n => { const b = await openAsBlob(join(dir, n)); return readGGUF({ name: n, size: b.size, slice: (a, c) => b.slice(a, c) }); };
const models = {
  small: summarize([await open('small.gguf')]),
  'moe-30b': summarize([await open('moe-30b.gguf')]),
  'dense-8b': summarize([await open('dense-8b-00001-of-00002.gguf'), await open('dense-8b-00002-of-00002.gguf')])
};
const manual = [[30, 3, 4.89], [235, 22, 2.96], [32, 32, 4.89], [671, 37, 2.06], [8, 8, 8.5]];
for (const [t, a, b] of manual) models[`numbers ${t} ${a} ${b}`] = manualModel({ totalB: t, activeB: a, bpw: b });
const computers = {
  laptop: {}, big: { vramGB: 32, gpuBW: 1792, pcieBW: 64, ramGB: 64 },
  tiny: { vramGB: 8, ramGB: 16, ctx: 32768, reuse: 'none', ssdBW: 0.55 },
  'no card': { vramGB: 0, gpuBW: 1, ramGB: 32 }, 'long context': { reuse: 'high', ctx: 131072 }
};
for (const m of Object.values(models)) delete m.fileBytes; // Node reports sizes over 4 GB wrongly here; browsers don't
const out = { gpus: GPUS, models, computers, plans: {}, sizes: {} };
for (const m in models) for (const c in computers) {
  const p = plan(models[m], computers[c]);
  out.plans[`${m}|${c}`] = { kv: p.kv, active: p.active, maxContext: p.maxContext, best: p.best && p.best.key,
    ways: p.strategies.map(s => ({ key: s.key, ok: s.ok, place: s.place, tps: s.tps, note: s.note })) };
  out.sizes[`${m}|${c}`] = whatIf(models[m], computers[c]).map(r => ({ name: r.name, bytes: r.bytes, best: r.best && r.best.key, tps: r.best && r.best.tps }));
}
writeFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'tests', 'planner-answers.json'), JSON.stringify(out, null, 1) + '\n');
console.log(`${Object.keys(out.plans).length} plans`);
