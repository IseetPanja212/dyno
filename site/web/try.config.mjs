export default {
  name: 'Dyno', title: 'Dyno, running in your browser', site: 'https://iseetpanja212.github.io/dyno/try.html', icon: 'favicon.svg',
  description: 'The Dyno app in a browser tab. See whether a local AI model will run on your PC, and about how fast, before you download it.',
  store: 'https://apps.microsoft.com/detail/9N5XXKQ1FF55', ui: 'app/',
  csp: "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://huggingface.co https://*.huggingface.co https://*.hf.co; base-uri 'none'; form-action 'none'",
  words: [['On this computer<button', 'Models<button']],
};
