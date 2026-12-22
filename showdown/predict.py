"""Ties the planner, the finished tests and this computer together: a guess before a test, and a comparison after it."""
from __future__ import annotations

from . import plan as planner
from .learn import ODD, Learner, mid

COMMON = ("gpu", "layers", "cpu", "cpumoe")  # ways LM Studio, Ollama and llama.cpp can run a model. "stream" needs Magnitude.
KEEP = ("name", "arch", "quant", "weightBytes", "expertBytes", "embedBytes", "bitsPerWeight", "moe", "expertCount", "expertUsed", "layers", "kvPerToken", "contextLength", "params")
DEFAULT_CTX = {"LM Studio": 4096, "Ollama": 4096}  # when the engine doesn't say


def used_way(engine: str, model: dict, hw: dict, share: float | None) -> dict | None:
    """How an engine most likely ran a model: all on the card if it fits, otherwise split. {key, tps, slow}, without learning."""
    p = planner.plan(model, hw)
    if share is not None and share < 0.98:
        tps, slow = planner.with_share(model, hw, share)
        return {"key": "layers", "tps": tps, "slow": slow, "active": p["active"]}
    ways = {w["key"]: w for w in p["ways"] if w["tps"]}
    order = ("gpu", "stream", "layers", "cpu") if engine == "Magnitude" else ("gpu", "layers", "cpu")
    w = next((ways[k] for k in order if k in ways), None)
    return {"key": w["key"], "tps": w["tps"], "slow": w["slow"], "active": p["active"]} if w else None


def test_from(res: dict, measured: float | None, hw: dict, gpu: str) -> dict | None:
    """One finished result as something to learn from. None if the file is unknown or it ran on another graphics card."""
    m = res.get("file")
    if not m or not measured or res.get("gpu", "") != gpu:
        return None
    ctx = res.get("ctx") or DEFAULT_CTX.get(res["name"]) or hw["ctx"]
    try:
        w = used_way(res["name"], m, {**hw, "ctx": ctx}, res.get("gpu_share"))
    except (KeyError, TypeError, ZeroDivisionError):
        return None
    if not w or w["key"] == "stream":
        return None
    return {"key": f"{res['name']}|{m['name']}|{m['quant']}|{w['key']}", "name": f"{res['model']} in {res['name']}", "guess": w["tps"],
            "measured": measured, "slow": w["slow"], "active": w["active"]}


def compare(t: dict | None, learner: Learner) -> dict | None:
    """What was guessed for a finished test, and whether the result makes sense."""
    if not t:
        return None
    lo, hi = learner.adjust(t["guess"], t["slow"], t["active"])
    r = t["measured"] / mid(t["guess"])
    return {"low": round(lo, 1), "high": round(hi, 1), "verdict": "inside" if lo <= t["measured"] <= hi else "below" if t["measured"] < lo else "above",
            "odd": "slow" if r < ODD[0] else "fast" if r > ODD[1] else ""}


def predict(model: dict, hw: dict, learner: Learner) -> dict:
    """Everything the Predict screen shows for one model."""
    p = planner.plan(model, hw)

    def learned(w, active):
        if not w or not w["tps"]:
            return None
        return learner.adjust(w["tps"], w["slow"], active) if w["key"] in COMMON else w["tps"]
    ways = [{**{k: w[k] for k in ("key", "label", "engines", "ok", "place", "note")}, "tps": learned(w, p["active"])} for w in p["ways"]]

    def pick(ws):
        ok = sorted((w for w in ws if w["tps"] and w["key"] in COMMON), key=lambda w: -mid(w["tps"]))
        return ok[0] if ok else next((w for w in ws if w["tps"]), None)
    best = pick(ways)
    stream = next((w for w in ways if w["key"] == "stream" and w["tps"]), None)
    sizes = []
    for bpw_name, bpw in planner.QUANTS:
        m = planner.resized(model, bpw)
        q = planner.plan(m, hw)
        b = pick([{**w, "tps": learned(w, q["active"])} for w in q["ways"]])
        sizes.append({"name": bpw_name, "bpw": bpw, "bytes": m["weightBytes"], "tps": b and b["tps"], "way": b and b["key"], "ok": b["ok"] if b else "no"})
    hw = p["hw"]
    return {"model": {k: model.get(k) for k in KEEP} | {"manual": bool(model.get("manual"))}, "ways": ways, "best": best and best["key"], "sizes": sizes,
            "kv": p["kv"], "active": p["active"], "maxContext": p["maxContext"], "ctx": hw["ctx"],
            "room": {"vram": max(0, hw["vramGB"] - hw["vramReserveGB"]) * planner.GiB, "ram": max(0, hw["ramGB"] - hw["ramReserveGB"]) * planner.GiB},
            "words": words(model, p, best, stream, sizes)}


def _rate(t: list[float]) -> str:
    f = lambda x: f"{x:.1f}" if x < 10 else f"{x:.0f}"  # noqa: E731
    return f"{f(t[0])} to {f(t[1])}"


def words(model: dict, p: dict, best: dict | None, stream: dict | None, sizes: list[dict]) -> dict:
    """The answer in plain language: will it run, how will it feel, and what to do about it."""
    hw = p["hw"]
    gb = planner.gb
    vram = max(0, hw["vramGB"] - hw["vramReserveGB"]) * planner.GiB
    need = model["weightBytes"] + p["kv"]
    smaller = next((s for s in sizes if s["bytes"] < model["weightBytes"] * 0.95 and s["way"] == "gpu"), None)
    tips = []
    if not best:
        run = next((s for s in sizes if s["tps"]), None)
        if run:
            tips.append(f"The {run['name']} version ({gb(run['bytes'])}) is the largest that would run.")
        tips.append("A shorter context needs less memory. Change it under Your computer.")
        return {"answer": "no", "headline": "No, it won't run on this computer.", "line": f"It needs {gb(need)} with its context, more than your memory can hold.", "tips": tips}
    m = mid(best["tps"])
    feel = ("faster than you can read" if m >= 8 else "about as fast as you read" if m >= 4.2 else "slower than you read")
    if best["key"] == "gpu":
        answer, headline = "yes", f"Yes, with {gb(vram - need)} of graphics memory to spare."
    elif best["ok"] == "ssd":
        answer, headline = "barely", "Barely. It's bigger than your memory."
    elif best["key"] == "cpu":
        answer = "partly"
        headline = "Yes, on the processor alone." if hw["vramGB"] <= 0 else "Yes, but on the processor. The context fills the graphics card."
    else:
        answer, headline = "partly", f"Yes, but it's {gb(need - vram)} too big for the graphics card alone."
    line = f"Expect {_rate(best['tps'])} tokens a second, {feel}."
    if best["ok"] == "ssd":
        line += " Part of it has to be read from the SSD for every word."
    elif best["key"] == "layers":
        line += " The part that doesn't fit runs on the processor, which slows the whole thing down."
    elif best["key"] == "cpumoe":
        line += " The rarely used parts sit in ordinary memory."
        tips.append('Turn on "offload experts" (or --n-cpu-moe in llama.cpp). Without it, this model runs slower than shown.')
    if best["key"] != "gpu" and smaller:
        tips.append(f"The {smaller['name']} version ({gb(smaller['bytes'])}) fits entirely on the card: {_rate(smaller['tps'])} tokens a second."
                    + (" Below about 3 bits, answers get noticeably worse." if smaller["bpw"] < 3.2 else ""))
    if stream and best["key"] != "gpu" and mid(stream["tps"]) > 1.25 * m:
        tips.append(f"Magnitude, an engine that streams the model in pieces, might reach {_rate(stream['tps'])}.")
    top = p["maxContext"]
    if best["key"] == "gpu" and model["kvPerToken"]:
        fits = int(_left(vram, model) // model["kvPerToken"])
        limit = min(fits, model.get("contextLength") or fits)
        tips.append(f"The context can go up to about {limit // 1000 * 1000:,} tokens and still fit." if limit >= 1000 else "There's no room for a longer context.")
    elif hw["vramGB"] <= 0 and top:
        tips.append(f"The context can go up to about {min(top, model.get('contextLength') or top) // 1000 * 1000:,} tokens.")
    return {"answer": answer, "headline": headline, "line": line, "tips": tips}


def _left(vram: float, model: dict) -> float:
    return max(0, vram - model["weightBytes"])
