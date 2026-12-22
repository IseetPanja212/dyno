"""Dyno for Windows: a fair bench test for the AI engines on this computer, in its own window.

The window is a WebView2 page (ui/); this file answers its calls and streams live progress to it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import traceback

import core
from showdown import monitor

UI = core.HERE / "ui" / "index.html"


def log(msg: str) -> None:
    out = os.environ.get("DYNO_LOG")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    print(msg)

LAUNCH_LIMIT = float(os.environ.get("LAUNCH_LIMIT") or 10)  # seconds from double-click to usable


def start_window(*args) -> None:
    """Opens the window. The browser part keeps its files between launches, because building them from nothing each time is slow."""
    import webview
    store = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Dyno", "window")
    webview.start(*args, gui="edgechromium" if sys.platform == "win32" else None, private_mode=False, storage_path=store,
                  debug=bool(os.environ.get("DYNO_DEBUG")))


class Api:
    def __init__(self):
        self._window = None  # the underscore matters: pywebview walks every public attribute at launch, and walking a window freezes it
        self._stop = threading.Event()
        self._busy = False
        self._gpu = None

    def _gpu_total(self):
        if self._gpu is None:
            self._gpu = core.gpu_info() or {}
        return self._gpu.get("total_gb")

    def _js(self, fn: str, *args) -> None:
        if self._window:
            self._window.evaluate_js(f"dyno.{fn}(" + ",".join(json.dumps(a) for a in args) + ")")

    def get_state(self) -> dict:
        """Only what's quick to read, so the window is usable straight away. scan() does the slow looking."""
        s = core.settings()
        return {"runs": core.past_runs(), "mode": s.get("mode", "quick"), "bench": s.get("bench", []),
                "limit": core.MAX_BENCH, "headroom": core.HEADROOM}

    def scan(self) -> dict:
        self._gpu = core.gpu_info() or {}
        return {"engines": core.detect(), "gpu": self._gpu or None}

    def detect(self) -> list:
        return core.detect()

    def remember(self, mode: str, bench: list) -> bool:
        s = core.settings()
        s.update(mode=mode, bench=bench[:core.MAX_BENCH])
        core.save_settings(s)
        return True

    def start(self, targets: list, mode: str) -> dict:
        if self._busy:
            return {"error": "A test is already running."}
        if not targets:
            return {"error": "Put at least one model on the bench to test."}
        targets = targets[:core.MAX_BENCH]
        self._busy = True
        self._stop.clear()
        threading.Thread(target=self._run, args=(targets, mode), daemon=True).start()
        threading.Thread(target=self._watch_memory, daemon=True).start()
        return {"ok": True}

    def _run(self, targets, mode):
        try:
            v = core.run(targets, mode, progress=lambda *a: self._js("progress", *a), stop=self._stop, gpu_total_gb=self._gpu_total())
            self._js("finished", v)
        except KeyboardInterrupt:
            self._js("failed", "Test stopped. Nothing was saved.")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._js("failed", f"The test hit a problem: {e}")
        finally:
            self._busy = False

    def _watch_memory(self):
        while self._busy:
            mib = monitor.gpu_used_mib()
            if mib is not None:
                self._js("vram", round(mib / 1024, 2))
            self._stop.wait(1.0)

    def stop(self) -> bool:
        self._stop.set()
        return True

    def open_sample(self) -> dict:
        return core.sample_run(self._gpu_total() or 12)

    def open_run(self, folder: str) -> dict:
        try:
            return core.load_run(folder, self._gpu_total())
        except (OSError, ValueError, KeyError) as e:
            return {"error": f"Couldn't open that run: {e}"}

    def past_runs(self) -> list:
        return core.past_runs()

    def open_report(self, folder: str) -> bool:
        p = os.path.join(folder, "report.html")
        if sys.platform == "win32" and os.path.exists(p):
            os.startfile(p)  # type: ignore[attr-defined]
        return True

    def open_headroom(self) -> bool:
        import webbrowser
        webbrowser.open(core.HEADROOM)
        return True

    def reveal(self, folder: str) -> bool:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", os.path.normpath(folder)])
        return True


def self_test() -> int:
    api = Api()
    v = api.open_sample()
    st = dict(api.get_state(), **api.scan())
    ok = len(v["engines"]) == 2 and v["engines"][0]["gen_tps"] > 0 and "engines" in st
    log(f"Dyno self-test: sample engines={len(v['engines'])} engines checked={len(st['engines'])} gpu={st['gpu']}")
    return 0 if ok else 1


def smoke_test() -> int:
    import time
    import webview
    result = {"code": 1}
    api = Api()
    # the build passes the moment it started the .exe, so unpacking counts too
    began = float(os.environ.get("LAUNCHED_AT") or time.time() * 1000) / 1000
    log(f"smoke: starting, {time.time() - began:.1f} seconds after launch")

    def run(window):
        try:
            log("smoke: window thread running")
            ready = False
            while not ready and time.time() - began < 60:
                ready = window.evaluate_js("window.appReady === true")
                time.sleep(0.05)
            took = time.time() - began
            t = window.evaluate_js("({page: performance.timeOrigin, parsed: performance.timing.domContentLoadedEventEnd, ready: window.appReadyAt || 0})") or {}
            log("smoke: seconds after launch: " + ", ".join(f"{k} {v / 1000 - began:.1f}" for k, v in t.items() if v))
            log(f"smoke: ready to use {took:.1f} seconds after launch (limit {LAUNCH_LIMIT:g})")
            if not ready or took > LAUNCH_LIMIT:
                log("smoke: too slow to launch")
                return
            window.evaluate_js("document.getElementById('sample').click()")
            for _ in range(40):
                time.sleep(0.5)
                n = window.evaluate_js("[document.querySelectorAll('.gauge svg').length, document.querySelectorAll('#ch path.draw').length]")
                if n and n[0] == 2 and n[1] == 2:
                    result["code"] = 0
                    break
            log(f"smoke: gauges and chart lines={n}")
        except Exception as e:  # noqa: BLE001
            log(f"smoke: {e}")
        finally:
            # exit straight away with the result; closing the WebView2 window can keep the process alive
            log(f"smoke: done, exit {result['code']}")
            os._exit(result["code"])

    api._window = webview.create_window("Dyno", url=str(UI), js_api=api, width=1320, height=860)
    log("smoke: window created")
    for name in ("shown", "before_load", "loaded"):
        def noted(name=name):
            log(f"smoke: {name} at {time.time() - began:.1f}")
        setattr(api._window.events, name, getattr(api._window.events, name) + noted)
    threading.Timer(90, lambda: (log("smoke: gave up after 90 seconds"), os._exit(3))).start()
    start_window(run, api._window)
    return result["code"]


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    if "--smoke-test" in sys.argv:
        return smoke_test()
    import webview
    api = Api()
    api._window = webview.create_window("Dyno", url=str(UI), js_api=api, width=1340, height=880, min_size=(1100, 700), background_color="#0a0b0d")
    start_window()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
