"""Loads the extension in Chrome on stand-in Hugging Face pages (every request is answered here, nothing goes to the real site).
Run: python tools/make_samples.py /tmp/gguf-samples && python tests/e2e_extension.py [folder for pictures]   (needs Playwright and its Chromium)"""
import json
import os
import re
import shutil
import sys
import tempfile

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
S = "/tmp/gguf-samples/"
EXT = os.path.join(tempfile.mkdtemp(), "extension")  # a copy with the card open to this test; the real one is closed
shutil.copytree(os.path.join(ROOT, "extension"), EXT)
c = open(os.path.join(EXT, "content.js"), encoding="utf-8").read()
assert c.count("mode: 'closed'") == 1
open(os.path.join(EXT, "content.js"), "w", encoding="utf-8").write(c.replace("mode: 'closed'", "mode: 'open'"))

G = 10**9
moe = os.path.getsize(S + "moe-30b.gguf")
d1, d2 = (os.path.getsize(S + f"dense-8b-0000{i}-of-00002.gguf") for i in (1, 2))
REPOS = {
    "acme/Dense-8B-GGUF": {**{f"Dense-8B-{q}-0000{i}-of-00002.gguf": int(gb * G / 2) for q, gb in (("Q8_0", 8.7), ("Q6_K", 6.7), ("BF16", 16.4)) for i in (1, 2)},
                           "Dense-8B-Q4_K_M-00001-of-00002.gguf": d1, "Dense-8B-Q4_K_M-00002-of-00002.gguf": d2, "mmproj-F16.gguf": G, "README.md": 900},
    "acme/MoE-30B-GGUF": {"MoE-30B-Q4_K_M.gguf": moe, "MoE-30B-UD-Q8_K_XL.gguf": int(33 * G), "<img src=x onerror=window.pwned=1>.gguf": int(25 * G)},
    "acme/Locked-GGUF": {"Locked-Q4_K_M.gguf": moe},
    "acme/Plain-8B": {"model.safetensors": 16 * G},
}
FILES = {"MoE-30B-Q4_K_M.gguf": "moe-30b.gguf", "Dense-8B-Q4_K_M-00001-of-00002.gguf": "dense-8b-00001-of-00002.gguf", "Dense-8B-Q4_K_M-00002-of-00002.gguf": "dense-8b-00002-of-00002.gguf"}
asked, bytes_sent, fails = [], [0], 0


def answer(route):
    u = route.request.url
    asked.append(u)
    path = re.sub(r"^https?://[^/]+", "", u).split("?")[0]
    if path.startswith("/api/models/"):
        rows = REPOS.get("/".join(path.split("/")[3:5]))
        return route.fulfill(status=200 if rows else 404, content_type="application/json", body=json.dumps([{"type": "file", "path": p, "size": s} for p, s in (rows or {}).items()]))
    if "/resolve/main/" in path:
        if "Locked" in path:
            return route.fulfill(status=401, body="no")
        a, b = map(int, re.match(r"bytes=(\d+)-(\d+)", route.request.headers["range"]).groups())
        with open(S + FILES[path.rsplit("/", 1)[-1]], "rb") as f:
            f.seek(a)
            data = f.read(b - a + 1)
        bytes_sent[0] += len(data)
        return route.fulfill(status=206, body=data, headers={"content-range": f"bytes {a}-{b}/x"})
    name = path.strip("/") or "home"
    return route.fulfill(content_type="text/html", body=f"""<!doctype html><title>{name}</title><style>body{{margin:0;font:16px system-ui;color:#1f2937}}header{{padding:26px 60px;border-bottom:1px solid #e5e7eb;background:#f9fafb}}h1{{font-size:24px;margin:0}}main{{padding:34px 60px;max-width:640px;line-height:1.6}}</style>
      <header><h1>{name}</h1></header><main><h2>Model card</h2><p>A sample model page. The files on it come in several sizes, from small and quick to large and precise.</p><p>Pick a smaller file if you're short on graphics memory. Larger files answer a little better and run slower.</p></main>""")


def check(name, ok, extra=""):
    global fails
    fails += not ok
    print("ok  " if ok else "FAIL", name, "" if ok else extra)


with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(tempfile.mkdtemp(), executable_path=os.environ.get("CHROME") or None, headless=False, viewport={"width": 1280, "height": 800}, device_scale_factor=1,
                                               args=["--headless=new", "--no-sandbox", f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
    ctx.route(re.compile(r"https://huggingface\.co/.*"), answer)
    g = ctx.new_page()
    errors = []
    g.on("pageerror", lambda e: errors.append(str(e)))
    text = lambda: g.evaluate("document.querySelector('dyno-card')?.shadowRoot.textContent || ''").replace("\u00a0", " ")
    pic = lambda n: SHOTS and g.screenshot(path=os.path.join(SHOTS, n + ".png"))

    g.goto("https://huggingface.co/acme/Dense-8B-GGUF")
    g.wait_for_timeout(2500)
    check("asks for the graphics card when it can't tell", "Tell Dyno which graphics card" in text(), text())
    g.locator("dyno-card .pill").click()
    g.locator("dyno-card .go").click()
    check("won't save without a card", "Choose your graphics card first" in text(), text())
    g.locator("dyno-card select").nth(0).select_option("RTX 5070 Ti Laptop (12 GB)")
    g.locator("dyno-card select").nth(1).select_option("32")
    pic("computer")
    g.locator("dyno-card .go").click()
    g.wait_for_timeout(500)
    t = text()
    check("shows a speed", re.search(r"About \d+ to \d+ tokens a second", t), t)
    check("lists each size once, without the picture part", g.locator("dyno-card li").count() == 4 and "mmproj" not in t.lower(), t)
    pick = g.locator("dyno-card li.pick").inner_text()
    check("picks the best quality that runs well (Q8, not BF16)", "Q8_0" in pick, pick)
    speeds = [float(x.split()[0]) if x[0].isdigit() else 0 for x in g.locator("dyno-card li .r").all_inner_texts()]
    check("smaller files are faster", speeds == sorted(speeds), speeds)
    pic("dense")
    check("read only the descriptions", bytes_sent[0] < 60e6, bytes_sent)

    before = bytes_sent[0]
    g.reload()
    g.wait_for_timeout(2000)
    check("remembers the model and the computer", bytes_sent[0] == before and "tokens a second" in text(), text())
    pic("pill")

    g.evaluate("history.pushState({}, '', '/acme/MoE-30B-GGUF/tree/main')")
    g.wait_for_timeout(2500)
    g.locator("dyno-card .pill").click()
    t = text()
    check("follows the page without a reload", "UD-Q8_K_XL" in t, t)
    check("a file name can't run code", g.evaluate("window.pwned === undefined") and "onerror" in t, t)
    pic("moe")
    g.keyboard.press("Escape")
    check("Escape closes it", g.locator("dyno-card .pill").count() == 1)

    g.goto("https://huggingface.co/acme/Locked-GGUF")
    g.wait_for_timeout(2000)
    g.locator("dyno-card .pill").click()
    check("explains a locked model", "Sign in to Hugging Face" in text(), text())
    for path, why in [("acme/Plain-8B", "no GGUF files"), ("datasets/acme", "a dataset"), ("docs/hub", "the help pages"), ("", "the front page")]:
        g.goto("https://huggingface.co/" + path)
        g.wait_for_timeout(1400)
        check(f"stays away: {why}", g.locator("dyno-card").count() == 0)
    check("doesn't look up pages that aren't models", not any("/api/models/datasets" in a or "/api/models/docs" in a for a in asked))
    check("talks only to Hugging Face", all(a.startswith("https://huggingface.co/") for a in asked))

    g.goto("chrome://extensions")
    ident = g.evaluate("new Promise(r => chrome.management ? chrome.management.getAll(x => r(x.map(e => e.id))) : r([...document.querySelector('extensions-manager').shadowRoot.querySelector('extensions-item-list').shadowRoot.querySelectorAll('extensions-item')].map(e => e.id)))")[0]
    g.set_viewport_size({"width": 340, "height": 420})
    g.goto(f"chrome-extension://{ident}/popup.html")
    g.wait_for_timeout(500)
    check("the popup shows the saved computer", g.locator("select").nth(0).input_value() == "RTX 5070 Ti Laptop (12 GB)")
    pic("popup")
    check("no page errors", not errors, errors)
    ctx.close()
sys.exit(1 if fails else 0)
