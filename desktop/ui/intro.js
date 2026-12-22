// The opening plays once, the first time the app is opened. The sidebar link plays it again.
'use strict';
const Intro = (() => {
  let box = null, film = null, after = null;
  const calm = () => matchMedia('(prefers-reduced-motion:reduce)').matches;
  function close(next) {
    if (!box) return;
    const old = box; box = film = null;
    removeEventListener('keydown', keys, true); removeEventListener('drop', leave, true);
    old.classList.add('gone'); setTimeout(() => old.remove(), 450);
    const go = after; after = null; if (next && go) go();
  }
  const leave = () => close(false), skip = () => close(true);
  function keys(e) { e.preventDefault(); e.stopPropagation(); if (['Escape', 'Enter', ' '].includes(e.key)) skip(); }
  // With Windows animations turned off, the first launch goes straight to the welcome.
  function play(then, anyway = false) {
    if (box) return;
    const still = calm() && !anyway;
    if (still && then) { then(); return; }
    after = then || null;
    box = document.createElement('div'); box.className = 'intro'; box.style.background = Opening.about.bg;
    const host = document.createElement('div'); host.className = 'intro-film';
    const b = document.createElement('button'); b.className = 'intro-skip' + (Opening.about.dark ? ' dark' : ''); b.textContent = 'Skip'; b.onclick = skip;
    box.append(host, b); document.body.append(box); b.focus({ preventScroll: true });
    addEventListener('keydown', keys, true); addEventListener('drop', leave, true);
    const mine = box; film = Opening(host, { card: true });
    const end = () => setTimeout(() => { if (box === mine) skip(); }, 900);
    if (still) { film.seek(Opening.about.still); setTimeout(end, 1500); return; }
    // Start within half a second even if the fonts are slow, and never leave anyone stuck here.
    setTimeout(() => { if (box === mine) skip(); }, 20000);
    Promise.race([Opening.ready, new Promise((r) => setTimeout(r, 500))]).then(() => { if (box === mine) film.play({ to: Opening.about.to, speed: Opening.about.speed, done: end }); });
  }
  return { play, skip, get open() { return !!box; }, get at() { return film ? film.t : 0; } };
})();
document.getElementById('replay').onclick = () => Intro.play();
