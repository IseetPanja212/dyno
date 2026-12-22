// Where a model's weights would sit and how fast it could run, for each way of loading it.
// Generating a token means reading every active weight once, so speed is roughly
// bandwidth / bytes read per token. These are estimates, not measurements.

export const GiB = 1024 ** 3;
export const GB = 1e9; // bandwidth units (GB/s)
// Share of peak bandwidth engines really get, low and high. CPUs fall further short than GPUs,
// and paging a model file from the SSD through the OS (mmap) is far slower than large direct reads.
const EFF = { gpu: [0.55, 0.8], cpu: [0.35, 0.6], pcie: [0.5, 0.8], ssd: [0.4, 0.7], paging: [0.1, 0.25] };
const LAYER_OVERHEAD_MS = 0.04; // per layer per token: kernel launches, synchronization

export const DEFAULT_HW = {
  vramGB: 12, ramGB: 32, gpuBW: 672, ramBW: 89.6, pcieBW: 16, ssdBW: 7, ctx: 8192, reuse: 'typical',
  vramReserveGB: 1.0, ramReserveGB: 6
};

// Share of expert reads served by the hottest x fraction of experts.
// "none": every expert equally likely. "typical"/"high": a few experts get most of the traffic.
const REUSE_EXP = { none: 1, typical: 0.6, high: 0.4 };
const hot = (x, reuse) => (x <= 0 ? 0 : x >= 1 ? 1 : Math.pow(x, REUSE_EXP[reuse] ?? 0.6));

export const QUANTS = [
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

export function plan(model, hwIn = {}) {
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
export function whatIf(model, hw) {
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
export function manualModel({ totalB, activeB, bpw, layers = 48, kvHeads = 8, headDim = 128 }) {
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

export const gb = b => `${(b / GiB).toFixed(b >= 100 * GiB ? 0 : 1)} GB`;
export const fmtTps = r => (r ? `${r[0] < 10 ? r[0].toFixed(1) : Math.round(r[0])}\u2013${r[1] < 10 ? r[1].toFixed(1) : Math.round(r[1])}` : '-');
export function verdict(s) {
  if (!s.tps) return { label: "Won't load", tone: 'no' };
  const mid = (s.tps[0] + s.tps[1]) / 2;
  if (s.ok === 'ssd') return { label: 'Pages from SSD', tone: 'warn' };
  if (mid >= 20) return { label: 'Fast', tone: 'good' };
  if (mid >= 8) return { label: 'Fine for chat', tone: 'good' };
  if (mid >= 3) return { label: 'Slow but works', tone: 'warn' };
  return { label: 'Too slow for chat', tone: 'no' };
}
