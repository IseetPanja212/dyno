// Dyno's first-run walkthrough: a sample result, then a real guess for this computer. coach.js runs it.
'use strict';
const Tour = (() => {
  const screen = (n) => { if (S.screen !== n) setScreen(n); };
  const result = () => { screen('test'); if (S.tab !== 'means') setTab('means'); };
  const ready = () => S.engines.some((e) => e.up && e.models.length);
  // back to an empty bench, so the sample's numbers are never taken for this computer's
  const clear = () => { screen('test'); S.view = null; $('answers').textContent = $('first').textContent = 'Shows after a test'; $('acts').hidden = true; fuel(null); chart([]); idle(); };
  let guess = null;
  return Coach({
    welcome: { h: 'Find out what AI your computer can run', p: 'We\'ll read a sample speed test together, then guess how a real model would run on this computer. It takes a minute and downloads nothing.' },
    async begin() { if (S.running) { toast('A test is running. Take the tour when it\'s done.'); return false; } guess = null; result(); show(await api().open_sample()); return true; },
    steps: [
      { at: () => $('gauges'), before: result, h: 'Read it like a speedometer', p: 'These sample numbers show how many tokens, or pieces of words, each one writes a second. About 6 keeps up with your reading.' },
      { at: () => [...document.querySelectorAll('#test .cl .box')], before: result, h: 'Fast and wrong is still wrong', p: 'Every model answers the same 25 questions, so you see how many it got right, how long it made you wait and how much memory it used.' },
      { at: () => $('means'), before: result, h: 'No need to work it out', p: 'Dyno tells you which one to use, what it\'s good for and what to try next.' },
      { at: () => document.querySelector('.screens [data-s=predict]'), click: true, before: result, h: 'Now check before you download', p: 'Models are huge. Click Predict to find out if one will run here first.' },
      { at: () => $('hf'), before: () => { screen('predict'); if (!guess) guess = ask(() => api().predict_numbers(8, 8, 4.89)); }, h: 'Paste a link from Hugging Face', p: 'That\'s where most free models live. Dyno reads only the start of the file. For now, let\'s use a typical 8 billion size model.' },
      { at: () => [$('p-gauge'), $('p-answer')], before: () => screen('predict'), h: 'That\'s a guess for your computer', p: 'It says if the model fits, how fast it should write and what to change. Every test you run makes the next guess better.' },
      { at: () => (ready() ? $('start') : $('side-test')), before: clear, h: 'Your turn', last: 'Start using Dyno',
        p: () => (ready() ? 'Dyno found a model on this computer. Close anything heavy, then press the red button. A quick test takes about 3 minutes for each model.' : 'To run a test, open LM Studio or Ollama and load a model, then press Look again. You can use Predict without them.') },
    ],
    open: () => {},
    finished: clear,
  });
})();
$('tour').onclick = () => Tour.start();
