"""What this computer has: graphics card, memory and how fast they are."""
from __future__ import annotations

import ctypes
import json
import re
import subprocess
import sys

from .monitor import nvidia_smi
from .plan import GPUS

LANE = {1: 0.25, 2: 0.5, 3: 0.985, 4: 1.969, 5: 3.938, 6: 7.563}  # GB/s for one PCIe lane of each generation
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def match_gpu(name: str) -> tuple | None:
    """The list entry for a card name such as 'NVIDIA GeForce RTX 5070 Ti Laptop GPU'."""
    m = re.search(r"RTX\s*(\d{4})\s*(Ti)?", name or "", re.I)
    if not m or re.search(r"\d\s*(Ti\s*)?SUPER", name, re.I):  # a SUPER is a different card from the plain one
        return None
    laptop = re.search(r"laptop|mobile|max-q", name, re.I)
    want = f"RTX {m[1]}{' Ti' if m[2] else ''}{' Laptop' if laptop else ''} ("
    return next((g for g in GPUS if g[0].startswith(want)), None)


def gpu() -> dict | None:
    """The NVIDIA card with the most memory, or None."""
    exe = nvidia_smi()
    if not exe:
        return None
    def ask(fields):
        out = subprocess.run([exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=QUIET).stdout
        return [[c.strip() for c in line.split(",")] for line in out.strip().splitlines()]
    try:
        rows = ask("name,memory.total,pcie.link.gen.max,pcie.link.width.max")
        if not rows or len(rows[0]) < 4:
            rows = ask("name,memory.total")
        best = max(rows, key=lambda r: float(r[1]))
        return read_gpu(best)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def read_gpu(row: list[str]) -> dict:
    total = round(float(row[1]) / 1024, 1)
    known = match_gpu(row[0])
    # The same name is sold with different amounts of memory (RTX 3060, 3080), and those have different speeds
    if known and abs(known[1] - total) > 1:
        known = None
    link = None
    if len(row) >= 4 and row[2].isdigit() and row[3].isdigit() and int(row[2]) in LANE:
        link = round(LANE[int(row[2])] * int(row[3]), 1)
    return {"name": re.sub(r"^NVIDIA (GeForce )?", "", row[0]), "total_gb": total, "speed": known[2] if known else None, "link": link}


def ram_gb() -> float | None:
    if sys.platform == "win32":
        kb = ctypes.c_ulonglong()  # what's fitted, not what's left after the graphics chip takes its share
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):  # type: ignore[attr-defined]
            return round(kb.value / 1024 ** 2)
        from .monitor import windows_memory
        m = windows_memory()
        return round(m[0] / 1024 ** 3) if m else None
    try:
        with open("/proc/meminfo") as f:
            return round(int(f.readline().split()[1]) / 1024 ** 2)
    except (OSError, ValueError, IndexError):
        return None


def read_sticks(text: str) -> dict | None:
    """{speed, sticks, label} from Windows' list of memory sticks. Two channels at most, as on nearly every PC."""
    try:
        rows = json.loads(text)
    except ValueError:
        return None
    rows = rows if isinstance(rows, list) else [rows]
    rows = [r for r in rows if isinstance(r, dict) and (r.get("ConfiguredClockSpeed") or r.get("Speed"))]
    if not rows:
        return None
    rate = min(int(r.get("ConfiguredClockSpeed") or r["Speed"]) for r in rows)
    bits = min(128, sum(int(r.get("DataWidth") or 64) for r in rows))
    if rate < 800:
        return None
    return {"speed": round(rate * bits / 8 / 1000, 1), "sticks": len(rows), "rate": rate}


def ram_speed() -> dict | None:
    """Takes a second or two, so callers keep the answer."""
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "Get-CimInstance Win32_PhysicalMemory | Select-Object ConfiguredClockSpeed,Speed,DataWidth | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, timeout=25, creationflags=QUIET).stdout
        return read_sticks(out)
    except (OSError, subprocess.SubprocessError):
        return None
