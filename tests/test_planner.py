"""Predicting: the Python planner against the website's, finding and matching files, Hugging Face links and learning.

Reader tests need the sample files: python tools/make_samples.py /tmp/gguf-samples
"""
import json
import math
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from showdown import computer, gguf, library, plan, predict  # noqa: E402
from showdown.learn import Learner, mid  # noqa: E402

ANSWERS = json.loads((Path(__file__).parent / "planner-answers.json").read_text(encoding="utf-8"))
SAMPLES = Path(os.environ.get("GGUF_SAMPLES", "/tmp/gguf-samples"))
have_samples = unittest.skipUnless((SAMPLES / "moe-30b.gguf").exists(), "sample files not built")


class Planner(unittest.TestCase):
    def same(self, a, b, what):
        if isinstance(b, (int, float)) and not isinstance(b, bool):
            self.assertTrue(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6), f"{what}: {a} vs {b}")
        else:
            self.assertEqual(a, b, what)

    def test_same_answers_as_the_website(self):
        for name, m in ANSWERS["models"].items():
            for pc, hw in ANSWERS["computers"].items():
                got, want = plan.plan(m, hw), ANSWERS["plans"][f"{name}|{pc}"]
                self.same(got["maxContext"], want["maxContext"], (name, pc))
                self.assertEqual(got["best"] and got["best"]["key"], want["best"])
                self.assertEqual(len(got["ways"]), len(want["ways"]))
                for g, w in zip(got["ways"], want["ways"]):
                    for k in ("key", "ok", "note"):
                        self.assertEqual(g[k], w[k], (name, pc))
                    for k, v in w["place"].items():
                        self.same(g["place"][k], v, (name, pc, k))
                    self.assertEqual(g["tps"] is None, w["tps"] is None)
                    for x, y in zip(g["tps"] or [], w["tps"] or []):
                        self.same(x, y, (name, pc, g["key"]))
                for g, w in zip(plan.sizes(m, hw), ANSWERS["sizes"][f"{name}|{pc}"]):
                    self.assertEqual((g["name"], g["best"] and g["best"]["key"]), (w["name"], w["best"]))
        self.assertEqual([list(g) for g in plan.GPUS], ANSWERS["gpus"])

    def test_numbers_from_a_model_page(self):
        for name, want in ANSWERS["models"].items():
            if name.startswith("numbers"):
                got = plan.from_numbers(*map(float, name.split()[1:]))
                for k in ("weightBytes", "expertBytes", "expertUsed", "kvPerToken", "name", "moe"):
                    self.same(got[k], want[k], (name, k))

    @have_samples
    def test_reads_files_like_the_website(self):
        for name, first in (("small", "small.gguf"), ("moe-30b", "moe-30b.gguf"), ("dense-8b", "dense-8b-00001-of-00002.gguf")):
            got = gguf.summarize([gguf.read(SAMPLES / p) for p in gguf.parts_of(first)])
            for k, v in got.items():
                if k in ANSWERS["models"][name]:
                    self.same(v, ANSWERS["models"][name][k], (name, k))

    @have_samples
    def test_missing_parts_and_damaged_files_are_explained(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x-00001-of-00002.gguf"
            p.write_bytes(b"GGUF")
            with self.assertRaisesRegex(ValueError, "comes in 2 parts and 1 is missing"):
                library.open_model(p)
            q = Path(d) / "y.gguf"
            for data, says in ((b"", "isn't a GGUF"), (b"PK\x03\x04" * 9, "isn't a GGUF"), ((SAMPLES / "small.gguf").read_bytes()[:100_000], "ends before")):
                q.write_bytes(data)
                with self.assertRaisesRegex(ValueError, says):
                    library.open_model(q)

    def test_plain_words(self):
        m, none = plan.from_numbers(8, 8, 4.89), Learner([])
        yes = predict.predict(m, {}, none)["words"]
        self.assertEqual(yes["answer"], "yes")
        self.assertIn("faster than you can read", yes["line"])
        cpu = predict.predict(m, {"vramGB": 0, "gpuBW": 1}, none)
        self.assertEqual((cpu["best"], cpu["words"]["headline"]), ("cpu", "Yes, on the processor alone."))
        big = predict.predict(plan.from_numbers(70, 70, 4.89), {}, none)["words"]
        self.assertEqual(big["answer"], "barely")
        no = predict.predict(m, {"ctx": 2_000_000}, none)["words"]
        self.assertEqual(no["answer"], "no")


class Library(unittest.TestCase):
    def files(self, *names):
        return [library._entry(n, Path(n + ".gguf"), 1, "LM Studio") for n in names]

    def test_which_file_is_running(self):
        f = self.files("Qwen3-14B-Q4_K_M", "Qwen3-14B-Q8_0", "gemma-3-12b-it-Q4_K_M", "Qwen3-14B-Coder-Q4_K_M")
        name = lambda *a, **k: (library.match(*a, **k) or {}).get("name")  # noqa: E731
        self.assertEqual(name("LM Studio", "qwen/qwen3-14b", f, "Q8_0"), "Qwen3-14B-Q8_0")
        self.assertEqual(name("LM Studio", "qwen3-14b@q4_k_m", f), "Qwen3-14B-Q4_K_M")
        self.assertEqual(name("LM Studio", "google/gemma-3-12b", f), "gemma-3-12b-it-Q4_K_M")
        self.assertIsNone(name("LM Studio", "qwen3-14b", f))           # two versions, and no way to tell which
        self.assertIsNone(name("LM Studio", "gemma-3-12b", f, "Q8_0"))  # a version that isn't here
        self.assertIsNone(name("LM Studio", "mistral-7b", f))

    def test_finds_ollama_and_lm_studio_models(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "blobs").mkdir()
            (d / "blobs" / "sha256-ab").write_bytes(b"12345")
            for where in ("registry.ollama.ai/library/qwen3/14b", "hf.co/bartowski/x-GGUF/Q4_K_M", "registry.ollama.ai/me/mine/latest"):
                p = d / "manifests" / where
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:ab"}]}))
            (d / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / "broken").write_text("{")
            got = library.scan_ollama(d)
            self.assertEqual({f["name"] for f in got}, {"qwen3:14b", "hf.co/bartowski/x-GGUF:Q4_K_M", "me/mine:latest"})
            self.assertEqual(library.match("Ollama", "qwen3:14b", got)["bytes"], 5)
            self.assertEqual(library.match("Ollama", "me/mine", got)["name"], "me/mine:latest")
            m = d / "pub" / "repo"
            m.mkdir(parents=True)
            for f in ("a-Q4_K_M.gguf", "mmproj-a.gguf", "b-00001-of-00002.gguf", "b-00002-of-00002.gguf", "c-00001-of-00002.gguf"):
                (m / f).write_bytes(b"123")
            self.assertEqual({(f["name"], f["bytes"]) for f in library.scan_folder(d / "pub", "LM Studio")}, {("a-Q4_K_M", 3), ("b", 6)})

    def test_hugging_face_links(self):
        self.assertEqual(library.hf_parse("https://huggingface.co/Qwen/Qwen3-8B-GGUF"), ("Qwen/Qwen3-8B-GGUF", ""))
        self.assertEqual(library.hf_parse(" Qwen/Qwen3-8B-GGUF "), ("Qwen/Qwen3-8B-GGUF", ""))
        self.assertEqual(library.hf_parse("huggingface.co/a/b/blob/main/sub/x%20y.gguf?download=true"), ("a/b", "sub/x y.gguf"))
        for bad in ("qwen", "https://evil.com/a/b", "https://huggingface.co.evil.com/a/b", "../../etc", "https://huggingface.co/a/b/../../c"):
            with self.assertRaises(ValueError, msg=bad):
                library.hf_parse(bad)

    def test_hugging_face_list(self):
        rows = [{"type": "file", "path": p, "size": s} for p, s in (("README.md", 1), ("m-Q8_0.gguf", 9), ("m-Q4_K_M.gguf", 5), ("mmproj-m.gguf", 1), ("big/m-BF16-00001-of-00002.gguf", 8), ("big/m-BF16-00002-of-00002.gguf", 7))]
        with mock.patch.object(library, "_hf", return_value=json.dumps(rows).encode()):
            self.assertEqual([(f["quant"], f["bytes"]) for f in library.hf_files("a/b")], [("Q4_K_M", 5), ("Q8_0", 9), ("BF16", 15)])

    @have_samples
    def test_reads_a_header_over_the_web_without_the_model(self):
        size, asked = (SAMPLES / "small.gguf").stat().st_size, []

        def web(url, first=None):
            if "/api/" in url:
                return json.dumps([{"type": "file", "path": "small.gguf", "size": size}]).encode()
            asked.append(first)
            return (SAMPLES / "small.gguf").read_bytes()[:first]
        with mock.patch.object(library, "_hf", side_effect=web):
            self.assertEqual(library.hf_model("a/b", "small.gguf")["name"], "Tiny test model")
        self.assertEqual(asked[0], gguf.FIRST_READ)

    @unittest.skipUnless(os.environ.get("DYNO_LIVE"), "needs the internet")
    def test_the_real_hugging_face(self):
        f = library.hf_files("Qwen/Qwen3-8B-GGUF")
        self.assertIn("Q4_K_M", [x["quant"] for x in f])
        m = library.hf_model("Qwen/Qwen3-8B-GGUF", next(x["file"] for x in f if x["quant"] == "Q4_K_M"))
        self.assertEqual((m["arch"], m["layers"]), ("qwen3", 36))
        self.assertAlmostEqual(m["params"] / 1e9, 8.19, delta=0.05)
        self.assertLess(m["weightBytes"], next(x["bytes"] for x in f if x["quant"] == "Q4_K_M"))
        with self.assertRaises(library.Offline):
            library.hf_files("IseetPanja212/this-model-does-not-exist")


class Computer(unittest.TestCase):
    def test_graphics_cards(self):
        g = computer.read_gpu(["NVIDIA GeForce RTX 5070 Ti Laptop GPU", "12227", "4", "8"])
        self.assertEqual(g, {"name": "RTX 5070 Ti Laptop GPU", "total_gb": 11.9, "speed": 672, "link": 15.8})
        self.assertIsNone(computer.read_gpu(["NVIDIA GeForce RTX 3060", "8192", "[N/A]", "[N/A]"])["speed"])  # the 8 GB one is slower
        self.assertIsNone(computer.match_gpu("NVIDIA GeForce RTX 4080 SUPER"))

    def test_memory_sticks(self):
        self.assertEqual(computer.read_sticks('[{"ConfiguredClockSpeed":5600,"DataWidth":64},{"ConfiguredClockSpeed":5600,"DataWidth":64}]')["speed"], 89.6)
        self.assertEqual(computer.read_sticks('{"ConfiguredClockSpeed":3200,"DataWidth":64}')["speed"], 25.6)
        self.assertEqual(computer.read_sticks('[{"ConfiguredClockSpeed":null,"Speed":4800,"DataWidth":64},{"Speed":4800,"DataWidth":64},{"Speed":4800,"DataWidth":64},{"Speed":4800,"DataWidth":64}]')["speed"], 76.8)
        for junk in ("", "null", "[]", '{"ConfiguredClockSpeed":0}', '{"Speed":1,"DataWidth":64}'):
            self.assertIsNone(computer.read_sticks(junk))


def test_point(i, guess, measured, slow=0.0, active=8e9):
    return {"key": str(i), "guess": [guess * 0.8, guess * 1.25], "measured": measured, "slow": slow, "active": active}


class Learning(unittest.TestCase):
    def test_nothing_changes_before_the_first_test(self):
        self.assertEqual(Learner([]).adjust([10, 20], 0, 8e9), [10, 20])

    def test_leans_toward_the_tests_without_jumping_to_them(self):
        one = mid(Learner([test_point(1, 40, 28)]).adjust([32, 50], 0, 8e9))
        five = mid(Learner([test_point(i, 40 + i, (40 + i) * 0.7) for i in range(5)]).adjust([32, 50], 0, 8e9))
        self.assertTrue(28 < one < 40)
        self.assertTrue(27.5 < five < one)

    def test_repeats_count_once_and_odd_runs_are_left_out(self):
        self.assertEqual(Learner([test_point(1, 40, 30)] * 9).n, 1)
        odd = Learner([test_point(1, 40, 5)])  # the graphics card clearly wasn't being used
        self.assertEqual((odd.n, len(odd.odd), odd.on), (0, 1, False))

    def test_finds_a_real_pattern_on_unseen_models_and_ranges_are_honest(self):
        rng, better, inside, total = random.Random(7), 0, 0, 0
        for _ in range(150):  # 150 made-up computers, each off from the published speeds in its own way
            a, b = rng.gauss(0, 0.25), rng.gauss(0, 0.3)
            make = lambda i: (lambda g, s, z: test_point(i, g, g * math.exp(a + b * s + rng.gauss(0, 0.1)), s, z))(rng.uniform(3, 90), rng.choice([0, 0, rng.random()]), rng.uniform(2, 20) * 1e9)  # noqa: E731
            learner = Learner([make(i) for i in range(6)])
            for t in (make(100 + i) for i in range(5)):
                lo, hi = learner.adjust(t["guess"], t["slow"], t["active"])
                better += abs(math.log(t["measured"] / mid([lo, hi]))) < abs(math.log(t["measured"] / mid(t["guess"])))
                inside += lo <= t["measured"] <= hi
                total += 1
        self.assertGreater(better / total, 0.65)
        self.assertTrue(0.72 < inside / total < 0.92, inside / total)  # built to hold about 8 in 10

    def test_stays_off_when_it_does_not_help(self):
        off = Learner([test_point(1, 40, 24), test_point(2, 40, 66), test_point(3, 41, 24), test_point(4, 39, 66)])
        self.assertFalse(off.on)
        self.assertEqual(off.adjust([10, 20], 0, 8e9), [10, 20])


if __name__ == "__main__":
    unittest.main()
