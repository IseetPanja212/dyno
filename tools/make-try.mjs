// Builds try.html, the online version, out of the Windows app's own page.
// Run it after changing anything in desktop/ui:  node tools/make-try.mjs
import { readFileSync, writeFileSync, cpSync, rmSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import conf from '../site/web/try.config.mjs';
const root = new URL('../', import.meta.url);

export function build() {
  let h = readFileSync(new URL('desktop/ui/index.html', root), 'utf8').trimStart();
  const swap = (from, to) => { if (!h.includes(from)) throw new Error(`desktop/ui/index.html no longer has: ${from}`); h = h.split(from).join(to); };
  h = h.replace(/content="default-src[^"]*"/, `content="${conf.csp}"`);
  h = h.replace(/<title>.*?<\/title>/, `<title>${conf.title}</title>\n<meta name="description" content="${conf.description}">\n<link rel="canonical" href="${conf.site}">\n<link rel="icon" href="${conf.icon}">`);
  h = h.replace(/href="(style|app)\.css"/g, `href="${conf.ui}$1.css"`).replace('</head>', '<link rel="stylesheet" href="web/web.css">\n</head>');
  h = h.replace(/<script src="([\w-]+\.js)"><\/script>/g, `<script defer src="${conf.ui}$1"></script>`);
  h = h.replace('<script defer', '<script type="module" src="web/api.js"></script>\n<script defer');
  h = h.replace(/<body([^>]*)>/, `<body$1>\n<div class="webbar"><a href="./">About ${conf.name}</a><a href="${conf.store}">Get the Windows app</a></div>`);
  for (const [from, to] of conf.words) swap(from, to);
  return h;
}
if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  // only site/ is published, so the app's screens are copied into it
  rmSync(new URL('site/app', root), { recursive: true, force: true }); cpSync(new URL('desktop/ui', root), new URL('site/app', root), { recursive: true }); rmSync(new URL('site/app/index.html', root));
  writeFileSync(new URL('site/try.html', root), build()); console.log('site/try.html updated');
}
