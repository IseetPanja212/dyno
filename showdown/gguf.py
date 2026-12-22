"""Reads what's inside a GGUF model file from its first few megabytes, so a 200 GB file takes a moment.

The Python twin of site/js/gguf.js. Tests hold the two to the same answers.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

# type number: (name, weights per block, bytes per block)
TYPES = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20), 6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24),
    8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 40), 10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144),
    13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292), 16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74),
    18: ("IQ3_XXS", 256, 98), 19: ("IQ1_S", 256, 50), 20: ("IQ4_NL", 32, 18), 21: ("IQ3_S", 256, 110), 22: ("IQ2_S", 256, 82),
    23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1), 25: ("I16", 1, 2), 26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8),
    29: ("IQ1_M", 256, 56), 30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54), 35: ("TQ2_0", 256, 66), 39: ("MXFP4", 32, 17),
    40: ("NVFP4", 64, 36), 41: ("Q1_0", 128, 18),
}
SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
EXPERT = re.compile(r"\.ffn_(?:gate|up|down|gate_up)_(?:ch)?exps\b")
SPLIT = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
FIRST_READ = 4 * 1024 * 1024
DEEPEST = 4  # lists inside lists. Real models use one level
MOST_READ = 512 * 1024 * 1024  # no real header comes near this


class NotGGUF(ValueError):
    """The message is written for the person using the app."""


class _NeedMore(Exception):
    pass


class _Reader:
    def __init__(self, buf: bytes):
        self.b, self.p = buf, 0

    def take(self, code: str):
        size = struct.calcsize("<" + code)
        if self.p + size > len(self.b):
            raise _NeedMore
        v = struct.unpack_from("<" + code, self.b, self.p)[0]
        self.p += size
        return v

    def text(self) -> str:
        n = self.take("Q")
        if n > 1e8:
            raise NotGGUF("This file looks damaged (a text field is impossibly long).")
        if self.p + n > len(self.b):
            raise _NeedMore
        s = self.b[self.p:self.p + n].decode("utf-8", "replace")
        self.p += n
        return s

    def value(self, kind: int, depth: int = 0):
        if kind in SCALARS:
            return self.take(SCALARS[kind])
        if kind == 8:
            return self.text()
        if kind == 9:
            item, n = self.take("I"), self.take("Q")
            if depth >= DEEPEST:
                raise NotGGUF("This file looks damaged (lists nested impossibly deep).")
            if n <= 4096:
                return [self.value(item, depth + 1) for _ in range(n)]
            # The vocabulary runs to hundreds of thousands of entries. Step over it and keep only its length.
            if item in SCALARS:
                self.p += n * struct.calcsize("<" + SCALARS[item])
                if self.p > len(self.b):
                    raise _NeedMore
            else:
                for _ in range(n):
                    self.value(item, depth + 1)
            return {"length": n, "skipped": True}
        raise NotGGUF(f"Unknown GGUF value type {kind}. The file may be newer than this app.")


def parse(buf: bytes, file_size: int) -> dict:
    r = _Reader(buf)
    if len(buf) < 8 or r.take("I") != 0x46554747:
        raise NotGGUF("This isn't a GGUF file. Pick a .gguf model file.")
    version = r.take("I")
    if not 2 <= version <= 3:
        raise NotGGUF(f"GGUF version {version} isn't supported yet.")
    n_tensors, n_meta = r.take("Q"), r.take("Q")
    meta = {}
    for _ in range(n_meta):
        key = r.text()
        meta[key] = r.value(r.take("I"))
    tensors = []
    for _ in range(n_tensors):
        name = r.text()
        n_dims = r.take("I")
        if n_dims > 8:  # the format allows 4
            raise NotGGUF("This file looks damaged (a tensor has impossibly many sides).")
        dims = [r.take("Q") for _ in range(n_dims)]
        tensors.append({"name": name, "dims": dims, "type": r.take("I"), "offset": r.take("Q")})
    align = meta.get("general.alignment")
    align = align if type(align) is int and 0 < align <= 1 << 20 else 32
    start = -(-r.p // align) * align
    order = sorted(tensors, key=lambda t: t["offset"])
    for i, t in enumerate(order):
        n = 1
        for d in t["dims"]:
            n *= d
        info = TYPES.get(t["type"])
        after = order[i + 1]["offset"] if i + 1 < len(order) else file_size - start
        t["elements"] = n
        t["typeName"] = info[0] if info else f"type {t['type']}"
        t["bytes"] = -(-n // info[1]) * info[2] if info else max(0, after - t["offset"])
    return {"meta": meta, "tensors": tensors, "fileSize": file_size, "headerBytes": r.p}


def read_with(get, size: int, name: str) -> dict:
    """get(n) returns the first n bytes of the file, from disk or the web."""
    n = min(size, FIRST_READ)
    while True:
        try:
            return {"name": name, **parse(get(n), size)}
        except _NeedMore:
            if n >= size or n >= MOST_READ:
                raise NotGGUF("The file ends before its header does. It may be incomplete or still downloading.") from None
            n = min(size, n * 4)


def read(path) -> dict:
    p = Path(path)
    with open(p, "rb") as f:
        def get(n):
            f.seek(0)
            return f.read(n)
        return read_with(get, p.stat().st_size, p.name)


def parts_of(name: str) -> list[str]:
    """Every file name in a split model, or just this one."""
    m = SPLIT.search(name)
    if not m:
        return [name]
    return [f"{name[:m.start()]}-{i:05d}-of-{m[2]}{name[-5:]}" for i in range(1, int(m[2]) + 1)]


def summarize(parts: list[dict]) -> dict:
    meta, tensors = {}, []
    for p in parts:
        meta.update(p["meta"])
        tensors += p["tensors"]
    arch = meta.get("general.architecture")
    arch = arch if isinstance(arch, str) and arch else "unknown"

    def a(key):
        """A number (or a list of them) about the model. Anything else in that place is ignored."""
        v = meta.get(f"{arch}.{key}")
        ok = lambda x: type(x) in (int, float) and 0 <= x < 1e15
        return v if ok(v) or (isinstance(v, list) and v and all(map(ok, v)) and key.startswith("attention.head_count")) else None

    total = experts = embed = elements = 0
    by_type: dict[str, int] = {}
    for t in tensors:
        total += t["bytes"]
        elements += t["elements"]
        by_type[t["typeName"]] = by_type.get(t["typeName"], 0) + t["bytes"]
        if EXPERT.search(t["name"]):
            experts += t["bytes"]
        if t["name"] in ("token_embd.weight", "per_layer_token_embd.weight"):
            embed += t["bytes"]
    count, used, layers = a("expert_count") or 0, a("expert_used_count") or 0, a("block_count") or 0
    heads = a("attention.head_count")
    kv_heads = a("attention.head_count_kv")
    kv_heads = heads if kv_heads is None else kv_heads
    one = max(heads) if isinstance(heads, list) else heads
    key_len = a("attention.key_length") or ((a("embedding_length") or 0) / one if one else 0)
    val_len = a("attention.value_length") or key_len
    rank = a("attention.kv_lora_rank")
    # bytes of context memory per token, at 16-bit
    if rank:
        kv = layers * (rank + (a("rope.dimension_count") or 64)) * 2
    elif isinstance(kv_heads, list):
        kv = sum(h * (key_len + val_len) * 2 for h in kv_heads)
    else:
        kv = layers * (kv_heads or 0) * (key_len + val_len) * 2
    return {
        "name": str(meta.get("general.name") or parts[0]["name"])[:200], "arch": arch, "files": len(parts),
        "fileBytes": sum(p["fileSize"] for p in parts), "weightBytes": total, "params": elements,
        "bitsPerWeight": total * 8 / elements if elements else 0,
        "quant": max(by_type, key=by_type.get) if by_type else "",
        "moe": count > 1 and experts > 0, "expertCount": count, "expertUsed": used, "sharedExperts": a("expert_shared_count") or 0,
        "expertBytes": experts, "embedBytes": embed, "layers": layers, "contextLength": a("context_length") or 0, "kvPerToken": kv,
    }
