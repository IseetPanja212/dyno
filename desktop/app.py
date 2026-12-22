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
import urllib.parse

import core
import guard
from showdown import library, monitor, plan, predict
from showdown.learn import Learner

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
        self._found = None    # what this computer has, for predictions
        self._files = None    # model files on this computer
        self._source = None
        self._model = None    # the one on the Predict screen
        self._looking = threading.Lock()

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
        runs = core.past_runs()
        return {"runs": runs, "mode": s.get("mode", "quick"), "bench": s.get("bench", []),
                "limit": core.MAX_BENCH, "screen": s.get("screen", "test"),
                "first": not (s.get("toured") or runs or s.get("bench"))}

    def toured(self) -> bool:
        """The walkthrough shows itself once. Whether it was finished or skipped, the next launch is an ordinary one."""
        core.update_settings(toured=True)
        return True

    def scan(self) -> dict:
        self._gpu = core.gpu_info() or {}
        return {"engines": core.detect(), "gpu": self._gpu or None}

    def detect(self) -> list:
        return core.detect()

    def remember(self, mode: str, bench: list) -> bool:
        core.update_settings(mode=mode, bench=bench[:core.MAX_BENCH])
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
            v = core.run(targets, mode, progress=lambda *a: self._js("progress", *a), stop=self._stop, gpu_total_gb=self._gpu_total(),
                         hw=self._hw(), gpu=self._card())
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

    # ---------- predict: will a model run, and how fast
    def _card(self) -> str:
        self._gpu_total()
        return (self._gpu or {}).get("name", "")

    def _hw(self) -> dict:
        with self._looking:
            if self._found is None:
                self._gpu_total()
                self._found = core.look_at_computer(self._gpu)
        return core.hardware(self._found)

    def _learner(self, hw: dict) -> Learner:
        return Learner(core.finished_tests(hw, self._card()))

    def _setup(self, hw: dict, learner: Learner) -> dict:
        mine = core.settings().get("hw") or {}
        return {"hw": hw, "found": self._found, "changed": sorted(mine), "gpu": self._gpu or None, "learned": learner.card(),
                "options": {"gpus": plan.GPUS, "rams": core.RAMS, "ssds": core.SSDS, "ctx": core.CTX, "quants": plan.QUANTS}}

    def _guess(self, setup: bool = False) -> dict:
        hw = self._hw()
        learner = self._learner(hw)
        out = self._setup(hw, learner) if setup else {}
        if self._model:
            out["guess"] = dict(predict.predict(self._model, hw, learner), source=self._source)
        return out

    def _open(self, model: dict, source: dict) -> dict:
        self._model, self._source = model, source
        return self._guess()

    def screen(self, name: str) -> bool:
        core.update_settings(screen=name)
        return True

    def predict_setup(self) -> dict:
        """Everything the Predict screen needs. Looks for model files each time, since they come and go."""
        self._files = library.find_all()
        return dict(self._guess(setup=True), files=self._files)

    def predict_file(self, path: str) -> dict:
        try:
            return self._open(library.open_model(path), {"kind": "file", "path": path})
        except (OSError, ValueError) as e:
            return {"error": str(e) if isinstance(e, ValueError) else "Couldn't open that file. It may have been moved or deleted."}

    def pick_file(self) -> dict:
        import webview
        kind = getattr(webview, "FileDialog", None)
        got = self._window.create_file_dialog(kind.OPEN if kind else webview.OPEN_DIALOG, file_types=("AI model files (*.gguf)", "All files (*.*)"))
        return self.predict_file(got[0]) if got else {}

    def predict_numbers(self, total: float, active: float, bits: float) -> dict:
        try:
            total, active, bits = float(total), float(active or total), float(bits)
        except (TypeError, ValueError):
            return {"error": "Type the model's size in billions, such as 14."}
        if not (0 < total <= 5000 and 0 < active and 0.5 <= bits <= 32):
            return {"error": "Type the model's size in billions, such as 14."}
        return self._open(plan.from_numbers(total, active, bits), {"kind": "numbers"})

    def hf_look(self, text: str) -> dict:
        """The files behind a Hugging Face link. One that names a file opens it straight away."""
        try:
            repo, file = library.hf_parse(text)
            if file:
                return self.predict_hf(repo, file)
            files = library.hf_files(repo)
        except (OSError, ValueError, KeyError, TypeError) as e:
            return {"error": str(e) if isinstance(e, ValueError) else "Hugging Face sent something unexpected. Try again."}
        if not files:
            return {"error": f"{repo} has no GGUF files. Search Hugging Face for the same name with GGUF at the end."}
        return {"repo": repo, "list": files}

    def predict_hf(self, repo: str, file: str) -> dict:
        try:
            repo, _ = library.hf_parse(repo)
            return self._open(library.hf_model(repo, file), {"kind": "hf", "repo": repo, "file": file})
        except (OSError, ValueError, KeyError, TypeError) as e:
            return {"error": str(e) if isinstance(e, ValueError) else "Hugging Face sent something unexpected. Try again."}

    def open_hf(self, repo: str, file: str) -> bool:
        import webbrowser
        try:
            repo, _ = library.hf_parse(repo)
        except ValueError:
            return False
        webbrowser.open(f"{library.HF}/{repo}/blob/main/{urllib.parse.quote(file)}")
        return True

    def set_hw(self, patch: dict) -> dict:
        """Changes something about this computer. None puts everything back to what was found."""
        mine = {} if patch is None else {**(core.settings().get("hw") or {}), **core.clean_hw(patch)}
        core.update_settings(hw=mine)
        return self._guess(setup=True)

    def to_bench(self) -> dict:
        """Which engine has the model on the Predict screen ready to test."""
        path = (self._source or {}).get("path")
        if not path:
            return {"error": "Download this model in LM Studio or Ollama first, then you can test it."}
        engines = core.detect()
        files = self._files if self._files is not None else library.find_all()
        for e in engines:
            for m in e["models"]:
                f = library.match(e["name"], m, files, base=e["url"])
                if f and os.path.normcase(f["path"]) == os.path.normcase(path):
                    return {"engines": engines, "target": {"name": e["name"], "url": e["url"], "model": m}}
        up = [e["name"] for e in engines if e["up"]]
        return {"error": f"{' and '.join(up)} {'is' if len(up) == 1 else 'are'} running but {'does' if len(up) == 1 else 'do'}n't list this model. Load it there first." if up
                else "No engine is running. Start LM Studio's server or Ollama first."}

    def report(self) -> bool:
        """Starts an email about something harmful or wrong the AI model wrote. It never includes the person's own text."""
        if sys.platform == "win32":
            os.startfile("mailto:iseetpanja.work@gmail.com?subject=Dyno%3A%20bad%20AI%20result&body=What%20the%20model%20wrote%3A%0A%0AWhich%20model%3A%0A")  # noqa: S606
        return True

    def reveal(self, folder: str) -> bool:
        if sys.platform == "win32":
            subprocess.Popen([guard.explorer(), os.path.normpath(folder)])
        return True


def self_test() -> int:
    api = Api()
    v = api.open_sample()
    st = dict(api.get_state(), **api.scan())
    guess = api.predict_numbers(8, 8, 4.89)["guess"]
    setup = api.predict_setup()
    log(f"Dyno self-test: 8B model: {guess['words']['headline']} {guess['words']['line']} memory={setup['hw']['ramGB']} GB at {setup['hw']['ramBW']} GB/s, model files={len(setup['files'])}")
    ok = guess["best"] and len(v["engines"]) == 2 and v["engines"][0]["gen_tps"] > 0 and "engines" in st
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
                try:
                    ready = window.evaluate_js("window.appReady === true")
                except Exception as e:  # noqa: BLE001  the library stops waiting after 20 seconds; LAUNCH_LIMIT is what decides
                    log(f"smoke: still waiting at {time.time() - began:.1f}: {e}")
                time.sleep(0.05)
            took = time.time() - began
            t = window.evaluate_js("({page: performance.timeOrigin, parsed: performance.timing.domContentLoadedEventEnd, ready: window.appReadyAt || 0})") or {}
            log("smoke: seconds after launch: " + ", ".join(f"{k} {v / 1000 - began:.1f}" for k, v in t.items() if v))
            log(f"smoke: ready to use {took:.1f} seconds after launch (limit {LAUNCH_LIMIT:g})")
            if not ready or took > LAUNCH_LIMIT:
                log("smoke: too slow to launch")
                return
            welcome = bool(window.evaluate_js("Intro.open || Tour.open"))
            log(f"smoke: first-run welcome showing: {welcome}")
            if os.environ.get("FIRST_RUN") and welcome != (os.environ["FIRST_RUN"] == "yes"):
                log("smoke: the welcome should show on the first launch and never again")
                return
            if welcome:  # the opening plays, and skipping it leads to the welcome
                if not window.evaluate_js("Intro.open"):
                    log("smoke: animations are off on this computer, so the opening was skipped. Playing it anyway to test it")
                    window.evaluate_js("Tour.end(); Intro.play(() => Tour.welcome(), true); 1")
                at, rolled = 0, time.monotonic()
                while time.monotonic() - rolled < 15:
                    at = window.evaluate_js("Intro.at") or 0
                    if at > 2 or not window.evaluate_js("Intro.open"):
                        break
                    time.sleep(0.25)
                window.evaluate_js("Intro.skip(); 1")
                log(f"smoke: opening played to {at:.1f} in {time.monotonic() - rolled:.1f} seconds, then the welcome showed: {window.evaluate_js('Tour.open')}")
                if at <= 2 or not window.evaluate_js("Tour.open"):
                    return
            window.evaluate_js("Tour.end(); 1")
            window.evaluate_js("setScreen('predict'); ask(() => api().predict_numbers(8, 8, 4.89))")
            for _ in range(60):
                time.sleep(0.5)
                words = window.evaluate_js("S.guess && P.setup ? document.getElementById('p-answer').innerText + ' | ' + Object.values(P.setup.found).join(',') : ''")
                if words:
                    break
            log(f"smoke: predict says {words!r}")
            if not words:
                return
            window.evaluate_js("setScreen('test'); document.getElementById('sample').click()")
            for _ in range(40):
                time.sleep(0.5)
                n = window.evaluate_js("[document.querySelectorAll('#gauges .gauge svg').length, document.querySelectorAll('#ch path.draw').length]")
                if n and n[0] == 2 and n[1] == 2:
                    result["code"] = 0
                    break
            log(f"smoke: gauges and chart lines={n}")
            if result["code"] == 0:
                window.evaluate_js("Tour.start(); 1")
                at = steps = 0
                for _ in range(60):
                    time.sleep(0.4)
                    at, steps = window.evaluate_js("[Tour.open ? Tour.step + 1 : 0, Tour.steps]")
                    if at == steps:
                        break
                    if at:
                        window.evaluate_js("Tour.next(); 1")
                log(f"smoke: walkthrough reached step {at} of {steps}")
                window.evaluate_js("Tour.end(); 1")
                if at != steps:
                    result["code"] = 5
            if result["code"] == 0:
                home = guard.still_home(window)
                log(f"smoke: refused to open another web page: {home}")
                result["code"] = 0 if home else 4
        except Exception as e:  # noqa: BLE001
            log(f"smoke: {e}")
        finally:
            # exit straight away with the result; closing the WebView2 window can keep the process alive
            log(f"smoke: done, exit {result['code']}")
            os._exit(result["code"])

    api._window = guard.lock(webview.create_window("Dyno", url=str(UI), js_api=api, width=1320, height=860))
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
    api._window = guard.lock(webview.create_window("Dyno", url=str(UI), js_api=api, width=1340, height=880, min_size=(1100, 700), background_color="#0a0b0d"))
    start_window()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
