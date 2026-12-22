"""Samples GPU and system memory in the background while a test runs."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time


def nvidia_smi() -> str | None:
    """NVIDIA's own tool, from where its driver puts it. Asking Windows for it by name would also find a copy sitting beside the app."""
    if sys.platform != "win32":
        return shutil.which("nvidia-smi")
    places = (os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32"),
              os.path.join(os.environ.get("ProgramFiles") or r"C:\Program Files", "NVIDIA Corporation", "NVSMI"))
    return next((p for p in (os.path.join(d, "nvidia-smi.exe") for d in places) if os.path.isfile(p)), None)


def gpu_used_mib() -> float | None:
    """Video memory in use across NVIDIA GPUs, from nvidia-smi. None if there's no NVIDIA GPU."""
    exe = nvidia_smi()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        vals = [float(x) for x in out.split() if x.replace(".", "", 1).isdigit()]
        return sum(vals) if vals else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def ram_used_gb() -> float | None:
    try:
        import psutil  # optional
        vm = psutil.virtual_memory()
        return (vm.total - vm.available) / 1e9
    except ImportError:
        pass
    if sys.platform.startswith("linux"):
        try:
            info = {}
            with open("/proc/meminfo") as fh:
                for line in fh:
                    k, v = line.split(":", 1)
                    info[k] = float(v.split()[0]) * 1024
            return (info["MemTotal"] - info["MemAvailable"]) / 1e9
        except (OSError, KeyError, ValueError):
            return None
    if sys.platform == "win32":
        m = windows_memory()
        return (m[0] - m[1]) / 1e9 if m else None
    return None


def windows_memory() -> tuple[int, int] | None:
    """(total, available) bytes of RAM."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
        return m.ullTotalPhys, m.ullAvailPhys
    return None


class Monitor:
    """Use as a context manager. Records peak GPU (MiB) and RAM (GB) while active."""

    def __init__(self, interval: float = 0.5):
        self.interval = interval
        self.gpu_peak: float | None = None
        self.ram_peak: float | None = None
        self.gpu_start = self.ram_start = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _sample(self):
        g, r = gpu_used_mib(), ram_used_gb()
        if g is not None:
            self.gpu_peak = max(self.gpu_peak or 0, g)
        if r is not None:
            self.ram_peak = max(self.ram_peak or 0, r)
        return g, r

    def _run(self):
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(self.interval)

    def __enter__(self):
        self.gpu_start, self.ram_start = self._sample()
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=5)
        self._sample()
        return False

    def summary(self) -> dict:
        return {"gpu_peak_mib": self.gpu_peak, "ram_peak_gb": round(self.ram_peak, 2) if self.ram_peak else None,
                "gpu_start_mib": self.gpu_start, "ram_start_gb": round(self.ram_start, 2) if self.ram_start else None}
