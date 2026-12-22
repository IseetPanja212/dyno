"""Dyno's engine for the desktop window: find engines, run the bench with live progress, keep past runs.

No window code here, so it can be tested on its own.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
sys.path.append(str(HERE.parent))  # the showdown package in this repo

from showdown import bench, client, computer, library, monitor, plan, predict  # noqa: E402
from showdown.learn import Learner  # noqa: E402
from showdown.quality import CATEGORIES, QUESTIONS  # noqa: E402
from showdown.report import write_all  # noqa: E402

MODES = {"quick": {"runs": 1, "sizes": ("short", "medium")}, "full": {"runs": 3, "sizes": ("short", "medium", "long")}}
MAX_BENCH = 4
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


_saving = threading.Lock()


def update_settings(**changes) -> dict:
    """Changes some settings and keeps the rest, even when two calls from the window arrive together."""
    with _saving:
        s = settings()
        s.update(changes)
        save_settings(s)
        return s


def listening(url: str, wait: float = 0.4) -> bool:
    """Whether anything answers at a local address. Windows can take seconds to say no, so don't wait for it."""
    port = int(re.search(r":(\d+)", url.split("//", 1)[1])[1])
    for host in ("127.0.0.1", "::1"):
        try:
            socket.create_connection((host, port), wait).close()
            return True
        except OSError:
            continue
    return False


def detect() -> list[dict]:
    def look(item):
        name, url = item
        try:
            if not listening(url):
                raise OSError("nothing there")
            return {"name": name, "url": url, "up": True, "models": client.list_models(url)}
        except (OSError, ValueError):
            return {"name": name, "url": url, "up": False, "models": []}

    with ThreadPoolExecutor(max_workers=4) as pool:  # all at once, so one that's off doesn't hold up the rest
        return list(pool.map(look, client.KNOWN.items()))


def gpu_info() -> dict | None:
    return computer.gpu()


# ---------- this computer, for predictions
RAMS = [["DDR5-6400, two sticks", 102.4], ["DDR5-5600, two sticks", 89.6], ["DDR5-4800, two sticks", 76.8], ["DDR5-5600, one stick", 44.8], ["DDR4-3200, two sticks", 51.2], ["DDR4-3200, one stick", 25.6]]
SSDS = [["PCIe 5.0 NVMe", 12], ["PCIe 4.0 NVMe", 7], ["PCIe 3.0 NVMe", 3.5], ["SATA SSD", 0.55], ["Hard drive", 0.15]]
CTX = [2048, 4096, 8192, 16384, 32768, 65536, 131072]
LIMITS = {"vramGB": (0, 1000), "gpuBW": (1, 10000), "ramGB": (1, 4096), "ramBW": (1, 2000), "ssdBW": (0.05, 50), "ctx": (512, 2_000_000)}


def look_at_computer(gpu: dict | None = None) -> dict:
    """What can be read from this computer, as planner settings. Memory speed takes a second or two to look up, so it's kept."""
    gpu = gpu if gpu is not None else gpu_info()
    found = {"vramGB": 0, "gpuBW": 1}
    if gpu:
        found = {"vramGB": gpu["total_gb"], **({"gpuBW": gpu["speed"]} if gpu.get("speed") else {}), **({"pcieBW": gpu["link"]} if gpu.get("link") else {})}
    ram = computer.ram_gb()
    if ram:
        found["ramGB"] = ram
        kept = settings().get("ram_speed") or {}
        if kept.get("ram") != ram:
            kept = {"ram": ram, **(computer.ram_speed() or {})}
            if kept.get("speed"):
                update_settings(ram_speed=kept)
        if kept.get("speed"):
            found["ramBW"] = kept["speed"]
    return found


def hardware(found: dict, s: dict | None = None) -> dict:
    """Planner settings: what the person typed, then what was found, then a typical PC."""
    mine = (settings() if s is None else s).get("hw") or {}
    return {**plan.DEFAULT_HW, **found, **clean_hw(mine)}


def clean_hw(patch: dict) -> dict:
    out = {}
    for k, v in (patch or {}).items():
        if k == "reuse" and v in plan.REUSE:
            out[k] = v
        elif k in LIMITS:
            try:
                out[k] = max(LIMITS[k][0], min(LIMITS[k][1], float(v)))
            except (TypeError, ValueError):
                continue
            if k == "ctx":
                out[k] = int(out[k])
    return out


def finished_tests(hw: dict, gpu: str, skip: str = "") -> list[dict]:
    """Every saved test of a known file on this graphics card, for learning from. Oldest first."""
    out = []
    for f in sorted(runs_dir().glob("*/results.json"), key=lambda p: p.parent.name)[-200:]:
        if str(f.parent) == skip:
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out += [t for r, s in zip(d["results"], d["summary"]) if (t := predict.test_from(r, s.get("gen_tps"), hw, gpu))]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def name_files(data: dict, targets: list[dict], files: list[dict], hw: dict, gpu: str) -> None:
    """Notes which file each engine ran and how the result compares with the guess, so later guesses can learn from it."""
    learner = Learner(finished_tests(hw, gpu))
    for res, s, t in zip(data["results"], data["summary"], targets):
        f = library.match(res["name"], res["model"], files, res.get("quant") or "", t["url"])
        if not f:
            continue
        try:
            m = library.open_model(f["path"])
        except (OSError, ValueError):
            continue
        res["file"] = {k: m[k] for k in predict.KEEP}
        res["gpu"] = gpu
        res["guess"] = predict.compare(predict.test_from(res, s.get("gen_tps"), hw, gpu), learner)


def view(data: dict, folder: str = "", gpu_total_gb: float | None = None) -> dict:
    """What the dashboard shows for one finished run, with the plain-language reading of it."""
    engines = []
    starts = [s["gpu_start_mib"] for s in data["summary"] if s.get("gpu_start_mib")]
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
            "errors": res.get("errors", []), "guess": res.get("guess"),
            "quant": s.get("quant") or "", "gpu_share": s.get("gpu_share"), "wait": s.get("wait_s"), "ran_out": s.get("ran_out") or 0,
            # graphics memory something else was holding when this one started
            "crowded_gb": round((s["gpu_start_mib"] - min(starts)) / 1024, 1) if starts and s.get("gpu_start_mib") else 0,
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
    return round(PAGE_TOKENS / tps + wait + thinking(e), 1) if tps else None


THINKS = 2.0  # seconds before the answer starts, over and above the first word, that count as thinking


def thinking(e: dict) -> float:
    """Seconds the model spends thinking before it answers a short question."""
    extra = (e.get("wait") or 0) - (e["ttft"] or 0)
    return round(extra, 1) if extra >= THINKS else 0


def pace(tps: float) -> str:
    x = tps / READ_TPS
    return f"{x:.0f} times faster than you read" if x >= 1.5 else "about as fast as you read" if x >= 0.8 else "slower than you read"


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
        return {"headline": "No engine finished the test.", "lines": [], "fair": [f"{e['name']}: {e['errors'][0]}" for e in v["engines"] if e["errors"]], "tasks": [], "next": ["Check the engines are running and a model is loaded, then test again."]}
    nm = dict(zip((id(e) for e in v["engines"]), names(v["engines"])))
    # when a model thinks first, the time you wait matters more than how fast it types
    slow_start = any(thinking(e) for e in es)
    rank = sorted(es, key=(lambda e: page_seconds(e)) if slow_start else (lambda e: -e["gen_tps"]))
    best = rank[0]
    lines, nxt = [], []

    if len(rank) == 1:
        headline = (f"{nm[id(best)]} feels {feel(best['gen_tps']).lower()}: a one-page answer takes about {_secs(page_seconds(best))}, "
                    f"{pace(best['gen_tps'])}.")
    else:
        second = rank[1]
        gap = round(100 * ((page_seconds(second) / page_seconds(best) if slow_start else best["gen_tps"] / second["gen_tps"]) - 1))
        noise = max([e["noise_pct"] for e in rank[:2] if e["noise_pct"] is not None] + [NOISE_FLOOR])
        both_fast = second["gen_tps"] >= 12 and not slow_start
        ten = lambda e: _secs(10 * PAGE_TOKENS / e["gen_tps"])  # noqa: E731
        if gap < noise:
            headline = f"Too close to call: {nm[id(best)]} and {nm[id(second)]} are {gap}% apart, which is about how much one engine varies between runs."
            nxt.append("Speed won't decide this one, so use whichever app you prefer.")
        else:
            notice = (f"In chat you won't notice. On a ten-page report it's {ten(best)} against {ten(second)}." if both_fast
                      else "You'll notice it in everyday use.")
            if slow_start:
                notice = f"A one-page answer is ready in {_secs(page_seconds(best))} against {_secs(page_seconds(second))}, thinking time included."
            headline = f"Use {nm[id(best)]}. It's {gap}% faster than {nm[id(second)]}. {notice}"
        for e in rank[2:]:
            behind = (page_seconds(e) / page_seconds(best) if slow_start else best["gen_tps"] / e["gen_tps"]) - 1
            lines.append(f"{nm[id(e)]} takes {round(100 * behind)}% longer than {nm[id(best)]}.")

    for e in (rank if len(rank) > 1 else []):
        ps = page_seconds(e)
        lines.append(f"{nm[id(e)]}: a one-page answer takes about {_secs(ps)}, {pace(e['gen_tps'])}.")

    for e in rank:
        if thinking(e):
            lines.append(f"{nm[id(e)]} thinks before it answers: about {_secs(thinking(e))} on a short question. If you don't need that, look for a no-thinking setting.")
        if e.get("ran_out"):
            lines.append(f"{nm[id(e)]} ran out of room while thinking on {e['ran_out']} question{'s' if e['ran_out'] > 1 else ''}, which count as wrong.")

    # how the result compares with what Dyno guessed for the same file
    fair = []
    for e in rank:
        g = e.get("guess")
        if not g:
            continue
        about = f"{g['low']:.0f} to {g['high']:.0f}"
        if g.get("odd") == "slow":
            fair.append(f"{nm[id(e)]} wrote {e['gen_tps']:g} tokens a second, but this file should reach {about} on this computer. Check that GPU offload is turned all the way up and nothing else is using the graphics card.")
        elif g["verdict"] == "inside":
            lines.append(f"Dyno guessed {about} tokens a second for {nm[id(e)]}, and it did {e['gen_tps']:g}.")
        else:
            lines.append(f"{nm[id(e)]} did {e['gen_tps']:g} tokens a second, {'less' if g['verdict'] == 'below' else 'more'} than the {about} Dyno guessed. The next guess takes this into account.")
    # anything that makes this an unfair comparison
    quants = {e["quant"].upper() for e in es if e.get("quant")}
    if len(quants) > 1:
        fair.append("Not like for like: " + ", ".join(f"{nm[id(e)]} ran {e['quant']}" for e in es if e.get("quant")) + ". A smaller file runs faster and can be less accurate.")
    for e in es:
        if e.get("gpu_share") is not None and e["gpu_share"] < 0.98:
            fair.append(f"Only {round(100 * e['gpu_share'])}% of {nm[id(e)]}'s model fit in graphics memory. The rest ran on the processor, which is much slower.")
        if e.get("crowded_gb", 0) >= 1.5:
            fair.append(f"Something was still holding {e['crowded_gb']:g} GB of graphics memory while {nm[id(e)]} ran, so its result may be low. Close other apps and test it again.")
    for e in v["engines"]:
        if not e["gen_tps"]:
            fair.append(f"{nm[id(e)]} didn't finish" + (f": {e['errors'][0]}" if e["errors"] else "."))

    rights = [e["right"] for e in rank if e["asked"]]
    if len(rights) > 1:
        top = max(rank, key=lambda e: e["right"])
        if max(rights) - min(rights) >= 3:
            lines.append(f"{nm[id(top)]} got the most answers right, {top['right']} of {top['asked']}. Accuracy differs here, so weigh it against speed.")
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
            "chat": ({"label": "Thinks first", "note": f"answer starts after {(e.get('wait') or 0):.0f} s"} if thinking(e) >= 5 and feel(e["gen_tps"]) != "Slow"
                     else {"label": feel(e["gen_tps"]), "note": f"first word in {e['ttft']:.1f} s" if e["ttft"] is not None else ""}),
            "long": ({"label": feel(long["gen_tps"]), "note": f"waits {long['ttft']:.1f} s before it starts"} if long and long.get("gen_tps")
                     else {"label": "Not tested", "note": "run a Full test"}),
            "code": {"label": ("Good" if code[0] == code[1] else "Mixed" if code[0] else "Poor") if code[1] else "Not tested",
                     "note": f"{code[0]} of {code[1]} code questions right" if code[1] else ""},
        })

    if best["gen_tps"] < 12:
        nxt.append("Try a smaller version of this model, like a Q4 file instead of Q8, or fewer parameters. Predict shows which sizes fit your graphics card.")
    full = [e for e in es if gpu_total_gb and e["gpu_peak_gb"] and e["gpu_peak_gb"] > 0.9 * gpu_total_gb]
    if full:
        nxt.append(f"The model nearly fills your {gpu_total_gb:g} GB of graphics memory. A smaller version leaves room for longer documents.")
    if v["mode"] == "Quick":
        nxt.append("Run a Full test for long documents and steadier numbers. It runs everything three times.")
    if len(es) == 1:
        nxt.append("Start a second engine with the same model, or add another model, to compare.")
    if len({e["model"] for e in es}) > 1 and len({e["name"] for e in es}) < len(es):
        nxt.append("These are different models, so answers right matters as much as speed.")
    nxt.append("Use Predict to see how another model would run before you download it.")
    return {"headline": headline, "lines": lines, "fair": fair, "tasks": tasks, "next": nxt}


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


def run(targets: list[dict], mode: str, progress=None, stop=None, gpu_total_gb: float | None = None, files=None, hw: dict | None = None, gpu: str = "") -> dict:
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
        t = original(*a, **k, stop=stop)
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
        def on_target(i: int):
            """Keeps the counter honest when an engine gives up early."""
            state["step"] = i * per
            if progress and i:
                progress(state["step"], total, label(state["step"])[1], i, None)

        data = bench.run_all(tgts, on_target=on_target, runs=m["runs"], sizes=m["sizes"], quality=True, log=log)
    finally:
        bench.stream_chat = original
    if hw:
        name_files(data, targets, library.find_all() if files is None else files, hw, gpu)
    folder = runs_dir() / time.strftime("%Y-%m-%d %H%M%S")
    write_all(folder, data, "Dyno")
    return view(data, str(folder), gpu_total_gb)
