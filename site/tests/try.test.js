import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { build } from '../../tools/make-try.mjs';
const at = (p) => new URL(`../../${p}`, import.meta.url);
test("the online version is the app's own page (if not: node tools/make-try.mjs)", () => {
  assert.equal(readFileSync(at('site/try.html'), 'utf8'), build());
  for (const f of readdirSync(at('desktop/ui')).filter((x) => /\.(js|css|json)$/.test(x))) assert.equal(readFileSync(at(`site/app/${f}`), 'utf8'), readFileSync(at(`desktop/ui/${f}`), 'utf8'), f);
});
