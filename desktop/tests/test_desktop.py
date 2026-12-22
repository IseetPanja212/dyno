"""Dyno window engine: a quick run against fake engines, live progress, saved runs."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tests"))
os.environ["APPDATA"] = tempfile.mkdtemp()
os.environ["DYNO_OUT"] = tempfile.mkdtemp()

import core  # noqa: E402
import app  # noqa: E402
from test_showdown import make_handler, serve  # noqa: E402


class Desktop(unittest.TestCase):
    def test_quick_run_with_progress(self):
        fast, url1 = serve(make_handler(tps=400, ttft=0.02, usage=True))
        slow, url2 = serve(make_handler(tps=200, ttft=0.04, usage=False, wrong=("mult",)))
        seen = []
        try:
            v = core.run([{"name": "Fast", "url": url1, "model": "m1"}, {"name": "Slow", "url": url2, "model": "m2"}], "quick",
                         progress=lambda *a: seen.append(a))
        finally:
            fast.shutdown(); slow.shutdown()
        a, b = v["engines"]
        self.assertGreater(a["gen_tps"], b["gen_tps"])
        self.assertEqual(a["right"], 25)
        self.assertEqual(b["right"], 24)
        self.assertEqual(v["mode"], "Quick")
        steps = [s[0] for s in seen]
        self.assertEqual(steps[0], 0)
        self.assertEqual(steps[-1], seen[-1][1], "progress reaches the total")
        self.assertEqual(steps, sorted(steps))
        self.assertTrue(any(s[3] == 1 for s in seen), "progress moves to the second engine")
        self.assertTrue(Path(v["folder"], "report.html").exists())
        self.assertEqual(core.past_runs()[0]["engines"], ["Fast", "Slow"])
        self.assertEqual(core.load_run(v["folder"])["engines"][0]["name"], "Fast")

    def test_sample_and_state(self):
        st = app.Api().get_state()
        self.assertNotIn("engines", st, "looking for engines is slow, so the window must not wait for it")
        self.assertEqual(len(app.Api().scan()["engines"]), 4)
        self.assertEqual(len(app.Api().open_sample()["engines"]), 2)

    def test_stop(self):
        srv, url = serve(make_handler(tps=400, ttft=0.02, usage=True))
        stop = threading.Event()
        stop.set()
        try:
            with self.assertRaises(KeyboardInterrupt):
                core.run([{"name": "A", "url": url, "model": "m"}], "quick", stop=stop)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()


class Meaning(unittest.TestCase):
    """The plain-language reading of a result."""

    def eng(self, name, tps, right=21, model="m", noise=None, gpu=None, long=True):
        sizes = [("short", tps, 0.4), ("medium", tps, 0.5)] + ([("long", tps * 0.95, 0.8)] if long else [])
        return {"name": name, "model": model, "gen_tps": tps, "ttft": 0.4, "right": right, "asked": 25, "noise_pct": noise,
                "gpu_peak_gb": gpu, "errors": [], "by_topic": {"code": [3, 3]},
                "by_size": [{"size": core.SIZE_NAMES[k], "key": k, "gen_tps": t, "ttft": w} for k, t, w in sizes]}

    def test_clear_winner_in_time_people_understand(self):
        x = core.explain({"mode": "Full", "engines": [self.eng("Ollama", 35.7), self.eng("LM Studio", 41.2)]})
        self.assertTrue(x["headline"].startswith("Use LM Studio. It's 15% faster than Ollama."))
        self.assertIn("ten-page report", x["headline"])
        self.assertTrue(any("one-page answer takes about 17 seconds" in l for l in x["lines"]))
        self.assertTrue(any(l.startswith("Both got 21 of 25 right") for l in x["lines"]))

    def test_inside_run_to_run_wobble_is_too_close_to_call(self):
        x = core.explain({"mode": "Full", "engines": [self.eng("A", 40.0, noise=9.0), self.eng("B", 37.5)]})
        self.assertTrue(x["headline"].startswith("Too close to call"))
        x = core.explain({"mode": "Full", "engines": [self.eng("A", 40.0), self.eng("B", 38.8)]})
        self.assertTrue(x["headline"].startswith("Too close to call"), "under 5% is always too close")

    def test_slow_full_card_quick_mode_suggestions(self):
        x = core.explain({"mode": "Quick", "engines": [self.eng("LM Studio", 9.0, gpu=11.5, long=False)]}, 12)
        self.assertIn("feels readable", x["headline"])
        nxt = " ".join(x["next"])
        self.assertIn("smaller version", nxt)
        self.assertIn("12 GB", nxt)
        self.assertIn("Full test", nxt)
        self.assertEqual(x["tasks"][0]["long"]["label"], "Not tested")

    def test_four_models_and_accuracy_difference(self):
        es = [self.eng("LM Studio", 41.2, 21, "qwen"), self.eng("Ollama", 35.7, 21, "qwen"),
              self.eng("llama.cpp", 48.2, 19, "q4"), self.eng("LM Studio", 22.1, 24, "gemma")]
        x = core.explain({"mode": "Full", "engines": es})
        self.assertTrue(x["headline"].startswith("Use llama.cpp"))
        self.assertIn("LM Studio (gemma) got more answers right", x["headline"])
        self.assertEqual(core.names(es)[0], "LM Studio (qwen)")
        self.assertEqual(core.names(es)[1], "Ollama")
        self.assertEqual(len(x["tasks"]), 4)

    def test_a_thinker_loses_to_a_slower_typist(self):
        """Same questions: one types faster but thinks for 30 seconds first."""
        thinker, plain = dict(self.eng("LM Studio", 45.0), wait=30.4), dict(self.eng("Ollama", 35.0), wait=0.4)
        x = core.explain({"mode": "Full", "engines": [thinker, plain]})
        self.assertTrue(x["headline"].startswith("Use Ollama."), x["headline"])
        self.assertIn("thinking time included", x["headline"])
        self.assertEqual(next(t for t in x["tasks"] if t["name"] == "LM Studio")["chat"]["label"], "Thinks first")

    def test_unfair_comparisons_are_called_out(self):
        a = dict(self.eng("LM Studio", 41.0), quant="Q8_0")
        b = dict(self.eng("Ollama", 9.0), quant="Q4_K_M", gpu_share=0.6, crowded_gb=8.8)
        c = dict(self.eng("llama.cpp", 1.0), gen_tps=None, errors=["warm-up: connection refused"])
        fair = " ".join(core.explain({"mode": "Full", "engines": [a, b, c]})["fair"])
        for bit in ("Not like for like", "Only 60%", "8.8 GB", "llama.cpp didn't finish: warm-up"):
            self.assertIn(bit, fair)

    def test_slow_models_are_not_called_faster_than_reading(self):
        self.assertIn("slower than you read", core.explain({"mode": "Quick", "engines": [self.eng("A", 2.0)]})["headline"])

    def test_sample_and_preview_data_agree(self):
        import json
        demo = json.loads((HERE / "ui" / "demo.json").read_text(encoding="utf-8"))
        self.assertEqual(demo["2"]["explain"], core.sample_run(12)["explain"])
        self.assertEqual([len(demo[k]["engines"]) for k in "1234"], [1, 2, 3, 4])


class Launch(unittest.TestCase):
    def test_nothing_public_for_the_window_library_to_walk(self):
        """pywebview scans public attributes when the window opens. A window object there froze every launch."""
        api = app.Api()
        api._window = object()
        import inspect
        for name in dir(api):
            if name.startswith("_"):
                continue
            v = getattr(api, name)
            self.assertTrue(inspect.ismethod(v) or type(v).__module__ == "builtins", f"{name} would be scanned at launch")
