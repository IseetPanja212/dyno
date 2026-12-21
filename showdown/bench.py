"""Runs the speed and quality tests against one or more engine and model pairs."""
from __future__ import annotations

import statistics
import time
from dataclasses import dataclass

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
               quality: bool = True, quality_max_tokens: int = 1024, log=print) -> dict:
    res = {"name": target.name, "url": target.url, "model": target.model, "errors": [], "speed": {}, "quality": []}
    with Monitor() as mon:
        # First request includes loading the model if it isn't loaded yet.
        log(f"  warming up {target.label}...")
        warm = stream_chat(target.url, target.model, [{"role": "user", "content": "Say hello."}], max_tokens=16)
        res["cold_start_s"] = round(warm.total, 2)
        if warm.error:
            res["errors"].append(f"warm-up: {warm.error}")
            res["memory"] = mon.summary()
            return res

        for size in sizes:
            rows = []
            for i in range(runs):
                t = stream_chat(target.url, target.model, [{"role": "user", "content": SPEED_PROMPTS[size]}], max_tokens=max_tokens)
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
                res["quality"].append({"id": qid, "category": cat, "passed": ok, "answer": t.answer[:300], "seconds": round(t.total, 2), "error": t.error})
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
        "gpu_peak_mib": (res.get("memory") or {}).get("gpu_peak_mib"),
        "ram_peak_gb": (res.get("memory") or {}).get("ram_peak_gb"),
        "errors": len(res.get("errors", [])),
    }


def run_all(targets: list[Target], **kw) -> dict:
    log = kw.get("log", print)
    started = time.strftime("%Y-%m-%d %H:%M")
    results = []
    for t in targets:
        log(f"\n{t.label}  ({t.url})")
        results.append(run_target(t, **kw))
    return {"started": started, "results": results, "summary": [summarize(r) for r in results],
            "settings": {k: v for k, v in kw.items() if k != "log"}}
