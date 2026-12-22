"""Runs the speed and quality tests against one or more engine and model pairs."""
from __future__ import annotations

import secrets
import statistics
import time
from dataclasses import dataclass

from . import client
from .client import stream_chat
from .monitor import Monitor
from .quality import CATEGORIES, QUESTIONS, grade, messages


@dataclass
class Target:
    name: str
    url: str
    model: str

    @property
    def label(self) -> str:
        return f"{self.name} \u00b7 {self.model}"


def _document(words: int) -> str:
    """Deterministic filler text of roughly `words` words: a fictional project log."""
    teams = ["design", "data", "finance", "operations", "support", "legal", "facilities", "training"]
    lines, i = [], 0
    while sum(len(l.split()) for l in lines) < words:
        t = teams[i % len(teams)]
        lines.append(f"Week {i // len(teams) + 1}, {t} team: the {t} team finished {3 + i % 5} tasks, opened {1 + i % 4} new issues "
                     f"and reported that the vendor delivery for item {100 + i} is {'on time' if i % 3 else 'running late'}. "
                     f"Budget used so far is {40 + (i * 7) % 55} percent.")
        i += 1
    return "\n".join(lines)


SPEED_PROMPTS = {
    "short": "Write a 300-word explanation of why regular backups matter for a small business.",
    "medium": "Here is a project log.\n\n" + _document(700) + "\n\nWrite a 300-word status summary of this project for an executive.",
    "long": "Here is a project log.\n\n" + _document(2800) + "\n\nWrite a 300-word status summary of this project for an executive.",
}


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def run_target(target: Target, runs: int = 3, max_tokens: int = 256, sizes=("short", "medium", "long"),
               quality: bool = True, quality_max_tokens: int = 1024, log=print, tag: str = "") -> dict:
    res = {"name": target.name, "url": target.url, "model": target.model, "errors": [], "speed": {}, "quality": [],
           **client.model_info(target.name, target.url, target.model)}
    tag = tag or secrets.token_hex(3)
    with Monitor() as mon:
        # First request includes loading the model if it isn't loaded yet.
        log(f"  warming up {target.label}...")
        warm = stream_chat(target.url, target.model, [{"role": "user", "content": "Say hello."}], max_tokens=16)
        if warm.error and client.load(target.name, target.url, target.model):  # loading on demand is off, so load it and try once more
            warm = client.stream_chat(target.url, target.model, [{"role": "user", "content": "Say hello."}], max_tokens=16)
        res["cold_start_s"] = round(warm.total, 2)
        res["gpu_share"] = client.gpu_share(target.name, target.url, target.model)
        res["ctx"] = client.loaded_context(target.name, target.url, target.model)
        if warm.error:
            res["errors"].append(f"warm-up: {warm.error}")
            res["memory"] = mon.summary()
            return res

        for size in sizes:
            rows = []
            for i in range(runs):
                # Engines keep the start of recent prompts in a cache. A different first line each run makes them read it all again.
                prompt = f"Request {tag}-{size}-{i + 1}.\n\n{SPEED_PROMPTS[size]}"
                t = stream_chat(target.url, target.model, [{"role": "user", "content": prompt}], max_tokens=max_tokens)
                if t.error:
                    res["errors"].append(f"{size} run {i + 1}: {t.error}")
                    continue
                rows.append({"ttft": t.ttft, "gen_tps": t.gen_tps, "prompt_tps": t.prompt_tps, "tokens": t.output_tokens,
                             "prompt_tokens": t.prompt_tokens, "counted": t.tokens_counted, "total": t.total})
                log(f"  {size:<6} run {i + 1}: {t.gen_tps or 0:6.1f} tok/s, first token {t.ttft or 0:5.2f}s, {t.output_tokens} tokens")
            res["speed"][size] = {
                "runs": rows,
                "gen_tps": _med([r["gen_tps"] for r in rows]),
                "ttft": _med([r["ttft"] for r in rows]),
                "prompt_tps": _med([r["prompt_tps"] for r in rows]),
                "gen_tps_spread": (round(min(r["gen_tps"] for r in rows if r["gen_tps"]), 2), round(max(r["gen_tps"] for r in rows if r["gen_tps"]), 2))
                if any(r["gen_tps"] for r in rows) else None,
            }

        if quality:
            for qid, cat, q, check, expected in QUESTIONS:
                t = stream_chat(target.url, target.model, messages(q), max_tokens=quality_max_tokens)
                ok = not t.error and grade(check, expected, t.answer)
                res["quality"].append({"id": qid, "category": cat, "passed": ok, "answer": t.answer[:300], "seconds": round(t.total, 2), "error": t.error,
                                       "answer_at": round(t.answer_at, 2) if t.answer_at is not None else None,
                                       "ran_out": t.finish == "length" and not t.answer})
            passed = sum(q["passed"] for q in res["quality"])
            log(f"  quality: {passed}/{len(QUESTIONS)}")
    res["memory"] = mon.summary()
    return res


def summarize(res: dict) -> dict:
    sp = res.get("speed", {})
    q = res.get("quality", [])
    by_cat = {c: [x["passed"] for x in q if x["category"] == c] for c in CATEGORIES}
    gen = [v["gen_tps"] for v in sp.values() if v.get("gen_tps")]
    return {
        "label": f"{res['name']} \u00b7 {res['model']}",
        "engine": res["name"],
        "model": res["model"],
        "gen_tps": round(statistics.median(gen), 1) if gen else None,
        "gen_tps_short": sp.get("short", {}).get("gen_tps"),
        "gen_tps_long": sp.get("long", {}).get("gen_tps"),
        "ttft_short": sp.get("short", {}).get("ttft"),
        "ttft_long": sp.get("long", {}).get("ttft"),
        "prompt_tps_long": sp.get("long", {}).get("prompt_tps"),
        "cold_start_s": res.get("cold_start_s"),
        "quality_pct": round(100 * sum(x["passed"] for x in q) / len(q), 1) if q else None,
        "quality_by_category": {c: (round(100 * sum(v) / len(v)) if v else None) for c, v in by_cat.items()},
        "quant": res.get("quant", ""), "gpu_share": res.get("gpu_share"),
        "wait_s": _med([x.get("answer_at") for x in q]), "ran_out": sum(bool(x.get("ran_out")) for x in q),
        "gpu_start_mib": (res.get("memory") or {}).get("gpu_start_mib"),
        "gpu_peak_mib": (res.get("memory") or {}).get("gpu_peak_mib"),
        "ram_peak_gb": (res.get("memory") or {}).get("ram_peak_gb"),
        "errors": len(res.get("errors", [])),
    }


def run_all(targets: list[Target], on_target=None, isolate: bool = True, **kw) -> dict:
    """Tests each target in turn. With isolate, the other models are unloaded first, so each one gets the whole graphics card."""
    log = kw.get("log", print)
    started = time.strftime("%Y-%m-%d %H:%M")
    tag = secrets.token_hex(3)  # the same prompts for every engine, but new ones each time the bench runs
    results = []
    for i, t in enumerate(targets):
        if on_target:
            on_target(i)
        log(f"\n{t.label}  ({t.url})")
        if isolate and len(targets) > 1:
            freed = [client.unload(o.name, o.url, o.model) for o in targets if (o.url, o.model) != (t.url, t.model)]
            if any(freed):
                time.sleep(1.5)  # drivers take a moment to hand memory back
        results.append(run_target(t, tag=tag, **kw))
    return {"started": started, "results": results, "summary": [summarize(r) for r in results],
            "settings": {k: v for k, v in kw.items() if k != "log"}}
