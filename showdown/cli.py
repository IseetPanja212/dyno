"""Command line.

  python -m showdown detect
  python -m showdown run --auto --model qwen3
  python -m showdown run --target "LM Studio=http://localhost:1234/v1@qwen3-30b-a3b" --target "Ollama=http://localhost:11434/v1@qwen3:30b"
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .bench import Target, run_all
from .client import KNOWN, detect
from .report import write_all


def parse_target(text: str) -> Target:
    # "Name=url@model" (url may be omitted for a known engine: "Ollama@qwen3:30b")
    name_url, sep, model = text.rpartition("@")
    if not sep or not model:
        raise argparse.ArgumentTypeError(f"Use Name=url@model, for example 'LM Studio=http://localhost:1234/v1@qwen3-8b'. Got: {text}")
    name, eq, url = name_url.partition("=")
    if not eq:
        url = KNOWN.get(name_url.strip())
        if not url:
            raise argparse.ArgumentTypeError(f"Unknown engine '{name_url}'. Give its address: Name=http://...@model")
    return Target(name.strip(), url.strip(), model.strip())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="showdown", description="Benchmark local AI engines on the same prompts: speed, time to first token, memory and answer quality.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect", help="find LM Studio, Ollama, Magnitude and llama.cpp servers on this computer")
    r = sub.add_parser("run", help="run the benchmark")
    r.add_argument("--target", action="append", type=parse_target, default=[], help='"Name=url@model", repeatable')
    r.add_argument("--auto", action="store_true", help="test every engine found on this computer")
    r.add_argument("--model", help="with --auto: pick the model whose name contains this text on each engine")
    r.add_argument("--runs", type=int, default=3, help="runs per prompt size (default 3)")
    r.add_argument("--max-tokens", type=int, default=256, help="tokens per reply in the speed test (default 256)")
    r.add_argument("--quick", action="store_true", help="1 run, short and medium prompts only")
    r.add_argument("--skip-quality", action="store_true", help="speed only")
    r.add_argument("--out", type=Path, default=Path("showdown-results"), help="folder for the report (default showdown-results)")
    r.add_argument("--title", default="Local Engine Showdown")
    args = ap.parse_args(argv)

    if args.cmd == "detect":
        found = detect()
        if not found:
            print("No engines found. Start LM Studio's server, Ollama or Magnitude, then try again.")
            return 1
        for name, models in found.items():
            print(f"{name} ({KNOWN[name]}): {', '.join(models) or 'no chat models loaded'}")
        return 0

    targets = list(args.target)
    if args.auto:
        for name, models in detect().items():
            pick = [m for m in models if not args.model or args.model.lower() in m.lower()]
            if pick:
                targets.append(Target(name, KNOWN[name], pick[0]))
            else:
                print(f"Skipping {name}: no model matching '{args.model}'." if args.model else f"Skipping {name}: no model loaded.")
    if not targets:
        print("Nothing to test. Use --auto, or --target \"Name=url@model\".", file=sys.stderr)
        return 1

    runs = 1 if args.quick else max(1, args.runs)
    sizes = ("short", "medium") if args.quick else ("short", "medium", "long")
    print(f"Testing {len(targets)} engine/model pair(s), {runs} run(s) per prompt size. Close other heavy apps for fair numbers.")
    data = run_all(targets, runs=runs, max_tokens=args.max_tokens, sizes=sizes, quality=not args.skip_quality)
    paths = write_all(args.out, data, args.title)

    print("\nResults")
    for s in data["summary"]:
        q = f"{s['quality_pct']:.0f}% quality" if s["quality_pct"] is not None else "quality not tested"
        speed = f"{s['gen_tps']:.1f} tok/s" if s["gen_tps"] else "no speed result"
        print(f"  {s['label']:<50} {speed:>14}  {q}")
    print(f"\nReport: {paths['html']}")
    return 0 if all(not s["errors"] for s in data["summary"]) else 2
