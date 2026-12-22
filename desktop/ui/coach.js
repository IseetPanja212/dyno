// The walkthrough engine. It lights up one part of the real screen at a time, so people learn by doing.
// tour.js says what the steps are. It shows once, the first time the app opens, and the sidebar link brings it back.
'use strict';
function Coach({ welcome: W, begin, steps: STEPS, open, finished }) {
  let i = -1, box = null, spot = null, timer = 0, seen = false, began = false;
  const all = (x) => (Array.isArray(x) ? x : [x]).filter(Boolean);
  const val = (x) => (typeof x === 'function' ? x() : x);
  const target = (s) => (s.click === true ? all(s.at())[0] : s.click && s.click());

  function build() {
    if (box) return;
    spot = document.createElement('div'); spot.className = 'spot'; spot.hidden = true;
    box = document.createElement('div'); box.className = 'coach'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-labelledby', 'coach-h');
    document.body.append(spot, box);
    document.addEventListener('click', guard, true); document.addEventListener('dblclick', hold, true);
    document.addEventListener('keydown', keys, true); document.addEventListener('drop', end, true);
    addEventListener('resize', place);
    timer = setInterval(place, 200); // the screen changes as things load, so keep the light on its target
  }
  function end() {
    if (!box) return;
    clearInterval(timer);
    document.removeEventListener('click', guard, true); document.removeEventListener('dblclick', hold, true);
    document.removeEventListener('keydown', keys, true); document.removeEventListener('drop', end, true);
    removeEventListener('resize', place);
    spot.remove(); box.remove(); spot = box = null; i = -1;
    if (began) { began = false; finished?.(); }
  }

  function welcome() {
    build(); i = -1; box.classList.add('mid'); spot.hidden = false; spot.classList.add('all');
    box.innerHTML = `<h2 id="coach-h">${esc(W.h)}</h2><p>${esc(W.p)}</p>
      <div class="coach-row"><button class="btn pri" data-go="start">Show me</button><button class="link" data-go="skip">Skip, I know my way around</button></div>`;
    box.querySelector('.pri').focus();
  }
  async function start() {
    build();
    try { if (await begin() === false) { end(); return; } } catch (e) { console.error(e); end(); return; }
    began = true; go(0);
  }
  function go(n, by = 1) {
    if (!box) return;
    if (n >= STEPS.length) { end(); return; }
    n = Math.max(0, n);
    if (STEPS[n].skip?.()) { go(n + by, by); return; }
    i = n; seen = false;
    const s = STEPS[i]; s.before?.();
    box.classList.remove('mid'); spot.classList.remove('all'); spot.hidden = false;
    box.innerHTML = `<div class="ticks" aria-hidden="true">${STEPS.map((_, k) => `<i class="${k <= i ? 'on' : ''}"></i>`).join('')}</div>
      <h2 id="coach-h">${esc(val(s.h))}</h2><p>${esc(val(s.p))}</p>${s.extra || ''}
      <div class="coach-row">${s.last ? `<button class="btn pri" data-go="open">${esc(val(s.last))}</button>${s.stay ? `<button class="link" data-go="skip">${esc(s.stay)}</button>` : ''}`
        : `<button class="btn pri" data-go="next">${s.click ? 'Do it for me' : 'Next'}</button>${i ? '<button class="link" data-go="back">Back</button>' : ''}<button class="link end" data-go="skip">Skip the tour</button>`}</div>
      <span class="coach-n">Step ${i + 1} of ${STEPS.length}</span>`;
    place(); box.querySelector('.pri').focus({ preventScroll: true });
  }
  function next() {
    const s = STEPS[i], t = s.click && target(s);
    if (t) t.click(); // the click itself moves on, below
    else go(i + 1);
  }

  // While the tour is on, only its card and the thing to click answer.
  const hold = (e) => { e.preventDefault(); e.stopPropagation(); };
  function guard(e) {
    const b = e.target.closest('[data-go]');
    if (b && box.contains(b)) {
      hold(e);
      const g = b.dataset.go;
      if (g === 'start') start(); else if (g === 'next') next(); else if (g === 'back') go(i - 1, -1); else { end(); if (g === 'open') open(); }
      return;
    }
    const s = STEPS[i], t = s && s.click && target(s), was = i;
    if (t && t.contains(e.target)) { setTimeout(() => { if (i === was) go(i + 1); }, 60); return; }
    hold(e);
  }
  function keys(e) {
    if (e.key === 'Escape') { hold(e); end(); return; }
    if (e.key === 'Tab') { // keep the keyboard inside the card
      const f = [...box.querySelectorAll('button')], k = f.indexOf(document.activeElement);
      hold(e); f[(k + (e.shiftKey ? f.length - 1 : 1)) % f.length].focus();
    }
  }

  function place() {
    if (!box || i < 0) return;
    const at = all(STEPS[i].at()).filter((x) => x.getClientRects().length); if (!at.length) return;
    if (!seen) { seen = true; at.forEach((x) => x.scrollIntoView({ block: 'nearest' })); }
    const rs = at.map((x) => x.getBoundingClientRect()), pad = 6, vw = innerWidth, vh = innerHeight;
    const x = Math.max(4, Math.min(...rs.map((r) => r.left)) - pad), y = Math.max(4, Math.min(...rs.map((r) => r.top)) - pad);
    const w = Math.min(vw - 4, Math.max(...rs.map((r) => r.right)) + pad) - x, h = Math.min(vh - 4, Math.max(...rs.map((r) => r.bottom)) + pad) - y;
    Object.assign(spot.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
    const cw = box.offsetWidth, ch = box.offsetHeight, gap = 14, inX = (v) => Math.max(14, Math.min(vw - cw - 14, v)), inY = (v) => Math.max(14, Math.min(vh - ch - 14, v));
    let left, top;
    if (y + h + gap + ch < vh) { left = inX(x + Math.min(40, w / 2)); top = y + h + gap; }          // below
    else if (x + w + gap + cw < vw) { left = x + w + gap; top = inY(y + Math.min(40, h / 2)); }      // right of it
    else if (x - gap - cw > 0) { left = x - gap - cw; top = inY(y + Math.min(40, h / 2)); }          // left of it
    else if (y - gap - ch > 0) { left = inX(x + 40); top = y - gap - ch; }                           // above
    else { left = inX(x + w - cw - 24); top = inY(y + h - ch - 24); }                                // inside its corner
    box.style.left = left + 'px'; box.style.top = top + 'px';
  }
  return { welcome, start, next, end, get step() { return i; }, get steps() { return STEPS.length; }, get open() { return !!box; } };
}
