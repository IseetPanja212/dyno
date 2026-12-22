"""Checks the extension against the real Hugging Face: python tests/live_extension.py  (needs Playwright and its Chromium)"""
import json
import os
import shutil
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(tempfile.mkdtemp(), "extension")
shutil.copytree(os.path.join(ROOT, "extension"), EXT)
p = os.path.join(EXT, "content.js")
code = open(p, encoding="utf-8").read().replace("mode: 'closed'", "mode: 'open'")
open(p, "w", encoding="utf-8").write(code)
p = os.path.join(EXT, "shared.js")  # this machine has no graphics card, so pretend it has one
code = open(p, encoding="utf-8").read()
assert "const r = detectRenderer()" in code
open(p, "w", encoding="utf-8").write(code.replace("const r = detectRenderer()", "const r = 'NVIDIA GeForce RTX 5070 Ti Laptop GPU'"))
bad = 0
with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(tempfile.mkdtemp(), headless=False, args=["--headless=new", "--no-sandbox", f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
    for repo in ("Qwen/Qwen3-8B-GGUF", "unsloth/Qwen3-30B-A3B-GGUF", "Qwen/Qwen3-8B"):
        g = ctx.new_page()
        g.on("console", lambda m: m.type == "error" and print("   console:", m.text[:200]))
        g.goto("https://huggingface.co/" + repo)
        t = ""
        for _ in range(40):
            g.wait_for_timeout(1000)
            t = g.evaluate("document.querySelector('dyno-card')?.shadowRoot.textContent || ''")
            if "tokens a second" in t or "No speed" in t:
                break
        ok = ("tokens a second" in t) if "GGUF" in repo else not t
        if "GGUF" in repo and t:
            g.locator("dyno-card button").first.click()
            t = g.evaluate("document.querySelector('dyno-card').shadowRoot.textContent")
        bad += not ok
        print("ok  " if ok else "FAIL", repo, json.dumps(t[:420]))
    ctx.close()
sys.exit(1 if bad else 0)
