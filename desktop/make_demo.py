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

# the Predict screen: three models on a 12 GB laptop, with made-up tests to learn from
from showdown import plan, predict  # noqa: E402
from showdown.learn import Learner  # noqa: E402

HW = {**plan.DEFAULT_HW}


def named(name, arch, quant, total, active, bpw, layers, limit):
    return {**plan.from_numbers(total, active, bpw), "name": name, "arch": arch, "quant": quant, "layers": layers, "contextLength": limit, "manual": False,
            "kvPerToken": layers * 8 * 128 * 2 * 2}


MODELS = [named("Qwen3 14B Instruct", "qwen3", "Q4_K_M", 14.8, 14.8, 4.89, 40, 40960),
          named("Qwen3 30B A3B", "qwen3moe", "Q4_K_M", 30.5, 3.3, 4.89, 48, 262144),
          named("Qwen3 32B", "qwen3", "Q4_K_M", 32.8, 32.8, 4.89, 64, 40960)]
SMALL = [named("Qwen3 8B", "qwen3", "Q8_0", 8.2, 8.2, 8.5, 36, 40960), named("Gemma 3 12B", "gemma3", "Q4_K_M", 11.8, 11.8, 4.89, 48, 131072),
         named("Llama 3.1 8B", "llama", "Q4_K_M", 8, 8, 4.89, 32, 131072)]
tests = []
for m, eng, share in ((SMALL[0], "LM Studio", 0.82), (SMALL[1], "LM Studio", 0.86), (SMALL[2], "Ollama", 0.8), (MODELS[2], "Ollama", 0.74), (MODELS[0], "LM Studio", 0.84)):
    w = predict.used_way(eng, m, {**HW, "ctx": 4096}, None)
    tests.append({"key": m["name"], "name": f"{m['name']} in {eng}", "guess": w["tps"], "measured": round(share * (w["tps"][0] * w["tps"][1]) ** 0.5, 1), "slow": w["slow"], "active": w["active"]})
learner = Learner(tests)
files = [{"name": n, "path": f"C:\\models\\{i}", "bytes": int(b * 1024 ** 3), "source": src, "quant": q} for i, (n, b, src, q) in enumerate((
    ("Qwen3-14B-Instruct-Q4_K_M", 8.4, "LM Studio", "Q4_K_M"), ("Qwen3-30B-A3B-Q4_K_M", 17.3, "LM Studio", "Q4_K_M"), ("qwen3:32b", 18.8, "Ollama", "")))]
out["predict"] = {"setup": {"hw": HW, "found": {"vramGB": 12, "gpuBW": 672, "ramGB": 32, "ramBW": 89.6}, "changed": [], "gpu": {"name": "RTX 5070 Ti Laptop GPU", "total_gb": 12},
                            "learned": learner.card(), "files": files,
                            "options": {"gpus": plan.GPUS, "rams": core.RAMS, "ssds": core.SSDS, "ctx": core.CTX, "quants": plan.QUANTS}},
                  "guesses": [dict(predict.predict(m, HW, learner), source={"kind": "file", "path": files[i]["path"]}) for i, m in enumerate(MODELS)]}


def tidy(x):
    """Rounded, so the file is the same on every computer."""
    if isinstance(x, float):
        return float(f"{x:.6g}")
    return {k: tidy(v) for k, v in x.items()} if isinstance(x, dict) else [tidy(v) for v in x] if isinstance(x, (list, tuple)) else x


(HERE / "ui" / "demo.json").write_text(json.dumps(tidy(out), indent=1), encoding="utf-8")
print("wrote ui/demo.json")
