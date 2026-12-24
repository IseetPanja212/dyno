// The online version must give the same answers as the Windows app. They come from: python3 tests/make_answers.py
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as E from '../web/engine.js';
const w = JSON.parse(readFileSync(new URL('./app-answers.json', import.meta.url)));
const near = (a, b, at) => { if (typeof a === 'number' && typeof b === 'number') return assert.ok(Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b)), `${at}: ${a} is not ${b}`); if (b === null || typeof b !== 'object') return assert.equal(a, b, at); assert.deepEqual(Object.keys(a).sort(), Object.keys(b).sort(), at); for (const k of Object.keys(b)) near(a[k], b[k], `${at}.${k}`); };
test('predicts what the Windows app predicts', () => { for (const c of w.predict) near(E.predict({ ...E.fromNumbers(...c.n), ...(c.n[0] === 14 ? { contextLength: 40960 } : {}) }, c.hw), c.want, JSON.stringify([c.n, c.hw])); });
test('reads Hugging Face links the same way', () => { for (const [t, want] of w.links) assert.deepEqual(E.hfParse(t), want, t); for (const [t, msg] of w.bad) assert.throws(() => E.hfParse(t), { message: msg }, t); });
test('lists split models once and leaves out image add-ons', () => assert.deepEqual(E.hfList({ 'm-Q8_0-00001-of-00002.gguf': 5, 'm-Q8_0-00002-of-00002.gguf': 6, 'mmproj-x.gguf': 1, 'm-Q4_K_M.gguf': 4, 'gone-00001-of-00002.gguf': 1, 'README.md': 1 }), [{ file: 'm-Q4_K_M.gguf', name: 'm-Q4_K_M', bytes: 4, quant: 'Q4_K_M' }, { file: 'm-Q8_0-00001-of-00002.gguf', name: 'm-Q8_0', bytes: 11, quant: 'Q8_0' }]));
