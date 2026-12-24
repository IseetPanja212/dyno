// The same answers the Windows app gets from Python, worked out in the browser. Mirrors showdown/predict.py and showdown/library.py.
// tests/engine.test.js holds the two together. There are no finished tests here to learn from, so guesses are the plain ones.
import { plan, manualModel, QUANTS, GiB, gb } from '../js/plan.js';
import { readGGUF, summarize } from '../js/gguf.js';

const COMMON = ['gpu', 'layers', 'cpu', 'cpumoe'], mid = (t) => Math.sqrt(t[0] * t[1]);
const KEEP = ['name', 'arch', 'quant', 'weightBytes', 'expertBytes', 'embedBytes', 'bitsPerWeight', 'moe', 'expertCount', 'expertUsed', 'layers', 'kvPerToken', 'contextLength', 'params'];
const resized = (m, bpw) => { const k = bpw / (m.bitsPerWeight || bpw); return { ...m, weightBytes: m.weightBytes * k, expertBytes: m.expertBytes * k, embedBytes: m.embedBytes * k }; };
const pick = (ways) => ways.filter((w) => w.tps && COMMON.includes(w.key)).sort((a, b) => mid(b.tps) - mid(a.tps))[0] || ways.find((w) => w.tps) || null;
const rate = (t) => t.map((x) => (x < 10 ? x.toFixed(1) : x.toFixed(0))).join(' to ');
const thousands = (n) => (Math.floor(n / 1000) * 1000).toLocaleString('en-US');

export function predict(model, hwIn) {
  const p = plan(model, hwIn), hw = p.hw, ways = p.strategies.map(({ key, label, engines, ok, place, note, tps }) => ({ key, label, engines, ok, place, note, tps })), best = pick(ways);
  const sizes = QUANTS.map(([name, bpw]) => { const m = resized(model, bpw), b = pick(plan(m, hw).strategies); return { name, bpw, bytes: m.weightBytes, tps: b && b.tps, way: b && b.key, ok: b ? b.ok : 'no' }; });
  return { model: { ...Object.fromEntries(KEEP.map((k) => [k, model[k] ?? null])), manual: !!model.manual }, ways, best: best && best.key, sizes, kv: p.kv, active: p.active, maxContext: p.maxContext, ctx: hw.ctx,
    room: { vram: Math.max(0, hw.vramGB - hw.vramReserveGB) * GiB, ram: Math.max(0, hw.ramGB - hw.ramReserveGB) * GiB }, words: words(model, p, best, ways.find((w) => w.key === 'stream' && w.tps), sizes) };
}
function words(model, p, best, stream, sizes) { // will it run, how will it feel, and what to do about it
  const hw = p.hw, vram = Math.max(0, hw.vramGB - hw.vramReserveGB) * GiB, need = model.weightBytes + p.kv, smaller = sizes.find((s) => s.bytes < model.weightBytes * 0.95 && s.way === 'gpu'), tips = [];
  if (!best) {
    const run = sizes.find((s) => s.tps); if (run) tips.push(`The ${run.name} version (${gb(run.bytes)}) is the largest that would run.`);
    tips.push('A shorter context needs less memory. Change it under Your computer.');
    return { answer: 'no', headline: "No, it won't run on this computer.", line: `It needs ${gb(need)} with its context, more than your memory can hold.`, tips };
  }
  const m = mid(best.tps), feel = m >= 8 ? 'faster than you can read' : m >= 4.2 ? 'about as fast as you read' : 'slower than you read';
  const [answer, headline] = best.key === 'gpu' ? ['yes', `Yes, with ${gb(vram - need)} of graphics memory to spare.`] : best.ok === 'ssd' ? ['barely', "Barely. It's bigger than your memory."]
    : best.key === 'cpu' ? ['partly', hw.vramGB <= 0 ? 'Yes, on the processor alone.' : 'Yes, but on the processor. The context fills the graphics card.'] : ['partly', `Yes, but it's ${gb(need - vram)} too big for the graphics card alone.`];
  let line = `Expect ${rate(best.tps)} tokens a second, ${feel}.`;
  if (best.ok === 'ssd') line += ' Part of it has to be read from the SSD for every word.';
  else if (best.key === 'layers') line += " The part that doesn't fit runs on the processor, which slows the whole thing down.";
  else if (best.key === 'cpumoe') { line += ' The rarely used parts sit in ordinary memory.'; tips.push('Turn on "offload experts" (or --n-cpu-moe in llama.cpp). Without it, this model runs slower than shown.'); }
  if (best.key !== 'gpu' && smaller) tips.push(`The ${smaller.name} version (${gb(smaller.bytes)}) fits entirely on the card: ${rate(smaller.tps)} tokens a second.${smaller.bpw < 3.2 ? ' Below about 3 bits, answers get noticeably worse.' : ''}`);
  if (stream && best.key !== 'gpu' && mid(stream.tps) > 1.25 * m) tips.push(`Magnitude, an engine that streams the model in pieces, might reach ${rate(stream.tps)}.`);
  if (best.key === 'gpu' && model.kvPerToken) { const fits = Math.floor(Math.max(0, vram - model.weightBytes) / model.kvPerToken), limit = Math.min(fits, model.contextLength || fits); tips.push(limit >= 1000 ? `The context can go up to about ${thousands(limit)} tokens and still fit.` : "There's no room for a longer context."); }
  else if (hw.vramGB <= 0 && p.maxContext) tips.push(`The context can go up to about ${thousands(Math.min(p.maxContext, model.contextLength || p.maxContext))} tokens.`);
  return { answer, headline, line, tips };
}
export function fromNumbers(total, active, bits) {
  [total, active, bits] = [parseFloat(total), parseFloat(active) || parseFloat(total), parseFloat(bits)];
  if (!(total > 0 && total <= 5000 && active > 0 && bits >= 0.5 && bits <= 32)) throw new Error("Type the model's size in billions, such as 14.");
  if (active < total * 0.02) throw new Error('Those numbers don\'t go together. Check the active size on the model\'s page.');
  return manualModel({ totalB: total, activeB: Math.min(active, total), bpw: bits });
}

// ---------- this computer
export const RAMS = [['DDR5-6400, two sticks', 102.4], ['DDR5-5600, two sticks', 89.6], ['DDR5-4800, two sticks', 76.8], ['DDR5-5600, one stick', 44.8], ['DDR4-3200, two sticks', 51.2], ['DDR4-3200, one stick', 25.6]];
export const SSDS = [['PCIe 5.0 NVMe', 12], ['PCIe 4.0 NVMe', 7], ['PCIe 3.0 NVMe', 3.5], ['SATA SSD', 0.55], ['Hard drive', 0.15]];
export const CTX = [2048, 4096, 8192, 16384, 32768, 65536, 131072];
const LIMITS = { vramGB: [0, 1000], gpuBW: [1, 10000], ramGB: [1, 4096], ramBW: [1, 2000], ssdBW: [0.05, 50], ctx: [512, 2000000] };
export const cleanHw = (patch) => Object.fromEntries(Object.entries(patch || {}).filter(([k, v]) => LIMITS[k] && Number.isFinite(+v)).map(([k, v]) => { const x = Math.max(LIMITS[k][0], Math.min(LIMITS[k][1], +v)); return [k, k === 'ctx' ? Math.trunc(x) : x]; }));

// ---------- model files, here and on Hugging Face
const QUANT = /(?<![a-z0-9])(?:i?q\d+(?:_[a-z0-9]+)*|bf16|f16|fp16|f32|mxfp4)(?![a-z0-9])/i, SPLIT = /-(\d{5})-of-(\d{5})\.gguf$/i, HF = 'https://huggingface.co';
export const quantOf = (n) => { const m = QUANT.exec(n); return m ? m[0].toUpperCase() : ''; };
export const partsOf = (n) => { const m = SPLIT.exec(n); return m ? Array.from({ length: +m[2] }, (_, i) => n.replace(SPLIT, `-${String(i + 1).padStart(5, '0')}-of-${m[2]}.gguf`)) : [n]; };
export async function openFiles(files) {
  const names = partsOf(files[0].name), have = new Map([...files].map((f) => [f.name, f])), missing = names.filter((n) => !have.has(n));
  if (missing.length) throw new Error(`This model comes in ${names.length} parts and ${missing.length} ${missing.length === 1 ? 'is' : 'are'} missing. Select every part at once.`);
  const s = summarize(await Promise.all(names.map((n) => readGGUF(have.get(n))))); s.quant = quantOf(names[0]) || s.quant; return s;
}
export function hfParse(text) {
  let t = text.trim().replace(/^["<>]+|["<>]+$/g, ''); const HOSTS = ['huggingface.co', 'www.huggingface.co', 'hf.co'];
  if (t.includes('://') || HOSTS.some((h) => t.toLowerCase().startsWith(h))) {
    let u; try { u = new URL(t.includes('://') ? t : `https://${t}`); } catch { u = null; }
    if (!u || !HOSTS.includes(u.hostname.toLowerCase())) throw new Error("That isn't a Hugging Face link. Paste one that starts with huggingface.co.");
    t = decodeURIComponent(u.pathname).replace(/^\/+|\/+$/g, '');
  }
  const m = /^([\w.-]+\/[\w.-]+)(?:\/(?:blob|resolve|tree|raw)\/[^/]+(?:\/(.+))?)?$/.exec(t);
  if (!m || t.includes('..')) throw new Error('Paste a Hugging Face link, or a name like Qwen/Qwen3-8B-GGUF.');
  return [m[1], /\.gguf$/i.test(m[2] || '') ? m[2] : ''];
}
async function hf(url, first) {
  let r; try { r = await fetch(url, { signal: AbortSignal.timeout(30000), ...(first ? { headers: { Range: `bytes=0-${first - 1}` } } : {}) }); } catch { throw new Error("Couldn't reach Hugging Face. Check your internet connection."); }
  if (r.status === 401 || r.status === 403) throw new Error("Hugging Face won't show that model. Check the name, or it may be private or need you to accept its terms first.");
  if (r.status === 404) throw new Error('Hugging Face has no model with that name.');
  if (!r.ok) throw new Error(`Hugging Face answered with an error (${r.status}). Try again in a minute.`);
  if (first && r.status !== 206 && +r.headers.get('content-length') > first * 2) { r.body?.cancel(); throw new Error('Hugging Face sent the whole model instead of its first part, so this page stopped. The Windows app can read it.'); }
  return r;
}
const sizesOf = async (repo) => Object.fromEntries((await (await hf(`${HF}/api/models/${repo}/tree/main?recursive=true`)).json()).filter((x) => x.type === 'file').map((x) => [x.path, x.size || 0]));
export function hfList(size) { // one entry for a split model, image-reading add-ons left out, smallest first
  return Object.keys(size).filter((p) => { const m = SPLIT.exec(p); return /\.gguf$/i.test(p) && !/mmproj/i.test(p) && !(m && +m[1] !== 1) && partsOf(p).every((x) => x in size); })
    .map((p) => { const base = p.split('/').pop(); return { file: p, name: base.replace(SPLIT, '').replace(/\.gguf$/i, ''), bytes: partsOf(p).reduce((n, x) => n + size[x], 0), quant: quantOf(base) }; }).sort((a, b) => a.bytes - b.bytes);
}
export const hfFiles = async (repo) => hfList(await sizesOf(repo));
export async function hfModel(repo, file) { // reads the start of the file, not the model
  const size = await sizesOf(repo), parts = partsOf(file);
  if (parts.some((p) => !(p in size))) throw new Error("That file isn't in the model's list on Hugging Face.");
  const read = await Promise.all(parts.map((p) => readGGUF({ name: p.split('/').pop(), size: size[p], slice: (_, n) => ({ arrayBuffer: async () => (await hf(`${HF}/${repo}/resolve/main/${p.split('/').map(encodeURIComponent).join('/')}`, n)).arrayBuffer() }) })));
  const s = summarize(read); s.quant = quantOf(file.split('/').pop()) || s.quant; return s;
}
const named = (name, arch, quant, total, active, bpw, layers, limit) => ({ ...manualModel({ totalB: total, activeB: active, bpw }), name, arch, quant, layers, contextLength: limit, manual: false, kvPerToken: layers * 8 * 128 * 2 * 2 });
export const EXAMPLES = [named('Qwen3 14B', 'qwen3', 'Q4_K_M', 14.8, 14.8, 4.89, 40, 40960), named('Qwen3 30B A3B', 'qwen3moe', 'Q4_K_M', 30.5, 3.3, 4.89, 48, 262144), named('Qwen3 32B', 'qwen3', 'Q4_K_M', 32.8, 32.8, 4.89, 64, 40960)];
