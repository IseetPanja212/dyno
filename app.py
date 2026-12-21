"""Local Engine Showdown for Windows: double-click to benchmark every local AI engine
running on this computer. Opens the report in your browser when it's done."""
import os
import subprocess
import sys
import time
from pathlib import Path

from showdown.bench import Target, run_all
import showdown.client as client
from showdown.client import detect
from showdown.report import write_all


def ask(prompt: str, default: str = "") -> str:
    if os.environ.get("NO_PAUSE"):
        return default
    try:
        return input(prompt).strip() or default
    except EOFError:
        return default


def open_path(p: Path) -> None:
    if os.environ.get("NO_OPEN"):
        return
    try:
        if sys.platform == "win32":
            os.startfile(p)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    except OSError:
        pass


def app_dir() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()


def main(extra: dict | None = None) -> int:
    print("Local Engine Showdown: the same prompts for every local AI engine\n")
    print("Looking for LM Studio, Ollama, Magnitude and llama.cpp on this computer...")
    found = detect(extra)
    urls = {**client.KNOWN, **(extra or {})}
    if not found:
        print("\nNone found. Start one of them first:")
        print("  LM Studio: load a model, open the Developer tab and switch the server on.")
        print("  Ollama: make sure it's running and you've pulled a model.")
        ask("\nPress Enter to close.")
        return 1
    for name, models in found.items():
        print(f"  {name}: {', '.join(models[:5]) or 'no chat model loaded'}{' ...' if len(models) > 5 else ''}")

    want = ask("\nTest a particular model? Type part of its name, or press Enter to use whatever each engine has loaded: ")
    targets = []
    for name, models in found.items():
        pick = [m for m in models if not want or want.lower() in m.lower()]
        if pick:
            targets.append(Target(name, urls[name], pick[0]))
        else:
            print(f"  Skipping {name}: no model matching '{want}'." if want else f"  Skipping {name}: no model loaded.")
    if not targets:
        ask("\nNothing to test. Press Enter to close.")
        return 1

    full = ask("\nQuick test (about 3 minutes per engine) or full test (about 10)? Type F for full, or press Enter for quick: ").lower().startswith("f")
    print("\nClose other heavy apps for fairer numbers. Starting...\n")
    data = run_all(targets, runs=3 if full else 1, max_tokens=256, sizes=("short", "medium", "long") if full else ("short", "medium"), quality=True)
    out = app_dir() / "Showdown results" / time.strftime("%Y-%m-%d %H%M")
    paths = write_all(out, data, "Local Engine Showdown")
    print("\nResults")
    for s in data["summary"]:
        speed = f"{s['gen_tps']:.1f} tok/s" if s["gen_tps"] else "no speed result"
        q = f"{s['quality_pct']:.0f}% quality" if s["quality_pct"] is not None else ""
        print(f"  {s['label']:<50} {speed:>14}  {q}")
    print(f"\nReport: {paths['html']}")
    open_path(paths["html"])
    ask("\nPress Enter to close.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
