"""Writes ui/demo.json: sample results with one to four models, for previewing the window in a browser."""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import core  # noqa: E402
from showdown.bench import summarize  # noqa: E402

base = json.loads((HERE / "sample-run.json").read_text(encoding="utf-8"))


def variant(src: dict, name: str, model: str, scale: float, fails: set) -> dict:
    r = copy.deepcopy(src)
    r.update(name=name, model=model)
    for v in r["speed"].values():
        v["gen_tps"] = round(v["gen_tps"] * scale, 1)
        v["ttft"] = round(v["ttft"] / scale, 2)
        for x in v["runs"]:
            x["gen_tps"] = v["gen_tps"]
    for q in r["quality"]:
        q["passed"] = q["id"] not in fails
    return r


extra = [variant(base["results"][0], "llama.cpp", "qwen3-14b-q4_k_m", 1.17, {"letters", "compare", "three", "short", "py_list", "json"}),
         variant(base["results"][1], "LM Studio", "gemma-3-12b", 0.62, {"letters", "time"})]
extra[1]["quant"] = "Q4_K_M"
extra[0]["quant"] = "Q4_K_M"
base["results"][0]["quant"], base["results"][1]["quant"] = "Q4_K_M", "Q4_K_M"
out = {}
for n in (1, 2, 3, 4):
    d = copy.deepcopy(base)
    d["results"] = (base["results"] + extra)[:n]
    d["summary"] = [summarize(r) for r in d["results"]]
    out[n] = core.view(d, "", 12)
(HERE / "ui" / "demo.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print("wrote ui/demo.json")
