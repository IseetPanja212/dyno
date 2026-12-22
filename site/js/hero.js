// Plays the opening once when the page loads. It rests on the last frame, and Replay starts it again.
const film = Opening(document.getElementById('opening'));
const calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
if (calm) film.seek(Opening.about.still); else Opening.ready.then(() => film.play());
document.getElementById('open-again').onclick = () => film.play();
