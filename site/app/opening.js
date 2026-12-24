// Dyno's opening: the object comes apart, shows what's inside, then locks back together.
'use strict';
const Opening = (() => {
const cl=(x)=>Math.max(0,Math.min(1,x)),mix=(a,b,k)=>a+(b-a)*k;
const io=(t,a,b)=>{const x=cl((t-a)/(b-a));return x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2},out=(t,a,b)=>1-Math.pow(1-cl((t-a)/(b-a)),4);
const back=(t,a,b)=>{const x=cl((t-a)/(b-a))-1;return x<=-1?0:1+2.2*x*x*x+1.2*x*x};
const el=(p,c,h='')=>{const e=document.createElement('div');e.className=c;e.innerHTML=h;p.append(e);return e};
// ---------- Dyno
function dyno(st){
  const iso=st.querySelector('.iso'),sv=(h)=>`<svg viewBox="0 0 430 430">${h}</svg>`,A=(v)=>(-225+v/60*270)*Math.PI/180,P=(v,r)=>[215+Math.cos(A(v))*r,215+Math.sin(A(v))*r];
  const arc=(a,b,r)=>{const p=P(a,r),q=P(b,r);return`M${p}A${r} ${r} 0 ${(b-a)/60*270>180?1:0} 1 ${q}`};
  let cells='';for(let i=0;i<30;i++)cells+=`<rect class="cell" x="${108+(i%6)*37}" y="${122+(i/6|0)*39}" width="28" height="30" rx="3"/>`;
  let pins='';for(let i=0;i<12;i++)for(const [x,y,w,h] of [[92+i*21,56,9,16],[92+i*21,358,9,16],[56,92+i*21,16,9],[358,92+i*21,16,9]])pins+=`<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#b99a5a"/>`;
  let tk='';for(let v=0;v<=60;v+=2){const m=v%10===0,p=P(v,176),q=P(v,m?152:165);tk+=`<path d="M${p}L${q}" stroke="${v>=50?'#ff3b30':'#f1ede3'}" stroke-width="${m?4:2}"/>`;if(m){const n=P(v,128);tk+=`<text x="${n[0]}" y="${n[1]+8}" text-anchor="middle" fill="#f1ede3" font-family="Bar" font-weight="600" font-size="24">${v}</text>`}}
  const chip=el(iso,'L',sv(`${pins}<rect x="70" y="70" width="290" height="290" rx="14" fill="#1f3a2c" stroke="#3b6a50" stroke-width="2"/><rect x="92" y="104" width="246" height="222" rx="8" fill="#10151a"/>${cells}`));
  const face=el(iso,'L',sv(`<circle cx="215" cy="215" r="200" fill="#14171b" stroke="#2c3138" stroke-width="3"/><circle cx="215" cy="215" r="112" fill="#0e1013"/>${tk}`));
  const ring=el(iso,'L',sv(`<path d="${arc(0,60,190)}" fill="none" stroke="#2a2e35" stroke-width="11"/><path id="dyarc" d="${arc(0,60,190)}" fill="none" stroke="#ff7a3c" stroke-width="11" pathLength="60" stroke-dasharray="0 60"/>`));
  const ned=el(iso,'L',sv(`<g id="dyn"><path d="M211 215L215 62L219 215Z" fill="#ff3b30"/></g><circle cx="215" cy="215" r="17" fill="#24282e" stroke="#4a5059" stroke-width="2"/><text id="dynum" x="215" y="318" text-anchor="middle" fill="#f1ede3" font-family="Bar" font-weight="700" font-size="58">0</text><text x="215" y="344" text-anchor="middle" fill="#b6bac1" font-family="Pub" font-size="16">tokens a second</text>`));
  const bez=el(iso,'L',sv(`<circle cx="215" cy="215" r="207" fill="rgba(200,220,255,.05)" stroke="#767d87" stroke-width="11"/><circle cx="215" cy="215" r="213" fill="none" stroke="#c6ccd4" stroke-width="2"/><path d="M75 130A165 165 0 0 1 235 42" stroke="rgba(255,255,255,.22)" stroke-width="14" fill="none" stroke-linecap="round"/>`));
  const cs=[...chip.querySelectorAll('.cell')],na=ned.querySelector('#dyn'),nu=ned.querySelector('#dynum'),ar=ring.querySelector('#dyarc'),Ls=[[chip,-210],[face,-45],[ring,60],[ned,125],[bez,205]],tg=[['The model fills your memory',chip],['How fast it writes',ned]].map(([s,l])=>[el(st,'tag',s),l]);
  return(t,mx,my)=>{
    const ex=io(t,.8,2.3)*(1-io(t,4.7,6)),fill=cl((t-2.2)/1.7),v=41*back(t,6,7.4)+(t>7.4?Math.sin(t*9)*.25:0);
    iso.style.transform=`translate(${-70*ex}px,${14*ex}px) rotateX(${mix(8,58,ex)-my*14}deg) rotateY(${mix(-12,0,ex)+mx*18}deg) rotateZ(${mix(0,-32,ex)}deg) scale(${mix(1.12,.76,ex)})`;
    for(const[l,z]of Ls)l.style.transform=`translateZ(${z*ex+(z+210)*.03}px)`;chip.style.opacity=cl(ex*6);
    cs.forEach((c,i)=>{const on=i<Math.round(fill*23);c.setAttribute('fill',on?'#ff7a3c':'#2b3139')});
    na.setAttribute('transform',`rotate(${-135+v/60*270} 215 215)`);nu.textContent=Math.max(0,Math.round(v));ar.setAttribute('stroke-dasharray',`${Math.max(0,v)} 80`);
    const la=cl((ex-.85)/.15),f=st.getBoundingClientRect(),z=f.width/750;
    tg.forEach(([e,l])=>{const r=l.getBoundingClientRect();e.style.opacity=la;const w=e.offsetWidth;e.style.transform=`translate(${Math.min(726-w,(r.right-f.left)/z-(l===ned?78:14))}px,${(r.top-f.top+r.height*.58)/z}px)`});
  }}

const LOOK = `*{box-sizing:border-box}:host{display:block}.fit{position:relative;width:100%}.stage{position:absolute;left:0;top:0;height:630px;transform-origin:0 0}.obj{position:absolute;right:0;top:0;width:750px;height:630px}
.txt{position:absolute;left:64px;top:0;height:630px;width:430px;display:flex;flex-direction:column;justify-content:center;z-index:5;pointer-events:none}
.nm{font:700 30px Fam;margin-bottom:22px}.txt h2{font:700 54px/1.03 Fam;letter-spacing:-1.2px;margin:0 0 20px;text-wrap:balance}.txt p{margin:0;font-size:20px}
canvas{position:absolute;left:0;top:0;width:750px;height:630px}
.scene{position:absolute;right:0;top:0;width:720px;height:630px;perspective:1700px}
.iso,.iso .L{position:absolute;transform-style:preserve-3d}.iso{left:50%;top:50%}
.tag{position:absolute;left:0;top:0;font:600 17px Pub;white-space:nowrap;opacity:0;pointer-events:none;z-index:6}
.dyno{background:radial-gradient(circle at 70% 50%,#1d2025,#0a0b0d 62%);color:#f1ede3}.dyno .txt p{color:#b6bac1}.dyno .nm{font:700 32px Bar}.dyno .txt h2{font:700 60px/1 Bar;letter-spacing:-.4px}.dyno .tag{color:#e6e2d8}
.dyno .L{left:-215px;top:-215px;width:430px;height:430px}.dyno svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}`;
const about = {"name": "Dyno", "line": "Will that AI model run on your PC?", "sub": "Know before you download", "bg": "radial-gradient(circle at 70% 50%,#1d2025,#0a0b0d 62%)", "dark": true, "from": 0.6, "to": 7.6, "speed": 1.35, "still": 8.2};
// One moving picture, drawn from a clock, so it can be played, paused or photographed at any moment.
// card: with the headline beside it (the app's intro, link pictures, videos). Without: the object alone (the website).
return function Opening(host, { card = false } = {}) {
  const W = card ? 1200 : 750, root = host.attachShadow({ mode: 'open' }), sheet = new CSSStyleSheet();
  sheet.replaceSync(LOOK); root.adoptedStyleSheets = [sheet];
  root.innerHTML = `<div class="fit"><div class="stage dyno">${card ? `<div class="txt"><b class="nm">${about.name}</b><h2>${about.line}</h2><p>${about.sub}</p></div>` : ''}<div class="obj" aria-hidden="true"><div class="scene"><div class="iso"></div></div></div></div></div>`;
  const fit = root.querySelector('.fit'), stage = root.querySelector('.stage'), obj = root.querySelector('.obj');
  fit.style.aspectRatio = `${W}/630`; stage.style.width = W + 'px'; stage.style.background = 'none';
  const draw = dyno(obj);
  let t = 0, mx = 0, my = 0, tx = 0, ty = 0, on = true, run = null, raf = 0, last = 0;
  const paint = () => draw(t, mx, my);
  const size = () => { stage.style.transform = `scale(${fit.clientWidth / W})`; paint(); };
  new ResizeObserver(size).observe(fit);
  new IntersectionObserver((e) => { on = e[0].isIntersecting; if (on) wake(); }).observe(fit);
  function tick(now) {
    const d = Math.min(0.05, (now - last) / 1000); last = now; raf = 0;
    if (run) { t += d * run.speed; if (t >= run.to) { t = run.to; const r = run; run = null; r.done?.(); } }
    mx += (tx - mx) * 0.08; my += (ty - my) * 0.08; paint();
    if (on && (run || Math.abs(tx - mx) + Math.abs(ty - my) > 0.002)) raf = requestAnimationFrame(tick); // rest when nothing moves
  }
  function wake() { if (!raf) { last = performance.now(); raf = requestAnimationFrame(tick); } }
  const area = card ? window : fit;
  area.addEventListener('pointermove', function move(e) { if (!fit.isConnected) { area.removeEventListener('pointermove', move); return; } const r = fit.getBoundingClientRect(); tx = (e.clientX - r.left) / r.width - 0.5; ty = (e.clientY - r.top) / r.height - 0.5; wake(); });
  fit.addEventListener('pointerleave', () => { tx = ty = 0; wake(); });
  Opening.ready.then(size);
  return {
    get t() { return t; },
    seek(x) { run = null; t = x; paint(); },
    play({ from = about.from, to = 8.6, speed = 1, done } = {}) { t = from; run = { to, speed, done }; wake(); },
  };
};
})();
Opening.about = {"name": "Dyno", "line": "Will that AI model run on your PC?", "sub": "Know before you download", "bg": "radial-gradient(circle at 70% 50%,#1d2025,#0a0b0d 62%)", "dark": true, "from": 0.6, "to": 7.6, "speed": 1.35, "still": 8.2};
Opening.ready = Promise.all([["Bar", 700, "barlow-semi-condensed-latin-700-normal"], ["Bar", 600, "barlow-semi-condensed-latin-600-normal"], ["Pub", 400, "public-sans-latin-400-normal"], ["Pub", 600, "public-sans-latin-600-normal"]].map(([n, w, f]) => { const x = new FontFace(n, `url(fonts/${f}.woff2)`, { weight: String(w) }); document.fonts.add(x); return x.load().catch(() => {}); }));
