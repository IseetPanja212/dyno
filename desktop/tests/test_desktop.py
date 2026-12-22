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
        self.assertIn("engines", st)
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
