"""Writes what the Windows app's Python predicts for a spread of models and computers, for site/tests/engine.test.js to compare."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from showdown import plan, predict, library  # noqa: E402
from showdown.learn import Learner  # noqa: E402
none, out = Learner([]), []
HW = [{}, {"vramGB": 0, "gpuBW": 1}, {"vramGB": 8, "gpuBW": 256, "ramGB": 16, "ramBW": 51.2}, {"vramGB": 24, "gpuBW": 1008, "ramGB": 64}, {"ctx": 131072}, {"vramGB": 6, "gpuBW": 192, "ramGB": 8, "ssdBW": 0.55}, {"vramGB": 1000, "gpuBW": 9000}]
for total, active, bpw in ((14, 14, 4.89), (30, 3, 4.89), (235, 22, 2.96), (8, 8, 8.5), (0.6, 0.6, 16), (671, 37, 1.75), (120, 5.1, 4.25)):
    m = plan.from_numbers(total, active, bpw)
    out += [{"n": [total, active, bpw], "hw": hw, "want": predict.predict({**m, **({"contextLength": 40960} if total == 14 else {})}, hw, none)} for hw in HW]
links = [[t, list(library.hf_parse(t))] for t in ("Qwen/Qwen3-8B-GGUF", "https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf", "hf.co/a/b", " <https://huggingface.co/a/b/tree/main/sub> ", "https://huggingface.co/a/b/resolve/main/dir/x-00001-of-00002.gguf?download=true")]
bad = []
for t in ("https://evil.com/a/b", "nope", "a/../b", "https://huggingface.co.evil.com/a/b"):
    try:
        library.hf_parse(t)
    except ValueError as e:
        bad.append([t, str(e)])
(ROOT / "site/tests/app-answers.json").write_text(json.dumps({"predict": out, "links": links, "bad": bad}), encoding="utf-8")
