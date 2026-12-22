// Run: python3 ../tools/make_samples.py /tmp/gguf-samples && GGUF_SAMPLES=/tmp/gguf-samples node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, openAsBlob } from 'node:fs';
import { join, basename } from 'node:path';
import { readGGUF, summarize, parseHeader } from '../js/gguf.js';
import { plan, whatIf, manualModel, GiB, verdict } from '../js/plan.js';
import { GPUS, matchGpu, cleanName } from '../js/gpu.js';

const DIR = process.env.GGUF_SAMPLES || '/tmp/gguf-samples';
const expected = JSON.parse(readFileSync(join(DIR, 'expected.json'), 'utf8'));
const open = async name => {
  const blob = await openAsBlob(join(DIR, name)); // lazy: nothing is loaded until sliced
  let read = 0;
  return { file: { name: basename(name), size: blob.size, slice: (a, b) => { read = Math.max(read, b); return blob.slice(a, b); } }, readBytes: () => read };
};

for (const name of Object.keys(expected)) {
  test(`reads ${name} exactly like the official gguf reader`, async () => {
    const { file, readBytes } = await open(name);
    const h = await readGGUF(file);
    assert.deepEqual(h.tensors.map(t => [t.name, t.type, t.bytes]), expected[name].tensors);
    for (const [k, v] of Object.entries(expected[name].fields)) {
      if (v === null || k.startsWith('tokenizer.')) continue;
      const got = h.meta[k];
      if (typeof v === 'number' && !Number.isInteger(v)) assert.ok(Math.abs(got - v) < 1e-5, k);
      else assert.deepEqual(got, v, k);
    }
    assert.ok(readBytes() < 64 * 1024 * 1024, `read ${readBytes()} bytes, should only read the header`);
  });
}

test('skips the big vocabulary but keeps its length, and grows the read when needed', async () => {
  const { file, readBytes } = await open('small.gguf');
  const h = await readGGUF(file);
  assert.deepEqual(h.meta['tokenizer.ggml.tokens'], { length: 300000, skipped: true });
  assert.deepEqual(h.meta['test.small_ints'], [1, 2, 3]);
  assert.equal(h.meta['test.flag'], true);
  assert.ok(readBytes() > 4 * 1024 * 1024, 'header is past the first 4 MB, so a second read was needed');
});

test('summarizes a 30B mixture-of-experts model', async () => {
  const m = summarize([await readGGUF((await open('moe-30b.gguf')).file)]);
  assert.equal(m.arch, 'qwen3moe');
  assert.equal(m.moe, true);
  assert.equal(m.expertCount, 128);
  assert.equal(m.expertUsed, 8);
  assert.equal(m.layers, 48);
  assert.ok(Math.abs(m.params / 1e9 - 30.5) < 0.5, `params ${m.params}`);
  assert.ok(m.expertBytes / m.weightBytes > 0.9);
  assert.equal(m.quant, 'Q4_K');
  assert.ok(m.bitsPerWeight > 4.5 && m.bitsPerWeight < 5.5, String(m.bitsPerWeight));
  assert.equal(m.kvPerToken, 48 * 4 * (128 + 128) * 2); // 96 KiB per token
});

test('combines a split model', async () => {
  const parts = [];
  for (const n of ['dense-8b-00001-of-00002.gguf', 'dense-8b-00002-of-00002.gguf']) parts.push(await readGGUF((await open(n)).file));
  const m = summarize(parts);
  assert.equal(m.files, 2);
  assert.equal(m.moe, false);
  assert.equal(m.name, 'Test Dense 8B');
  assert.ok(Math.abs(m.params / 1e9 - 8.0) < 0.2, `params ${m.params}`);
  assert.equal(m.kvPerToken, 32 * 8 * 256 * 2);
});

test('rejects files that are not GGUF', () => {
  assert.throws(() => parseHeader(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8]).buffer), /isn't a GGUF/);
});

test('plans the 30B MoE on a 12 GB laptop sensibly', async () => {
  const m = summarize([await readGGUF((await open('moe-30b.gguf')).file)]);
  const hw = { vramGB: 12, ramGB: 32, gpuBW: 672, ramBW: 89.6, pcieBW: 16, ssdBW: 7, ctx: 8192, reuse: 'typical' };
  const p = plan(m, hw);
  const by = Object.fromEntries(p.strategies.map(s => [s.key, s]));
  assert.equal(by.gpu.ok, 'no'); // ~18 GB doesn't fit in 12
  assert.equal(by.layers.ok, 'yes');
  assert.equal(by.cpumoe.ok, 'yes');
  assert.equal(by.stream.ok, 'yes');
  // Keeping shared weights on the GPU beats splitting by layer for MoE
  assert.ok(by.cpumoe.tps[0] > by.layers.tps[0]);
  // Nothing overflows to the SSD when RAM is big enough
  assert.equal(by.cpumoe.place.ssd, 0);
  assert.ok(['cpumoe', 'stream'].includes(p.best.key));
  // Smaller RAM pushes experts onto the SSD and slows everything down
  const tight = plan(m, { ...hw, ramGB: 12 });
  const tby = Object.fromEntries(tight.strategies.map(s => [s.key, s]));
  assert.ok(tby.stream.place.ssd > 0);
  assert.ok(tby.stream.tps[1] < by.stream.tps[1]);
  // Streaming handles the overflow far better than paging layers from the SSD
  assert.ok(tby.stream.tps[0] > tby.layers.tps[0]);
});

test('more video memory never makes it slower, and a big GPU runs it all on the GPU', async () => {
  const m = summarize([await readGGUF((await open('moe-30b.gguf')).file)]);
  let last = 0;
  for (const vramGB of [8, 12, 16, 24, 32, 48]) {
    const p = plan(m, { vramGB, gpuBW: 900 });
    const v = p.best.tps[0];
    assert.ok(v >= last - 1e-9, `${vramGB} GB slower than before`);
    last = v;
  }
  assert.equal(plan(m, { vramGB: 32, gpuBW: 1792 }).best.key, 'gpu');
});

test('numbers from a model page give the stated active size', () => {
  for (const [T, A] of [[235, 22], [30, 3], [671, 37], [100, 1]]) {
    const m = manualModel({ totalB: T, activeB: A, bpw: 8 });
    const active = plan(m).active / 1e9;
    assert.ok(Math.abs(active - A) / A < 0.05, `${T}B/${A}B gave ${active.toFixed(1)}B active`);
  }
});

test('dense models never offer expert streaming', () => {
  const m = manualModel({ totalB: 32, activeB: 32, bpw: 4.89 });
  assert.equal(m.moe, false);
  assert.deepEqual(plan(m).strategies.map(s => s.key), ['gpu', 'layers']);
});

test('quantization what-if scales size and marks the current level', async () => {
  const m = summarize([await readGGUF((await open('moe-30b.gguf')).file)]);
  const rows = whatIf(m, { vramGB: 12 });
  assert.equal(rows.length, 11);
  assert.ok(rows.every((r, i) => i === 0 || r.bpw <= rows[i - 1].bpw));
  const cur = rows.filter(r => r.current);
  assert.equal(cur.length, 1);
  assert.equal(cur[0].bytes, m.weightBytes);
  assert.ok(rows.find(r => r.name === 'IQ2_XXS').bytes < 9 * GiB);
});

test('verdict labels', () => {
  assert.equal(verdict({ tps: null }).tone, 'no');
  assert.equal(verdict({ tps: [30, 40], ok: 'yes' }).label, 'Fast');
  assert.equal(verdict({ tps: [1, 2], ok: 'yes' }).label, 'Too slow for chat');
  assert.equal(verdict({ tps: [5, 9], ok: 'ssd' }).label, 'Pages from SSD');
});

test('recognises graphics cards from the browser renderer string', () => {
  const name = i => (i >= 0 ? GPUS[i][0] : null);
  assert.equal(name(matchGpu('ANGLE (NVIDIA, NVIDIA GeForce RTX 5070 Ti Laptop GPU (0x00002F58) Direct3D11 vs_5_0 ps_5_0, D3D11)')), 'RTX 5070 Ti Laptop (12 GB)');
  assert.equal(name(matchGpu('ANGLE (NVIDIA, NVIDIA GeForce RTX 4090 (0x00002684) Direct3D11 vs_5_0 ps_5_0, D3D11)')), 'RTX 4090 (24 GB)');
  assert.equal(name(matchGpu('NVIDIA GeForce RTX 3060/PCIe/SSE2')), 'RTX 3060 (12 GB)');
  assert.equal(name(matchGpu('NVIDIA GeForce RTX 2070 Laptop GPU')), null); // not in the list
  assert.equal(name(matchGpu('NVIDIA GeForce RTX 4080 SUPER')), null); // not the plain 4080
  assert.equal(matchGpu('ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device), SwiftShader driver)'), -1);
  assert.equal(cleanName('ANGLE (NVIDIA, NVIDIA GeForce RTX 5070 Ti Laptop GPU (0x00002F58) Direct3D11 vs_5_0 ps_5_0, D3D11)'), 'NVIDIA GeForce RTX 5070 Ti Laptop GPU');
});

test('a computer with no graphics card can still run a model that fits in RAM', () => {
  const p = plan(manualModel({ totalB: 8, activeB: 8, bpw: 4.89 }), { vramGB: 0, gpuBW: 1, ramGB: 32 });
  assert.equal(p.best.key, 'cpu');
  assert.ok(p.best.tps[0] > 3 && p.best.tps[1] < 20);
  assert.ok(p.maxContext > 8192);
  const big = plan(manualModel({ totalB: 70, activeB: 70, bpw: 4.89 }), { vramGB: 0, gpuBW: 1, ramGB: 32 });
  assert.equal(big.strategies.find(s => s.key === 'cpu').ok, 'ssd');
});
