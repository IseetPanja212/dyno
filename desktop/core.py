"""Dyno's engine for the desktop window: find engines, run the bench with live progress, keep past runs.

No window code here, so it can be tested on its own.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
sys.path.append(str(HERE.parent))  # the showdown package in this repo

from showdown import bench, client, monitor  # noqa: E402
from showdown.quality import CATEGORIES, QUESTIONS  # noqa: E402
from showdown.report import write_all  # noqa: E402

MODES = {"quick": {"runs": 1, "sizes": ("short", "medium")}, "full": {"runs": 3, "sizes": ("short", "medium", "long")}}
MAX_BENCH = 4
HEADROOM = "https://iseetpanja212.github.io/model-fit-planner/"
SIZE_NAMES = {"short": "Short question", "medium": "Medium summary", "long": "Long document"}


def runs_dir() -> Path:
    d = Path(os.environ.get("DYNO_OUT") or Path.home() / "Documents" / "Dyno")
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    d = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "Dyno"
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings() -> dict:
    try:
        return json.loads((data_dir() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(s: dict) -> None:
    (data_dir() / "settings.json").write_text(json.dumps(s, indent=1), encoding="utf-8")


def detect() -> list[dict]:
    out = []
    for name, url in client.KNOWN.items():
        try:
            out.append({"name": name, "url": url, "up": True, "models": client.list_models(url)})
        except (OSError, ValueError):
            out.append({"name": name, "url": url, "up": False, "models": []})
    return out


def gpu_info() -> dict | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().splitlines()
        name, total = out[0].rsplit(",", 1)
        return {"name": name.strip().replace("NVIDIA GeForce ", ""), "total_gb": round(float(total) / 1024, 1)}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def view(data: dict, folder: str = "", gpu_total_gb: float | None = None) -> dict:
    """What the dashboard shows for one finished run, with the plain-language reading of it."""
    engines = []
    for res, s in zip(data["results"], data["summary"]):
        q = res.get("quality", [])
        sp = res.get("speed", {})
        spreads = [v["gen_tps_spread"] for v in sp.values() if v.get("gen_tps_spread") and v.get("gen_tps")]
        noise = max((round(100 * (b - a) / ((a + b) / 2), 1) for a, b in spreads), default=None)
        engines.append({
            "name": res["name"], "model": res["model"], "gen_tps": s["gen_tps"], "ttft": s["ttft_short"],
            "right": sum(x["passed"] for x in q), "asked": len(q),
            "by_size": [{"size": SIZE_NAMES[k], "key": k, "gen_tps": v.get("gen_tps"), "ttft": v.get("ttft")} for k, v in sp.items()],
            "by_topic": {c: [sum(x["passed"] for x in q if x["category"] == c), sum(x["category"] == c for x in q)] for c in CATEGORIES},
            "gpu_peak_gb": round(s["gpu_peak_mib"] / 1024, 1) if s.get("gpu_peak_mib") else None,
            "noise_pct": noise if (data.get("settings", {}).get("runs", 1) > 1) else None,
            "errors": res.get("errors", []),
        })
    mode = "Full" if data.get("settings", {}).get("runs", 1) > 1 else "Quick"
    v = {"started": data["started"], "mode": mode, "engines": engines, "folder": folder}
    v["explain"] = explain(v, gpu_total_gb)
    return v


# ---------- what the numbers mean
READ_TPS = 5.3          # people read about 240 words a minute; a token is about three quarters of a word
PAGE_TOKENS = 670       # one page, about 500 words
NOISE_FLOOR = 5.0       # under this, two engines are within normal run-to-run wobble


def feel(tps: float | None) -> str:
    if not tps:
        return "No reading"
    return "Instant" if tps >= 25 else "Comfortable" if tps >= 12 else "Readable" if tps >= 6 else "Slow"


def page_seconds(e: dict, size: str = "short") -> float | None:
    row = next((b for b in e["by_size"] if b["key"] == size), None) or {}
    tps, wait = row.get("gen_tps") or e["gen_tps"], row.get("ttft") or e["ttft"] or 0
    return round(PAGE_TOKENS / tps + wait, 1) if tps else None


def names(engines: list[dict]) -> list[str]:
    """Engine names, or engine and model when the same engine appears twice."""
    seen = [e["name"] for e in engines]
    return [f"{e['name']} ({e['model']})" if seen.count(e["name"]) > 1 else e["name"] for e in engines]


def _secs(x: float) -> str:
    if x >= 90:
        m, sec = divmod(round(x), 60)
        return f"{m} min {sec} s" if sec else f"{m} min"
    return f"{x:.0f} seconds" if x >= 10 else f"{x:.1f} seconds"


def explain(v: dict, gpu_total_gb: float | None = None) -> dict:
    es = [e for e in v["engines"] if e["gen_tps"]]
    if not es:
        return {"headline": "No engine finished the test.", "lines": [], "tasks": [], "next": ["Check the engines are running and a model is loaded, then test again."]}
    nm = dict(zip((id(e) for e in v["engines"]), names(v["engines"])))
    rank = sorted(es, key=lambda e: -e["gen_tps"])
    best = rank[0]
    lines, nxt = [], []

    if len(rank) == 1:
        x = best["gen_tps"] / READ_TPS
        headline = (f"{nm[id(best)]} feels {feel(best['gen_tps']).lower()}: a one-page answer takes about {_secs(page_seconds(best))}, "
                    f"{x:.0f} times faster than you read.")
    else:
        second = rank[1]
        gap = round(100 * (best["gen_tps"] / second["gen_tps"] - 1))
        noise = max([e["noise_pct"] for e in rank[:2] if e["noise_pct"] is not None] + [NOISE_FLOOR])
        both_fast = second["gen_tps"] >= 12
        ten = lambda e: _secs(10 * PAGE_TOKENS / e["gen_tps"])  # noqa: E731
        if gap < noise:
            headline = f"Too close to call: {nm[id(best)]} and {nm[id(second)]} are {gap}% apart, which is about how much one engine varies between runs."
            nxt.append("Speed won't decide this one, so use whichever app you prefer.")
        else:
            notice = (f"In chat you won't notice. On a ten-page report it's {ten(best)} against {ten(second)}." if both_fast
                      else "You'll notice it in everyday use.")
            headline = f"Use {nm[id(best)]}. It's {gap}% faster than {nm[id(second)]}. {notice}"
        for e in rank[2:]:
            lines.append(f"{nm[id(e)]} came in at {round(100 * (1 - e['gen_tps'] / best['gen_tps']))}% slower than {nm[id(best)]}.")

    for e in (rank if len(rank) > 1 else []):
        ps = page_seconds(e)
        lines.append(f"{nm[id(e)]}: a one-page answer takes about {_secs(ps)}. That's {e['gen_tps'] / READ_TPS:.0f} times faster than you read.")

    rights = [e["right"] for e in rank if e["asked"]]
    if len(rights) > 1:
        top = max(rank, key=lambda e: e["right"])
        if max(rights) - min(rights) >= 3:
            lines.append(f"{nm[id(top)]} got the most answers right, {top['right']} of {top['asked']}. Accuracy differs here, so check it matters more than speed.")
            if top is not best and len(rank) > 1:
                headline += f" If accuracy matters more, {nm[id(top)]} got more answers right."
        else:
            same = "All" if len(rights) > 2 else "Both"
            got = f"{same} got {rights[0]} of {rank[0]['asked']} right" if min(rights) == max(rights) else f"Answers right were close, {min(rights)} to {max(rights)} of {rank[0]['asked']}"
            lines.append(f"{got}, so speed is the real difference.")

    tasks = []
    for e in rank:
        long = next((b for b in e["by_size"] if b["key"] == "long"), None)
        code = e["by_topic"].get("code", [0, 0])
        tasks.append({
            "name": nm[id(e)],
            "chat": {"label": feel(e["gen_tps"]), "note": f"first word in {e['ttft']:.1f} s" if e["ttft"] is not None else ""},
            "long": ({"label": feel(long["gen_tps"]), "note": f"waits {long['ttft']:.1f} s before it starts"} if long and long.get("gen_tps")
                     else {"label": "Not tested", "note": "run a Full test"}),
            "code": {"label": ("Good" if code[0] == code[1] else "Mixed" if code[0] else "Poor") if code[1] else "Not tested",
                     "note": f"{code[0]} of {code[1]} code questions right" if code[1] else ""},
        })

    if best["gen_tps"] < 12:
        nxt.append("Try a smaller version of this model, like a Q4 file instead of Q8, or fewer parameters. Headroom shows what fits your graphics card.")
    full = [e for e in es if gpu_total_gb and e["gpu_peak_gb"] and e["gpu_peak_gb"] > 0.9 * gpu_total_gb]
    if full:
        nxt.append(f"The model nearly fills your {gpu_total_gb:g} GB of graphics memory. A smaller version leaves room for longer documents.")
    if v["mode"] == "Quick":
        nxt.append("Run a Full test for long documents and steadier numbers. It runs everything three times.")
    if len(es) == 1:
        nxt.append("Start a second engine with the same model, or add another model, to compare.")
    if len({e["model"] for e in es}) > 1 and len({e["name"] for e in es}) < len(es):
        nxt.append("These are different models, so answers right matters as much as speed.")
    nxt.append("Open Headroom to see which other models fit your graphics card before you download them.")
    return {"headline": headline, "lines": lines, "tasks": tasks, "next": nxt}


def past_runs(limit: int = 12) -> list[dict]:
    out = []
    for f in sorted(runs_dir().glob("*/results.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append({"folder": str(f.parent), "started": d["started"], "mode": "Full" if d.get("settings", {}).get("runs", 1) > 1 else "Quick",
                        "engines": [r["name"] for r in d["results"]]})
        except (OSError, ValueError, KeyError):
            continue
    return out


def load_run(folder: str, gpu_total_gb: float | None = None) -> dict:
    d = json.loads((Path(folder) / "results.json").read_text(encoding="utf-8"))
    return view(d, folder, gpu_total_gb)


def sample_run(gpu_total_gb: float | None = 12) -> dict:
    d = json.loads((HERE / "sample-run.json").read_text(encoding="utf-8"))
    return view(d, "", gpu_total_gb)


def run(targets: list[dict], mode: str, progress=None, stop=None, gpu_total_gb: float | None = None) -> dict:
    """Runs the bench. progress(step, total, text, engine_index, live_tps) is called as it goes."""
    m = MODES.get(mode, MODES["quick"])
    tgts = [bench.Target(t["name"], t["url"], t["model"]) for t in targets]
    per = 1 + m["runs"] * len(m["sizes"]) + len(QUESTIONS)
    total = per * len(tgts)
    state = {"step": 0, "engine": 0, "text": "Warming up"}
    original = bench.stream_chat

    nsp = m["runs"] * len(m["sizes"])

    def label(i: int) -> tuple[int, str]:
        """Which engine call number i (0-based) belongs to, and how to describe it."""
        e, local = min(i // per, len(tgts) - 1), i % per
        name = tgts[e].name
        if local == 0:
            return e, f"{name}: warming up"
        if local <= nsp:
            k = local - 1
            return e, f"{name}: {SIZE_NAMES[m['sizes'][k // m['runs']]].lower()}, run {k % m['runs'] + 1} of {m['runs']}"
        return e, f"{name}: question {local - nsp} of {len(QUESTIONS)}"

    def counted(*a, **k):
        if stop and stop.is_set():
            raise KeyboardInterrupt
        t = original(*a, **k)
        done_e, _ = label(state["step"])
        state["step"] += 1
        e, text = label(min(state["step"], total - 1))
        if progress:
            progress(state["step"], total, text if state["step"] < total else "Writing the report", done_e, t.gen_tps if t.gen_tps else None)
        return t

    def log(line: str):
        pass

    bench.stream_chat = counted
    try:
        if progress:
            progress(0, total, label(0)[1], 0, None)
        data = bench.run_all(tgts, runs=m["runs"], sizes=m["sizes"], quality=True, log=log)
    finally:
        bench.stream_chat = original
    folder = runs_dir() / time.strftime("%Y-%m-%d %H%M%S")
    write_all(folder, data, "Dyno")
    return view(data, str(folder), gpu_total_gb)
