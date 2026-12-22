// Reads the header of a GGUF model file: metadata and the tensor table.
// Only the first few megabytes are read, so this works on 200+ GB files
// without loading them, and nothing leaves the browser.

export const GGML_TYPES = {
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
export function parseHeader(buf, fileSize = buf.byteLength) {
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
export async function readGGUF(file) {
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
export function summarize(parts) {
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
