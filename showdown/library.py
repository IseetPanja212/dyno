"""Finds model files on this computer and on Hugging Face, and works out which file is behind an engine's model name."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import client, gguf

QUANT = re.compile(r"(?<![a-z0-9])(?:i?q\d+(?:_[a-z0-9]+)*|bf16|f16|fp16|f32|mxfp4)(?![a-z0-9])", re.I)
HF = "https://huggingface.co"
MOST_FILES = 400


# ---------- on this computer
def lmstudio_folders(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    out = [home / ".lmstudio" / "models", home / ".cache" / "lm-studio" / "models"]
    for s in (home / ".lmstudio" / "settings.json", home / ".cache" / "lm-studio" / "settings.json"):  # the folder can be moved to another drive
        try:
            f = json.loads(s.read_text(encoding="utf-8")).get("downloadsFolder")
            if f:
                out.insert(0, Path(f))
        except (OSError, ValueError, AttributeError):
            pass
    return out


def ollama_folder() -> Path:
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def _entry(name: str, path: Path, size: int, source: str) -> dict:
    q = QUANT.search(path.name if source != "Ollama" else name)
    return {"name": name, "path": str(path), "bytes": size, "source": source, "quant": q[0].upper() if q else ""}


def scan_folder(folder: Path, source: str) -> list[dict]:
    """Every .gguf under a folder. A split model is one entry, and image-reading add-ons (mmproj) are skipped."""
    out = []
    try:
        if not folder.is_dir():
            return []
        for root, _, files in os.walk(folder):
            for f in files:
                m = gguf.SPLIT.search(f)
                if not f.lower().endswith(".gguf") or "mmproj" in f.lower() or (m and int(m[1]) != 1):
                    continue
                p = Path(root) / f
                try:
                    size = sum((p.parent / x).stat().st_size for x in gguf.parts_of(f))
                except OSError:  # a part is missing or still downloading
                    continue
                out.append(_entry(gguf.SPLIT.sub("", f) if m else f[:-5], p, size, source))
                if len(out) >= MOST_FILES:
                    return out
    except OSError:
        pass
    return out


def scan_ollama(folder: Path | None = None) -> list[dict]:
    """Ollama stores files under their fingerprint, so its manifests say which name goes with which file."""
    folder = folder or ollama_folder()
    base, out = folder / "manifests", []
    try:
        for m in sorted(x for x in base.rglob("*") if x.is_file())[:MOST_FILES]:
            try:
                layers = json.loads(m.read_text(encoding="utf-8")).get("layers") or []
                layer = next(x for x in layers if x.get("mediaType") == "application/vnd.ollama.image.model")
                blob = folder / "blobs" / layer["digest"].replace(":", "-")
                parts = m.relative_to(base).parts
                name = "/".join(p for i, p in enumerate(parts[:-1]) if not (i == 0 and p == "registry.ollama.ai") and not (i == 1 and p == "library")) + ":" + parts[-1]
                out.append(_entry(name, blob, blob.stat().st_size, "Ollama"))
            except (OSError, ValueError, KeyError, StopIteration, AttributeError, TypeError):
                continue
    except OSError:
        pass
    return out


def find_all() -> list[dict]:
    seen, out = set(), []
    for folder in lmstudio_folders():
        for e in scan_folder(folder, "LM Studio"):
            key = os.path.normcase(os.path.abspath(e["path"]))
            if key not in seen:
                seen.add(key)
                out.append(e)
    return sorted(out + scan_ollama(), key=lambda e: e["name"].lower())


def open_model(path) -> dict:
    """The full picture of a model file, all its parts included."""
    p = Path(path)
    names = gguf.parts_of(p.name)
    missing = [n for n in names if not (p.parent / n).exists()]
    if missing:
        raise gguf.NotGGUF(f"This model comes in {len(names)} parts and {len(missing)} {'is' if len(missing) == 1 else 'are'} missing from the folder.")
    s = gguf.summarize([gguf.read(p.parent / n) for n in names])
    if QUANT.search(p.name):  # the usual name, such as Q4_K_M, says more than the block type inside
        s["quant"] = QUANT.search(p.name)[0].upper()
    return s


# ---------- which file an engine is running
def _words(s: str) -> frozenset:
    s = QUANT.sub(" ", re.sub(r"\.gguf$", "", s.lower()))
    return frozenset(w for w in re.split(r"[^a-z0-9.]+", s) if w and w != "gguf")


def match(engine: str, model: str, files: list[dict], quant: str = "", base: str = "") -> dict | None:
    """The file behind an engine's model name, or None unless there is exactly one good answer."""
    if engine == "Ollama":
        want = model if ":" in model.rsplit("/", 1)[-1] else model + ":latest"
        return next((f for f in files if f["source"] == "Ollama" and f["name"].lower() == want.lower()), None)
    if engine == "llama.cpp" and base:  # its server says which file it opened
        try:
            p = client._json(client._root(base) + "/props", timeout=3).get("model_path")
            if p and Path(p).is_file():
                return _entry(Path(p).stem, Path(p), Path(p).stat().st_size, "llama.cpp")
        except (OSError, ValueError, AttributeError):
            pass
    pool = [f for f in files if f["source"] != "Ollama"]
    tail = model.replace("\\", "/").rsplit("/", 1)[-1]
    want, found = _words(tail), QUANT.search(tail)
    quant = (quant or (found[0] if found else "")).upper()
    if not want:
        return None
    hits = [f for f in pool if _words(f["name"]) == want] or [f for f in pool if want < _words(f["name"])]
    if quant and len(hits) != 1:
        hits = [f for f in hits if f["quant"] == quant]
    elif quant and hits[0]["quant"] and hits[0]["quant"] != quant:
        return None
    return hits[0] if len(hits) == 1 else None


# ---------- on Hugging Face, before you download
class Offline(ValueError):
    pass


def hf_parse(text: str) -> tuple[str, str]:
    """(owner/model, file or '') from a Hugging Face link or name."""
    t = text.strip().strip('"<>')
    if "://" in t or t.lower().startswith(("huggingface.co", "www.huggingface.co", "hf.co")):
        u = urllib.parse.urlparse(t if "://" in t else "https://" + t)
        if (u.hostname or "").lower() not in ("huggingface.co", "www.huggingface.co", "hf.co"):
            raise ValueError("That isn't a Hugging Face link. Paste one that starts with huggingface.co.")
        t = urllib.parse.unquote(u.path).strip("/")
    m = re.fullmatch(r"([\w.-]+/[\w.-]+)(?:/(?:blob|resolve|tree|raw)/[^/]+(?:/(.+))?)?", t)
    if not m or ".." in t:
        raise ValueError("Paste a Hugging Face link, or a name like Qwen/Qwen3-8B-GGUF.")
    f = m[2] or ""
    return m[1], f if f.lower().endswith(".gguf") else ""


def _hf(url: str, first: int | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Dyno", **({"Range": f"bytes=0-{first - 1}"} if first else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read(first) if first else r.read(20_000_000)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):  # Hugging Face answers 401 for names that don't exist, too
            raise Offline("Hugging Face won't show that model. Check the name, or it may be private or need you to accept its terms first.") from None
        if e.code == 404:
            raise Offline("Hugging Face has no model with that name.") from None
        raise Offline(f"Hugging Face answered with an error ({e.code}). Try again in a minute.") from None
    except OSError:
        raise Offline("Couldn't reach Hugging Face. Check your internet connection.") from None


def hf_files(repo: str) -> list[dict]:
    """The GGUF files in a Hugging Face repo, smallest first. A split model is one entry with its total size."""
    rows = json.loads(_hf(f"{HF}/api/models/{repo}/tree/main?recursive=true"))
    size = {r["path"]: r.get("size") or 0 for r in rows if r.get("type") == "file"}
    out = []
    for path in size:
        m = gguf.SPLIT.search(path)
        if not path.lower().endswith(".gguf") or "mmproj" in path.lower() or (m and int(m[1]) != 1):
            continue
        parts = gguf.parts_of(path)
        if any(p not in size for p in parts):
            continue
        base = path.rsplit("/", 1)[-1]
        q = QUANT.search(base)
        out.append({"file": path, "name": gguf.SPLIT.sub("", base) if m else base[:-5], "bytes": sum(size[p] for p in parts), "quant": q[0].upper() if q else ""})
    return sorted(out, key=lambda f: f["bytes"])


def hf_model(repo: str, file: str) -> dict:
    """Reads a model's header straight from Hugging Face, without downloading the model."""
    sizes = {r["path"]: r.get("size") or 0 for r in json.loads(_hf(f"{HF}/api/models/{repo}/tree/main?recursive=true")) if r.get("type") == "file"}
    parts = gguf.parts_of(file)
    if any(p not in sizes for p in parts):
        raise ValueError("That file isn't in the model's list on Hugging Face.")
    read = []
    for p in parts:
        url = f"{HF}/{repo}/resolve/main/{urllib.parse.quote(p)}"
        read.append(gguf.read_with(lambda n, url=url: _hf(url, n), sizes[p], p.rsplit("/", 1)[-1]))
    s = gguf.summarize(read)
    q = QUANT.search(file.rsplit("/", 1)[-1])
    if q:
        s["quant"] = q[0].upper()
    return s
