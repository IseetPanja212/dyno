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
from showdown.quality import QUESTIONS  # noqa: E402
from showdown.report import write_all  # noqa: E402

MODES = {"quick": {"runs": 1, "sizes": ("short", "medium")}, "full": {"runs": 3, "sizes": ("short", "medium", "long")}}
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


def view(data: dict, folder: str = "") -> dict:
    """What the dashboard shows for one finished run."""
    engines = []
    for res, s in zip(data["results"], data["summary"]):
        q = res.get("quality", [])
        engines.append({
            "name": res["name"], "model": res["model"], "gen_tps": s["gen_tps"], "ttft": s["ttft_short"],
            "right": sum(x["passed"] for x in q), "asked": len(q),
            "by_size": [{"size": SIZE_NAMES[k], "gen_tps": v.get("gen_tps"), "ttft": v.get("ttft")} for k, v in res.get("speed", {}).items()],
            "gpu_peak_gb": round(s["gpu_peak_mib"] / 1024, 1) if s.get("gpu_peak_mib") else None,
            "errors": res.get("errors", []),
        })
    mode = "Full" if data.get("settings", {}).get("runs", 1) > 1 else "Quick"
    return {"started": data["started"], "mode": mode, "engines": engines, "folder": folder}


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


def load_run(folder: str) -> dict:
    d = json.loads((Path(folder) / "results.json").read_text(encoding="utf-8"))
    return view(d, folder)


def sample_run() -> dict:
    d = json.loads((HERE / "sample-run.json").read_text(encoding="utf-8"))
    return view(d, "")


def run(targets: list[dict], mode: str, progress=None, stop=None) -> dict:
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
    return view(data, str(folder))
