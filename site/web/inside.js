// Small differences between the app in its own window and the same app in a browser tab.
const framed = self !== top;
document.documentElement.classList.add('web', framed ? 'framed' : 'alone');
// Messages that name Windows folders say what really happens here: the browser downloads the file.
export function reword(pairs) {
  const t = document.getElementById('toast');
  new MutationObserver(() => {
    for (const a of t.querySelectorAll('a')) if (['Show in folder', 'Open'].includes(a.textContent)) a.remove();
    for (const n of t.childNodes) if (n.nodeType === 3) { let s = n.data; for (const [from, to] of pairs) s = s.replace(from, to); if (s !== n.data) n.data = s; }
  }).observe(t, { childList: true, characterData: true, subtree: true });
}
export function download(name, bytes, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type })), a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  return { path: name };
}
export function pick(accept, multiple = false) { // the browser's own file window
  return new Promise((done) => {
    const i = Object.assign(document.createElement('input'), { type: 'file', accept, multiple });
    i.onchange = () => done([...i.files]); i.oncancel = () => done([]); i.click();
  });
}
export const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
