"""Tests with fake OpenAI-compatible servers, so no real model is needed."""
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from showdown.bench import Target, run_all  # noqa: E402
from showdown.client import stream_chat  # noqa: E402
from showdown.quality import QUESTIONS, grade  # noqa: E402
from showdown.report import write_all  # noqa: E402
from showdown.cli import main, parse_target  # noqa: E402

RIGHT = {
    "mult": "391", "add": "6912", "pct": "30", "pow": "1024", "sqrt": "12", "km": "3500", "compare": "9.9", "time": "17:15",
    "youngest": "Carol", "prime": "Yes", "letters": "3", "leap": "366", "capital": "Canberra", "gold": "Au", "hexagon": "6",
    "spanish": "Gracias", "py_len": "11", "py_sum": "10", "py_list": "[3, 2, 1]", "json": '{"name": "Maria", "age": 34}',
    "email": "help@example.org", "upper": "BANANA", "sort": "3, 7, 19, 42", "three": "Blue, vast, bright", "short": "The meeting is now on Friday.",
}
WRONG = {"mult": "381", "add": "6912 or 6812 or 6712 or 6612", "capital": "Sydney", "json": "name: Maria, age: 34",
         "three": "It is blue and vast", "short": "The meeting has been moved and it will now be held on Friday instead."}
BY_TEXT = {q[2]: q[0] for q in QUESTIONS}


def make_handler(tps, ttft, usage, wrong=(), think=False):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass
        def do_GET(self):
            b = json.dumps({"data": [{"id": "test-model"}, {"id": "nomic-embed"}]}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            q = BY_TEXT.get(body["messages"][-1]["content"])
            if q:
                text = WRONG[q] if q in wrong else RIGHT[q]
                pieces = (["<think>", "hmm", "</think>"] if think else []) + [text]
            else:
                pieces = [f"w{i} " for i in range(body["max_tokens"])]
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Connection", "close"); self.end_headers()
            time.sleep(ttft)
            for p in pieces:
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': p}}]})}\n\n".encode()); self.wfile.flush()
                time.sleep(1 / tps)
            if usage:
                prompt_tokens = len(body["messages"][-1]["content"]) // 4
                self.wfile.write(f"data: {json.dumps({'choices': [], 'usage': {'prompt_tokens': prompt_tokens, 'completion_tokens': len(pieces)}})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
    return H


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}/v1"


class Showdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fast, cls.fast_url = serve(make_handler(tps=100, ttft=0.05, usage=True))
        cls.slow, cls.slow_url = serve(make_handler(tps=40, ttft=0.2, usage=False, wrong=set(WRONG), think=True))

    @classmethod
    def tearDownClass(cls):
        cls.fast.shutdown(); cls.slow.shutdown()

    def test_grader_accepts_right_and_rejects_wrong(self):
        for qid, _, _, check, expected in QUESTIONS:
            with self.subTest(q=qid):
                self.assertTrue(grade(check, expected, RIGHT[qid]), RIGHT[qid])
                if qid in WRONG:
                    self.assertFalse(grade(check, expected, WRONG[qid]), WRONG[qid])
        self.assertTrue(grade("number", 391, "391."))
        self.assertTrue(grade("number", 6912, "6,912"))
        self.assertFalse(grade("word", "yes", "No, it is not"))

    def test_timing_matches_the_server(self):
        t = stream_chat(self.fast_url, "test-model", [{"role": "user", "content": "x" * 400}], max_tokens=40)
        self.assertFalse(t.tokens_counted)
        self.assertEqual(t.output_tokens, 40)
        self.assertEqual(t.prompt_tokens, 100)
        self.assertAlmostEqual(t.ttft, 0.05, delta=0.05)
        self.assertAlmostEqual(t.gen_tps, 100, delta=25)
        s = stream_chat(self.slow_url, "test-model", [{"role": "user", "content": "x"}], max_tokens=20)
        self.assertTrue(s.tokens_counted)  # no usage from this server, so pieces were counted
        self.assertEqual(s.output_tokens, 20)
        self.assertAlmostEqual(s.gen_tps, 40, delta=10)
        bad = stream_chat("http://127.0.0.1:9/v1", "m", [{"role": "user", "content": "x"}])
        self.assertTrue(bad.error)

    def test_full_run_and_reports(self):
        logs = []
        data = run_all([Target("Fast", self.fast_url, "test-model"), Target("Slow", self.slow_url, "test-model")],
                       runs=2, max_tokens=24, sizes=("short", "long"), log=logs.append)
        fast, slow = data["summary"]
        self.assertEqual(fast["quality_pct"], 100.0)
        self.assertEqual(slow["quality_pct"], round(100 * (len(QUESTIONS) - len(WRONG)) / len(QUESTIONS), 1))
        self.assertGreater(fast["gen_tps"], slow["gen_tps"] * 1.6)
        self.assertLess(fast["ttft_long"], slow["ttft_long"])
        self.assertIsNotNone(fast["prompt_tps_long"])
        self.assertIsNone(slow["prompt_tps_long"])  # no token counts from that server
        self.assertEqual(slow["quality_by_category"]["math"], round(100 * 4 / 6))
        self.assertEqual(len(data["results"][0]["speed"]["short"]["runs"]), 2)
        with tempfile.TemporaryDirectory() as d:
            paths = write_all(Path(d), data, "Test report")
            page = paths["html"].read_text()
            self.assertIn("Writing speed", page)
            self.assertIn("<svg", page)
            self.assertIn("Sydney", page)  # the wrong answer is shown
            self.assertEqual(len(paths["csv"].read_text().strip().splitlines()), 3)
            self.assertEqual(json.loads(paths["json"].read_text())["summary"][0]["engine"], "Fast")
            if "xlsx" in paths:
                import openpyxl
                wb = openpyxl.load_workbook(paths["xlsx"])
                self.assertEqual(wb.sheetnames, ["Summary", "Quality", "Runs"])
                self.assertEqual(wb["Runs"].max_row, 1 + 2 * 2 * 2)

    def test_cli(self):
        self.assertEqual(parse_target("LM Studio=http://localhost:1234/v1@qwen3-8b").model, "qwen3-8b")
        self.assertEqual(parse_target("Ollama@qwen3:30b").url, "http://localhost:11434/v1")
        with tempfile.TemporaryDirectory() as d:
            code = main(["run", "--target", f"Fast={self.fast_url}@test-model", "--quick", "--skip-quality", "--max-tokens", "10", "--out", d])
            self.assertEqual(code, 0)
            self.assertTrue((Path(d) / "report.html").exists())
            self.assertEqual(main(["run", "--target", "Dead=http://127.0.0.1:9/v1@m", "--quick", "--out", d]), 2)
        self.assertEqual(main(["run"]), 1)


class App(unittest.TestCase):
    def test_double_click_flow(self):
        import os
        import app
        os.environ["NO_PAUSE"] = os.environ["NO_OPEN"] = "1"
        srv, url = serve(make_handler(tps=200, ttft=0.01, usage=True))
        try:
            with tempfile.TemporaryDirectory() as d:
                cwd = os.getcwd(); os.chdir(d)
                try:
                    # pretend only our fake engine is running; real ports are empty in tests
                    import showdown.client as c
                    saved = dict(c.KNOWN); c.KNOWN.clear()
                    try:
                        self.assertEqual(app.main({"Fake": url}), 0)
                        self.assertEqual(app.main({}), 1)
                    finally:
                        c.KNOWN.update(saved)
                    reports = list(Path(d, "Dyno results").glob("*/report.html"))
                    self.assertEqual(len(reports), 1)
                finally:
                    os.chdir(cwd)
        finally:
            srv.shutdown()


class Fairness(unittest.TestCase):
    """An engine that behaves like real ones: it caches prompts, holds memory and can think first."""

    def engine(self, think_s=0.0):
        seen, calls = [], []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def reply(self, obj, code=200):
                b = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            def do_GET(self):
                if self.path == "/api/ps":
                    return self.reply({"models": [{"name": "test-model", "size": 1000, "size_vram": 600}]})
                self.reply({"data": [{"id": "test-model"}]})
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                calls.append((self.path, body))
                if self.path == "/api/show":
                    return self.reply({"details": {"quantization_level": "Q4_K_M", "parameter_size": "14.8B"}})
                if self.path == "/api/generate":
                    return self.reply({"done": True, "done_reason": "unload"})
                prompt = body["messages"][-1]["content"]
                cached = any(prompt[:40] == p[:40] for p in seen)
                seen.append(prompt)
                time.sleep(0.0 if cached else 0.12)
                self.send_response(200); self.send_header("Connection", "close"); self.end_headers()
                def say(**d):
                    self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}]})}\n\n".encode()); self.wfile.flush()
                try:
                    if think_s:
                        say(reasoning_content="hmm"); time.sleep(think_s)
                    for i in range(20):
                        say(content=f"w{i} "); time.sleep(0.004)
                    self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
                except OSError:
                    calls.append(("hung up", None))
        s, url = serve(H)
        self.addCleanup(s.shutdown)
        return url, calls

    def test_repeat_runs_are_not_answered_from_cache(self):
        url, calls = self.engine()
        r = run_all([Target("Ollama", url, "test-model")], runs=3, sizes=("medium",), max_tokens=20, quality=False, log=lambda *_: None)
        waits = [x["ttft"] for x in r["results"][0]["speed"]["medium"]["runs"]]
        self.assertTrue(all(w > 0.1 for w in waits), f"a cached prompt would answer at once: {waits}")

    def test_others_are_unloaded_and_the_file_is_known(self):
        a, calls_a = self.engine()
        b, calls_b = self.engine()
        r = run_all([Target("Ollama", a, "test-model"), Target("Ollama", b, "test-model")], runs=1, sizes=("short",), quality=False, log=lambda *_: None)
        self.assertEqual([c[1] for c in calls_a if c[0] == "/api/generate"], [{"model": "test-model", "keep_alive": 0}])
        self.assertEqual(calls_b[0][0], "/api/generate", "the second engine lets go before the first is tested")
        self.assertEqual((r["summary"][0]["quant"], r["summary"][0]["gpu_share"]), ("Q4_K_M", 0.6))

    def test_thinking_counts_as_waiting(self):
        url, _ = self.engine(think_s=0.3)
        t = stream_chat(url, "test-model", [{"role": "user", "content": "hi"}])
        self.assertLess(t.ttft, 0.25)
        self.assertGreater(t.answer_at, 0.35)
        self.assertEqual(t.finish, "stop")

    def test_stop_cuts_a_reply_short(self):
        url, _ = self.engine()
        ev = threading.Event(); ev.set()
        t0 = time.time()
        with self.assertRaises(KeyboardInterrupt):
            stream_chat(url, "test-model", [{"role": "user", "content": "hi"}], stop=ev)
        self.assertLess(time.time() - t0, 0.5)

    def test_localhost_goes_straight_to_ipv4(self):
        url, _ = self.engine()
        self.assertEqual(stream_chat(url.replace("127.0.0.1", "localhost"), "test-model", [{"role": "user", "content": "hi"}]).error, "")


if __name__ == "__main__":
    unittest.main()
