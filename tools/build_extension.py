"""Puts the website's own prediction code into the Chrome extension, draws its icons, and zips it.
Chrome's page scripts can't import modules, so the three files are joined into one. Run it after changing site/js.
  python tools/build_extension.py          writes extension/engine.js and dyno-extension.zip
  python tools/build_extension.py --check  fails if extension/engine.js is out of date"""
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
FILES = ["gpu.js", "gguf.js", "plan.js"]
NAMES = "GPUS, matchGpu, cleanName, detectRenderer, NeedMore, parseHeader, summarize, plan, verdict"


def engine() -> str:
    out = ["// Made by tools/build_extension.py from site/js. Change those files, not this one.", "'use strict';", "const DynoEngine = (() => {"]
    for f in FILES:
        code = (ROOT / "site" / "js" / f).read_text(encoding="utf-8")
        code = re.sub(r"^export (const|let|function|async function|class) ", r"\1 ", code, flags=re.M)
        if re.search(r"^(import|export)\b", code, flags=re.M):
            sys.exit(f"{f} uses an import or export this script doesn't know how to join")
        out.append(f"// ---------- {f}\n{code.rstrip()}")
    return "\n".join(out + [f"return {{ {NAMES} }};", "})();", ""])


if __name__ == "__main__":
    made, target = engine(), EXT / "engine.js"
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != made:
            sys.exit("extension/engine.js is out of date. Run python tools/build_extension.py")
        print("extension/engine.js matches the website")
    else:
        target.write_text(made, encoding="utf-8")
        with zipfile.ZipFile(ROOT / "dyno-extension.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(EXT.rglob("*")):
                if p.is_file():
                    info = zipfile.ZipInfo(p.relative_to(EXT).as_posix(), (2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    z.writestr(info, p.read_bytes())
        print("wrote extension/engine.js and dyno-extension.zip")
