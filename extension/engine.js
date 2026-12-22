// Made by tools/build_extension.py from site/js. Change those files, not this one.
'use strict';
const DynoEngine = (() => {
// ---------- gpu.js
// Graphics cards with their makers' published memory bandwidth, and detection of
// the visitor's card from the name the browser reports through WebGL.

const GPUS = [
  ['RTX 5090 Laptop (24 GB)', 24, 896], ['RTX 5080 Laptop (16 GB)', 16, 896], ['RTX 5070 Ti Laptop (12 GB)', 12, 672],
  ['RTX 5070 Laptop (8 GB)', 8, 384], ['RTX 5060 Laptop (8 GB)', 8, 384],
  ['RTX 4090 Laptop (16 GB)', 16, 576], ['RTX 4080 Laptop (12 GB)', 12, 432], ['RTX 4070 Laptop (8 GB)', 8, 256],
  ['RTX 4060 Laptop (8 GB)', 8, 256], ['RTX 4050 Laptop (6 GB)', 6, 192], ['RTX 3060 Laptop (6 GB)', 6, 336],
  ['RTX 5090 (32 GB)', 32, 1792], ['RTX 5080 (16 GB)', 16, 960], ['RTX 5070 Ti (16 GB)', 16, 896], ['RTX 5070 (12 GB)', 12, 672],
  ['RTX 4090 (24 GB)', 24, 1008], ['RTX 4080 (16 GB)', 16, 717], ['RTX 4070 Ti (12 GB)', 12, 504], ['RTX 4070 (12 GB)', 12, 504],
  ['RTX 4060 (8 GB)', 8, 272], ['RTX 3090 (24 GB)', 24, 936], ['RTX 3080 (10 GB)', 10, 760], ['RTX 3070 (8 GB)', 8, 448], ['RTX 3060 (12 GB)', 12, 360],
  ['No graphics card (CPU only)', 0, 1], ['Other (type your own)', null, null]
];

// "ANGLE (NVIDIA, NVIDIA GeForce RTX 5070 Ti Laptop GPU (0x00002F58) Direct3D11 vs_5_0 ps_5_0, D3D11)" -> preset index
function matchGpu(renderer) {
  const r = String(renderer || '');
  const m = /RTX\s*(\d{4})\s*(Ti)?/i.exec(r);
  if (!m) return -1;
  if (/\d\s*(Ti\s*)?SUPER/i.test(r)) return -1; // a different card from the plain one, and not in the list
  const laptop = /laptop|mobile|max-q/i.test(r);
  const want = `RTX ${m[1]}${m[2] ? ' Ti' : ''}${laptop ? ' Laptop' : ''} (`;
  return GPUS.findIndex(g => g[0].startsWith(want));
}

// Friendly name, e.g. "NVIDIA GeForce RTX 5070 Ti Laptop GPU"
function cleanName(renderer) {
  const r = String(renderer || '');
  const angle = /ANGLE \([^,]+,\s*([^,(]+?)\s*(?:\(0x[0-9a-f]+\))?\s*(?:Direct3D|OpenGL|Vulkan|Metal|,|$)/i.exec(r);
  return (angle ? angle[1] : r).trim();
}

function detectRenderer() {
  try {
    const gl = document.createElement('canvas').getContext('webgl');
    if (!gl) return '';
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  } catch { return ''; }
}
// ---------- gguf.js
// Reads the header of a GGUF model file: metadata and the tensor table.
// Only the first few megabytes are read, so this works on 200+ GB files
// without loading them, and nothing leaves the browser.

const GGML_TYPES = {
  0: ['F32', 1, 4], 1: ['F16', 1, 2], 2: ['Q4_0', 32, 18], 3: ['Q4_1', 32, 20], 6: ['Q5_0', 32, 22], 7: ['Q5_1', 32, 24],
  8: ['Q8_0', 32, 34], 9: ['Q8_1', 32, 40], 10: ['Q2_K', 256, 84], 11: ['Q3_K', 256, 110], 12: ['Q4_K', 256, 144],
  13: ['Q5_K', 256, 176], 14: ['Q6_K', 256, 210], 15: ['Q8_K', 256, 292], 16: ['IQ2_XXS', 256, 66], 17: ['IQ2_XS', 256, 74],
  18: ['IQ3_XXS', 256, 98], 19: ['IQ1_S', 256, 50], 20: ['IQ4_NL', 32, 18], 21: ['IQ3_S', 256, 110], 22: ['IQ2_S', 256, 82],
  23: ['IQ4_XS', 256, 136], 24: ['I8', 1, 1], 25: ['I16', 1, 2], 26: ['I32', 1, 4], 27: ['I64', 1, 8], 28: ['F64', 1, 8],
  29: ['IQ1_M', 256, 56], 30: ['BF16', 1, 2], 34: ['TQ1_0', 256, 54], 35: ['TQ2_0', 256, 66], 39: ['MXFP4', 32, 17],
  40: ['NVFP4', 64, 36], 41: ['Q1_0', 128, 18]
};

class NeedMore extends Error {}

const DEEPEST = 4; // lists inside lists. Real models use one level

class Reader {
  constructor(buf) { this.v = new DataView(buf); this.p = 0; this.td = new TextDecoder(); }
  need(n) { if (this.p + n > this.v.byteLength) throw new NeedMore(); }
  u8() { this.need(1); return this.v.getUint8(this.p++); }
  i8() { this.need(1); return this.v.getInt8(this.p++); }
  u16() { this.need(2); const x = this.v.getUint16(this.p, true); this.p += 2; return x; }
  i16() { this.need(2); const x = this.v.getInt16(this.p, true); this.p += 2; return x; }
  u32() { this.need(4); const x = this.v.getUint32(this.p, true); this.p += 4; return x; }
  i32() { this.need(4); const x = this.v.getInt32(this.p, true); this.p += 4; return x; }
  f32() { this.need(4); const x = this.v.getFloat32(this.p, true); this.p += 4; return x; }
  f64() { this.need(8); const x = this.v.getFloat64(this.p, true); this.p += 8; return x; }
  u64() { this.need(8); const x = this.v.getBigUint64(this.p, true); this.p += 8; return Number(x); }
  i64() { this.need(8); const x = this.v.getBigInt64(this.p, true); this.p += 8; return Number(x); }
  str() {
    const n = this.u64();
    if (n > 1e8) throw new Error('This file looks damaged (a text field is impossibly long).');
    this.need(n);
    const s = this.td.decode(new Uint8Array(this.v.buffer, this.v.byteOffset + this.p, n));
    this.p += n;
    return s;
  }
  value(type, depth = 0) {
    switch (type) {
      case 0: return this.u8(); case 1: return this.i8(); case 2: return this.u16(); case 3: return this.i16();
      case 4: return this.u32(); case 5: return this.i32(); case 6: return this.f32(); case 7: return this.u8() !== 0;
      case 8: return this.str(); case 10: return this.u64(); case 11: return this.i64(); case 12: return this.f64();
      case 9: {
        const itemType = this.u32(), n = this.u64();
        if (depth >= DEEPEST) throw new Error('This file looks damaged (lists nested impossibly deep).');
        // Big arrays (the tokenizer's vocabulary) are skipped over, keeping only their length.
        const keep = n <= 4096;
        const items = [];
        for (let i = 0; i < n; i++) {
          const v = this.value(itemType, depth + 1);
          if (keep) items.push(v);
        }
        return keep ? items : { length: n, skipped: true };
      }
      default: throw new Error(`Unknown GGUF value type ${type}. The file may be newer than this tool.`);
    }
  }
}

// Parse a header from an ArrayBuffer holding the start of the file.
function parseHeader(buf, fileSize = buf.byteLength) {
  const r = new Reader(buf);
  const magic = r.u32();
  if (magic !== 0x46554747) throw new Error("This isn't a GGUF file. Pick a .gguf model file.");
  const version = r.u32();
  if (version < 2 || version > 3) throw new Error(`GGUF version ${version} isn't supported yet.`);
  const tensorCount = r.u64(), kvCount = r.u64();
  const meta = {};
  for (let i = 0; i < kvCount; i++) {
    const key = r.str();
    meta[key] = r.value(r.u32());
  }
  const tensors = [];
  for (let i = 0; i < tensorCount; i++) {
    const name = r.str();
    const nd = r.u32();
    if (nd > 8) throw new Error('This file looks damaged (a tensor has impossibly many sides).'); // the format allows 4
    const dims = [];
    for (let d = 0; d < nd; d++) dims.push(r.u64());
    const type = r.u32();
    const offset = r.u64();
    tensors.push({ name, dims, type, offset });
  }
  let align = meta['general.alignment'];
  if (!Number.isInteger(align) || align <= 0 || align > 1 << 20) align = 32;
  const dataStart = Math.ceil(r.p / align) * align;
  // Size from the type table; for an unknown type, fall back to the gap to the next tensor.
  const byOffset = [...tensors].sort((a, b) => a.offset - b.offset);
  byOffset.forEach((t, i) => {
    const elements = t.dims.reduce((a, b) => a * b, 1);
    t.elements = elements;
    const info = GGML_TYPES[t.type];
    const next = i + 1 < byOffset.length ? byOffset[i + 1].offset : fileSize - dataStart;
    t.typeName = info ? info[0] : `type ${t.type}`;
    t.bytes = info ? Math.ceil(elements / info[1]) * info[2] : Math.max(0, next - t.offset);
  });
  return { version, meta, tensors, dataStart, fileSize, headerBytes: r.p };
}

// Read just enough of a File (or Blob) to parse its header, growing the read as needed.
async function readGGUF(file) {
  let size = Math.min(file.size, 4 * 1024 * 1024);
  for (;;) {
    const buf = await file.slice(0, size).arrayBuffer();
    try {
      return { name: file.name, ...parseHeader(buf, file.size) };
    } catch (e) {
      if (!(e instanceof NeedMore)) throw e;
      if (size >= file.size) throw new Error('The file ends before its header does. It may be incomplete or still downloading.');
      size = Math.min(file.size, size * 4);
    }
  }
}

const EXPERT = /\.ffn_(?:gate|up|down|gate_up)_(?:ch)?exps\b/;

// Combine one or more files (split models come as -00001-of-0000N.gguf) into a model summary.
function summarize(parts) {
  const meta = Object.assign({}, ...parts.map(p => p.meta));
  const tensors = parts.flatMap(p => p.tensors);
  const named = meta['general.architecture'];
  const arch = typeof named === 'string' && named ? named : 'unknown';
  // A number (or a list of them) about the model. Anything else in that place is ignored.
  const ok = x => typeof x === 'number' && x >= 0 && x < 1e15;
  const a = k => { const v = meta[`${arch}.${k}`]; return ok(v) || (Array.isArray(v) && v.length && v.every(ok) && k.startsWith('attention.head_count')) ? v : null; };
  const num = v => v;

  let total = 0, experts = 0, embed = 0, elements = 0;
  const byType = {};
  for (const t of tensors) {
    total += t.bytes;
    elements += t.elements;
    byType[t.typeName] = (byType[t.typeName] || 0) + t.bytes;
    if (EXPERT.test(t.name)) experts += t.bytes;
    if (t.name === 'token_embd.weight' || t.name === 'per_layer_token_embd.weight') embed += t.bytes;
  }
  const expertCount = num(a('expert_count')) || 0;
  const expertUsed = num(a('expert_used_count')) || 0;
  const moe = expertCount > 1 && experts > 0;
  const layers = num(a('block_count')) || 0;
  const headCount = num(a('attention.head_count'));
  const kvHeads = num(a('attention.head_count_kv')) ?? headCount;
  const embedLen = num(a('embedding_length')) || 0;
  const headCountScalar = Array.isArray(headCount) ? Math.max(...headCount) : headCount;
  const keyLen = num(a('attention.key_length')) || (headCountScalar ? embedLen / headCountScalar : 0);
  const valLen = num(a('attention.value_length')) || keyLen;
  const loraRank = num(a('attention.kv_lora_rank'));
  const ropeDim = num(a('rope.dimension_count')) || 64;

  // KV cache bytes per token of context, at 16-bit.
  let kvPerToken;
  if (loraRank) kvPerToken = layers * (loraRank + ropeDim) * 2; // compressed (MLA) cache
  else if (Array.isArray(kvHeads)) kvPerToken = kvHeads.reduce((s, h) => s + h * (keyLen + valLen) * 2, 0);
  else kvPerToken = layers * (kvHeads || 0) * (keyLen + valLen) * 2;

  const dominant = Object.entries(byType).sort((x, y) => y[1] - x[1])[0]?.[0] || '';
  return {
    name: String(meta['general.name'] || parts[0]?.name || 'Model').slice(0, 200),
    arch,
    files: parts.length,
    sizeLabel: meta['general.size_label'] || '',
    fileBytes: parts.reduce((s, p) => s + p.fileSize, 0),
    weightBytes: total,
    params: elements,
    bitsPerWeight: elements ? (total * 8) / elements : 0,
    quant: dominant,
    byType,
    moe,
    expertCount,
    expertUsed,
    sharedExperts: num(a('expert_shared_count')) || 0,
    expertBytes: experts,
    sharedBytes: total - experts,
    embedBytes: embed,
    layers,
    contextLength: num(a('context_length')) || 0,
    kvPerToken,
    tensorCount: tensors.length
  };
}
// ---------- plan.js
// Where a model's weights would sit and how fast it could run, for each way of loading it.
// Generating a token means reading every active weight once, so speed is roughly
// bandwidth / bytes read per token. These are estimates, not measurements.

const GiB = 1024 ** 3;
const GB = 1e9; // bandwidth units (GB/s)
// Share of peak bandwidth engines really get, low and high. CPUs fall further short than GPUs,
// and paging a model file from the SSD through the OS (mmap) is far slower than large direct reads.
const EFF = { gpu: [0.55, 0.8], cpu: [0.35, 0.6], pcie: [0.5, 0.8], ssd: [0.4, 0.7], paging: [0.1, 0.25] };
const LAYER_OVERHEAD_MS = 0.04; // per layer per token: kernel launches, synchronization

const DEFAULT_HW = {
  vramGB: 12, ramGB: 32, gpuBW: 672, ramBW: 89.6, pcieBW: 16, ssdBW: 7, ctx: 8192, reuse: 'typical',
  vramReserveGB: 1.0, ramReserveGB: 6
};

// Share of expert reads served by the hottest x fraction of experts.
// "none": every expert equally likely. "typical"/"high": a few experts get most of the traffic.
const REUSE_EXP = { none: 1, typical: 0.6, high: 0.4 };
const hot = (x, reuse) => (x <= 0 ? 0 : x >= 1 ? 1 : Math.pow(x, REUSE_EXP[reuse] ?? 0.6));

const QUANTS = [
  ['Q8_0', 8.5], ['Q6_K', 6.56], ['Q5_K_M', 5.69], ['Q4_K_M', 4.89], ['IQ4_XS', 4.25],
  ['Q3_K_M', 3.91], ['IQ3_XXS', 3.06], ['Q2_K', 2.96], ['IQ2_XXS', 2.06], ['IQ1_M', 1.75]
];

const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

function speed(reads, hw, layers, overlap = false) {
  // reads: bytes per token from each place. Returns tokens/second [low, high].
  const times = i => {
    const t = {
      gpu: reads.gpu / (hw.gpuBW * GB * EFF.gpu[i]),
      cpu: reads.ram / (hw.ramBW * GB * EFF.cpu[i]),
      pcie: reads.pcie / (Math.min(hw.pcieBW, hw.ramBW) * GB * EFF.pcie[i]),
      ssd: (reads.ssd || 0) / (hw.ssdBW * GB * EFF.ssd[i]) + (reads.paged || 0) / (hw.ssdBW * GB * EFF.paging[i])
    };
    const fixed = Math.max(1, layers || 32) * LAYER_OVERHEAD_MS / 1000;
    // With prefetching (high estimate only), copying the next experts overlaps with the GPU's work.
    const busy = overlap && i === 1 ? Math.max(t.gpu + t.cpu, t.pcie + t.ssd) : t.gpu + t.cpu + t.pcie + t.ssd;
    return busy + fixed;
  };
  if (!(reads.gpu + reads.ram + reads.pcie + (reads.ssd || 0) + (reads.paged || 0))) return [0, 0];
  return [1 / times(0), 1 / times(1)];
}

function plan(model, hwIn = {}) {
  const hw = { ...DEFAULT_HW, ...hwIn };
  const vram = Math.max(0, (hw.vramGB - hw.vramReserveGB) * GiB);
  const ram = Math.max(0, (hw.ramGB - hw.ramReserveGB) * GiB);
  const kv = model.kvPerToken * hw.ctx;
  const W = model.weightBytes;
  const E = model.moe ? model.expertBytes : 0;
  const S = W - E; // everything that isn't a routed expert
  const embed = model.embedBytes || 0;
  const activeShared = Math.max(0, S - embed); // the embedding table is a lookup, one row per token
  const activeExperts = model.moe ? E * (model.expertUsed / model.expertCount) : 0;
  const active = activeShared + activeExperts;
  const out = [];

  // 1. Everything on the GPU
  {
    const fits = W + kv <= vram;
    out.push({
      key: 'gpu', label: 'All on the GPU', engines: 'LM Studio, Ollama, llama.cpp, Magnitude',
      ok: fits ? 'yes' : 'no',
      place: { vram: W + kv, ram: 0, ssd: 0 },
      tps: fits ? speed({ gpu: active, ram: 0, pcie: 0 }, hw, model.layers) : null,
      note: fits ? 'Fastest option. The whole model and its context fit in video memory.'
        : `Needs ${gb(W + kv)} of video memory, you have ${gb(vram)} free.`
    });
  }

  // 2. Split by layer: as many layers as fit on the GPU, the rest run on the CPU from RAM
  {
    const gpuCap = Math.max(0, vram - kv);
    const onGpu = Math.min(W, gpuCap), rest = W - onGpu;
    const inRam = Math.min(rest, ram), onSsd = rest - inRam;
    const share = b => (W ? b / W : 0);
    const reads = { gpu: active * share(onGpu), ram: active * share(inRam), pcie: 0, paged: active * share(onSsd) };
    out.push({
      key: 'layers', label: 'Split by layer (GPU + CPU)', engines: 'LM Studio "GPU offload", Ollama, llama.cpp -ngl',
      ok: kv > vram ? 'no' : onSsd > 0 ? 'ssd' : 'yes',
      place: { vram: onGpu + kv, ram: inRam, ssd: onSsd },
      tps: kv > vram ? null : speed(reads, hw, model.layers),
      note: kv > vram ? (hw.vramGB > 0 ? "The context alone doesn't fit in video memory. Lower the context length." : 'Needs a graphics card.')
        : onSsd > 0 ? `${gb(onSsd)} doesn't fit in RAM and would be paged in from the SSD on every token. Expect it to crawl.`
        : onGpu >= W ? 'Everything fits on the GPU, so this is the same as the row above.'
        : `${Math.round(share(onGpu) * 100)}% of the model on the GPU, the rest computed by the CPU.`
    });
  }

  // 2b. No room on a graphics card even for the context: everything in RAM, worked out by the processor
  if (kv > vram) {
    const inRam = Math.min(W, Math.max(0, ram - kv)), onSsd = W - inRam, f = W ? inRam / W : 0;
    out.push({
      key: 'cpu', label: 'All on the processor', engines: 'LM Studio, Ollama, llama.cpp',
      ok: kv > ram ? 'no' : onSsd > 0 ? 'ssd' : 'yes',
      place: { vram: 0, ram: inRam + kv, ssd: onSsd },
      tps: kv > ram ? null : speed({ gpu: 0, ram: active * f, pcie: 0, paged: active * (1 - f) }, hw, model.layers),
      note: kv > ram ? "The context doesn't fit in RAM either. Lower the context length."
        : onSsd > 0 ? `${gb(onSsd)} doesn't fit in RAM and would be paged in from the SSD on every token. Expect it to crawl.`
        : 'The model and its context sit in RAM. No graphics card needed, but slower.'
    });
  }

  if (model.moe) {
    // 3. Shared weights on the GPU, experts by whole layer (llama.cpp --n-cpu-moe)
    const gpuLeft = vram - kv - S;
    {
      const eGpu = clamp(gpuLeft, 0, E), eRest = E - eGpu;
      const eRam = Math.min(eRest, ram), eSsd = eRest - eRam;
      const f = b => (E ? b / E : 0);
      const reads = { gpu: activeShared + activeExperts * f(eGpu), ram: activeExperts * f(eRam), pcie: 0, paged: activeExperts * f(eSsd) };
      out.push({
        key: 'cpumoe', label: 'Experts on the CPU', engines: 'llama.cpp --n-cpu-moe, LM Studio "offload experts"',
        ok: gpuLeft < 0 ? 'no' : eSsd > 0 ? 'ssd' : 'yes',
        place: { vram: S + kv + eGpu, ram: eRam, ssd: eSsd },
        tps: gpuLeft < 0 ? null : speed(reads, hw, model.layers),
        note: gpuLeft < 0 ? `The shared weights and context need ${gb(S + kv)} of video memory.`
          : eSsd > 0 ? `${gb(eSsd)} of experts don't fit in RAM and would be paged from the SSD.`
          : eRam === 0 ? 'All experts fit on the GPU too, so nothing runs on the CPU.'
          : `Shared weights on the GPU, ${Math.round(f(eRam) * 100)}% of experts computed by the CPU from RAM.`
      });
    }
    // 4. Expert streaming across GPU, RAM and SSD, hottest experts kept on the GPU (Magnitude's approach)
    {
      const eGpu = clamp(gpuLeft, 0, E), eRam = Math.min(E - eGpu, ram), eSsd = E - eGpu - eRam;
      const fV = hot(E ? eGpu / E : 0, hw.reuse), fR = hot(E ? (eGpu + eRam) / E : 0, hw.reuse) - fV, fS = 1 - fV - fR;
      const reads = { gpu: activeShared + activeExperts, ram: 0, pcie: activeExperts * (fR + fS), ssd: activeExperts * fS };
      out.push({
        key: 'stream', label: 'Stream experts (GPU, RAM, SSD)', engines: 'Magnitude',
        ok: gpuLeft < 0 ? 'no' : 'yes',
        place: { vram: S + kv + eGpu, ram: eRam, ssd: eSsd },
        tps: gpuLeft < 0 ? null : speed(reads, hw, model.layers, true),
        hits: { vram: fV, ram: fR, ssd: fS },
        note: gpuLeft < 0 ? `The shared weights and context need ${gb(S + kv)} of video memory, which this approach also requires.`
          : `About ${Math.round(fV * 100)}% of expert reads hit video memory, ${Math.round(fR * 100)}% come from RAM and ${Math.round(fS * 100)}% from the SSD.`
      });
    }
  }

  const usable = out.filter(o => o.tps);
  const best = usable.sort((a, b) => b.tps[0] + b.tps[1] - (a.tps[0] + a.tps[1]))[0] || null;
  return {
    hw, kv, active, activeShared, activeExperts, strategies: out.sort((a, b) => order(a.key) - order(b.key)),
    best,
    maxContext: maxContext(model, hw)
  };
}

const order = k => ['gpu', 'layers', 'cpu', 'cpumoe', 'stream'].indexOf(k);

// Longest context that still fits once the GPU holds what the best approach needs.
function maxContext(model, hw) {
  if (!model.kvPerToken) return null;
  const vram = (hw.vramGB - hw.vramReserveGB) * GiB;
  const pinned = model.moe ? model.weightBytes - model.expertBytes : 0; // MoE approaches keep shared weights on the GPU
  if (vram <= 0) { // no graphics card, so the context shares RAM with the model
    const left = (hw.ramGB - hw.ramReserveGB) * GiB - model.weightBytes;
    return left > 0 ? Math.floor(left / model.kvPerToken) : 0;
  }
  const room = vram - pinned;
  return room > 0 ? Math.floor(room / model.kvPerToken) : 0;
}

// The same model at other quantization levels (sizes scale with bits per weight).
function whatIf(model, hw) {
  const rows = QUANTS.map(([name, bpw]) => {
    const k = bpw / (model.bitsPerWeight || bpw);
    const m = { ...model, weightBytes: model.weightBytes * k, expertBytes: model.expertBytes * k, embedBytes: model.embedBytes * k };
    return { name, bpw, bytes: m.weightBytes, best: plan(m, hw).best, current: false };
  });
  if (!model.manual) rows.push({ name: 'This file', bpw: model.bitsPerWeight, bytes: model.weightBytes, best: plan(model, hw).best, current: true });
  return rows.sort((a, b) => b.bpw - a.bpw || (a.current ? -1 : 1));
}

// Build a model from numbers on a model page, for when there's no file yet.
// For MoE: total = shared + experts and active = shared + experts * used/count.
// Assume 128 experts with 1 in 16 used (common today), and adjust if the numbers need it.
function manualModel({ totalB, activeB, bpw, layers = 48, kvHeads = 8, headDim = 128 }) {
  const T = totalB, A = Math.min(activeB, totalB);
  const moe = A < T * 0.9;
  let shared = T, experts = 0, ratio = 1;
  if (moe) {
    ratio = 1 / 16;
    experts = (T - A) / (1 - ratio);
    shared = T - experts;
    if (shared < T * 0.02) { shared = T * 0.02; experts = T - shared; ratio = (A - shared) / experts; }
  }
  const bytes = b => (b * 1e9 * bpw) / 8;
  const count = moe ? 128 : 0;
  return {
    name: `${totalB}B${moe ? ` (${activeB}B active)` : ''} at ${bpw} bits per weight`, arch: 'From the numbers you entered', files: 0,
    weightBytes: bytes(T), fileBytes: bytes(T), params: T * 1e9, bitsPerWeight: bpw, quant: '', moe,
    expertCount: count, expertUsed: moe ? count * ratio : 0, expertBytes: bytes(experts), sharedBytes: bytes(shared), embedBytes: 0,
    layers, kvPerToken: layers * kvHeads * headDim * 2 * 2, contextLength: 0, manual: true
  };
}

const gb = b => `${(b / GiB).toFixed(b >= 100 * GiB ? 0 : 1)} GB`;
const fmtTps = r => (r ? `${r[0] < 10 ? r[0].toFixed(1) : Math.round(r[0])}\u2013${r[1] < 10 ? r[1].toFixed(1) : Math.round(r[1])}` : '-');
function verdict(s) {
  if (!s.tps) return { label: "Won't load", tone: 'no' };
  const mid = (s.tps[0] + s.tps[1]) / 2;
  if (s.ok === 'ssd') return { label: 'Pages from SSD', tone: 'warn' };
  if (mid >= 20) return { label: 'Fast', tone: 'good' };
  if (mid >= 8) return { label: 'Fine for chat', tone: 'good' };
  if (mid >= 3) return { label: 'Slow but works', tone: 'warn' };
  return { label: 'Too slow for chat', tone: 'no' };
}
return { GPUS, matchGpu, cleanName, detectRenderer, NeedMore, parseHeader, summarize, plan, verdict };
})();
