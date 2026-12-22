"""Where a model's weights would sit on this computer, and how fast it could write.

Writing a token means reading every active weight once, so speed is roughly how fast the hardware
can move those bytes. The Python twin of site/js/plan.js. Tests hold the two to the same answers.
"""
from __future__ import annotations

GiB, GB = 1024 ** 3, 1e9
# The share of peak speed engines really get, low and high
EFF = {"gpu": (0.55, 0.8), "cpu": (0.35, 0.6), "pcie": (0.5, 0.8), "ssd": (0.4, 0.7), "paging": (0.1, 0.25)}
LAYER_MS = 0.04
DEFAULT_HW = {"vramGB": 12, "ramGB": 32, "gpuBW": 672, "ramBW": 89.6, "pcieBW": 16, "ssdBW": 7, "ctx": 8192, "reuse": "typical",
              "vramReserveGB": 1.0, "ramReserveGB": 6}
REUSE = {"none": 1, "typical": 0.6, "high": 0.4}
QUANTS = [("Q8_0", 8.5), ("Q6_K", 6.56), ("Q5_K_M", 5.69), ("Q4_K_M", 4.89), ("IQ4_XS", 4.25), ("Q3_K_M", 3.91),
          ("IQ3_XXS", 3.06), ("Q2_K", 2.96), ("IQ2_XXS", 2.06), ("IQ1_M", 1.75)]
ORDER = ["gpu", "layers", "cpu", "cpumoe", "stream"]
GPUS = [
    ("RTX 5090 Laptop (24 GB)", 24, 896), ("RTX 5080 Laptop (16 GB)", 16, 896), ("RTX 5070 Ti Laptop (12 GB)", 12, 672),
    ("RTX 5070 Laptop (8 GB)", 8, 384), ("RTX 5060 Laptop (8 GB)", 8, 384),
    ("RTX 4090 Laptop (16 GB)", 16, 576), ("RTX 4080 Laptop (12 GB)", 12, 432), ("RTX 4070 Laptop (8 GB)", 8, 256),
    ("RTX 4060 Laptop (8 GB)", 8, 256), ("RTX 4050 Laptop (6 GB)", 6, 192), ("RTX 3060 Laptop (6 GB)", 6, 336),
    ("RTX 5090 (32 GB)", 32, 1792), ("RTX 5080 (16 GB)", 16, 960), ("RTX 5070 Ti (16 GB)", 16, 896), ("RTX 5070 (12 GB)", 12, 672),
    ("RTX 4090 (24 GB)", 24, 1008), ("RTX 4080 (16 GB)", 16, 717), ("RTX 4070 Ti (12 GB)", 12, 504), ("RTX 4070 (12 GB)", 12, 504),
    ("RTX 4060 (8 GB)", 8, 272), ("RTX 3090 (24 GB)", 24, 936), ("RTX 3080 (10 GB)", 10, 760), ("RTX 3070 (8 GB)", 8, 448), ("RTX 3060 (12 GB)", 12, 360),
    ("No graphics card (CPU only)", 0, 1), ("Other (type your own)", None, None),
]


def gb(b: float) -> str:
    return f"{b / GiB:.0f} GB" if b >= 100 * GiB else f"{b / GiB:.1f} GB"


def _pct(x: float) -> int:
    return int(x * 100 + 0.5)


def _hot(x: float, reuse: str) -> float:
    return 0 if x <= 0 else 1 if x >= 1 else x ** REUSE.get(reuse, 0.6)


def _speed(hw: dict, layers: int, gpu=0.0, ram=0.0, pcie=0.0, ssd=0.0, paged=0.0, overlap=False) -> tuple[list, float]:
    """Tokens a second [low, high], and the share of the time spent on anything but the graphics card."""
    if not gpu + ram + pcie + ssd + paged:
        return [0, 0], 0
    out, off = [], 0.0
    for i in (0, 1):
        on = gpu / (hw["gpuBW"] * GB * EFF["gpu"][i])
        cpu = ram / (hw["ramBW"] * GB * EFF["cpu"][i])
        link = pcie / (min(hw["pcieBW"], hw["ramBW"]) * GB * EFF["pcie"][i])
        disk = ssd / (hw["ssdBW"] * GB * EFF["ssd"][i]) + paged / (hw["ssdBW"] * GB * EFF["paging"][i])
        busy = max(on + cpu, link + disk) if overlap and i else on + cpu + link + disk
        out.append(1 / (busy + max(1, layers or 32) * LAYER_MS / 1000))
        if not i:
            off = (cpu + link + disk) / (on + cpu + link + disk)
    return out, off


def _way(key, label, engines, ok, place, tps, note, slow=0.0):
    return {"key": key, "label": label, "engines": engines, "ok": ok, "place": place, "tps": tps, "note": note, "slow": slow}


def plan(model: dict, hw_in: dict | None = None) -> dict:
    hw = {**DEFAULT_HW, **(hw_in or {})}
    vram = max(0, (hw["vramGB"] - hw["vramReserveGB"]) * GiB)
    ram = max(0, (hw["ramGB"] - hw["ramReserveGB"]) * GiB)
    kv, W, layers = model["kvPerToken"] * hw["ctx"], model["weightBytes"], model["layers"]
    E = model["expertBytes"] if model["moe"] else 0
    S = W - E
    shared = max(0, S - (model.get("embedBytes") or 0))
    moving = E * (model["expertUsed"] / model["expertCount"]) if model["moe"] else 0
    active = shared + moving
    ways = []

    fits = W + kv <= vram
    tps, slow = _speed(hw, layers, gpu=active) if fits else (None, 0)
    ways.append(_way("gpu", "All on the GPU", "LM Studio, Ollama, llama.cpp, Magnitude", "yes" if fits else "no", {"vram": W + kv, "ram": 0, "ssd": 0}, tps,
                     "Fastest option. The whole model and its context fit in video memory." if fits
                     else f"Needs {gb(W + kv)} of video memory, you have {gb(vram)} free.", slow))

    on = min(W, max(0, vram - kv))
    in_ram = min(W - on, ram)
    on_ssd = W - on - in_ram
    f = (lambda b: b / W) if W else (lambda b: 0)
    tps, slow = (None, 0) if kv > vram else _speed(hw, layers, gpu=active * f(on), ram=active * f(in_ram), paged=active * f(on_ssd))
    ways.append(_way("layers", "Split by layer (GPU + CPU)", 'LM Studio "GPU offload", Ollama, llama.cpp -ngl',
                     "no" if kv > vram else "ssd" if on_ssd > 0 else "yes", {"vram": on + kv, "ram": in_ram, "ssd": on_ssd}, tps,
                     ("The context alone doesn't fit in video memory. Lower the context length." if hw["vramGB"] > 0 else "Needs a graphics card.") if kv > vram
                     else f"{gb(on_ssd)} doesn't fit in RAM and would be paged in from the SSD on every token. Expect it to crawl." if on_ssd > 0
                     else "Everything fits on the GPU, so this is the same as the row above." if on >= W
                     else f"{_pct(f(on))}% of the model on the GPU, the rest computed by the CPU.", slow))

    if kv > vram:
        in_ram = min(W, max(0, ram - kv))
        on_ssd = W - in_ram
        tps, slow = (None, 0) if kv > ram else _speed(hw, layers, ram=active * f(in_ram), paged=active * (1 - f(in_ram)))
        ways.append(_way("cpu", "All on the processor", "LM Studio, Ollama, llama.cpp", "no" if kv > ram else "ssd" if on_ssd > 0 else "yes",
                         {"vram": 0, "ram": in_ram + kv, "ssd": on_ssd}, tps,
                         "The context doesn't fit in RAM either. Lower the context length." if kv > ram
                         else f"{gb(on_ssd)} doesn't fit in RAM and would be paged in from the SSD on every token. Expect it to crawl." if on_ssd > 0
                         else "The model and its context sit in RAM. No graphics card needed, but slower.", slow))

    if model["moe"]:
        left = vram - kv - S
        e = (lambda b: b / E) if E else (lambda b: 0)
        e_gpu = max(0, min(E, left))
        e_ram = min(E - e_gpu, ram)
        e_ssd = E - e_gpu - e_ram
        tps, slow = (None, 0) if left < 0 else _speed(hw, layers, gpu=shared + moving * e(e_gpu), ram=moving * e(e_ram), paged=moving * e(e_ssd))
        ways.append(_way("cpumoe", "Experts on the CPU", 'llama.cpp --n-cpu-moe, LM Studio "offload experts"',
                         "no" if left < 0 else "ssd" if e_ssd > 0 else "yes", {"vram": S + kv + e_gpu, "ram": e_ram, "ssd": e_ssd}, tps,
                         f"The shared weights and context need {gb(S + kv)} of video memory." if left < 0
                         else f"{gb(e_ssd)} of experts don't fit in RAM and would be paged from the SSD." if e_ssd > 0
                         else "All experts fit on the GPU too, so nothing runs on the CPU." if e_ram == 0
                         else f"Shared weights on the GPU, {_pct(e(e_ram))}% of experts computed by the CPU from RAM.", slow))
        hit_v = _hot(e(e_gpu), hw["reuse"])
        hit_r = _hot(e(e_gpu + e_ram), hw["reuse"]) - hit_v
        hit_s = 1 - hit_v - hit_r
        tps, slow = (None, 0) if left < 0 else _speed(hw, layers, gpu=active, pcie=moving * (hit_r + hit_s), ssd=moving * hit_s, overlap=True)
        ways.append(_way("stream", "Stream experts (GPU, RAM, SSD)", "Magnitude", "no" if left < 0 else "yes",
                         {"vram": S + kv + e_gpu, "ram": e_ram, "ssd": e_ssd}, tps,
                         f"The shared weights and context need {gb(S + kv)} of video memory, which this approach also requires." if left < 0
                         else f"About {_pct(hit_v)}% of expert reads hit video memory, {_pct(hit_r)}% come from RAM and {_pct(hit_s)}% from the SSD.", slow))

    usable = sorted((w for w in ways if w["tps"]), key=lambda w: -sum(w["tps"]))
    return {"hw": hw, "kv": kv, "active": active, "ways": sorted(ways, key=lambda w: ORDER.index(w["key"])),
            "best": usable[0] if usable else None, "maxContext": _max_context(model, hw)}


def _max_context(model: dict, hw: dict) -> int | None:
    if not model["kvPerToken"]:
        return None
    room = (hw["vramGB"] - hw["vramReserveGB"]) * GiB
    room = (hw["ramGB"] - hw["ramReserveGB"]) * GiB - model["weightBytes"] if room <= 0 else room - (model["weightBytes"] - model["expertBytes"] if model["moe"] else 0)
    return int(room // model["kvPerToken"]) if room > 0 else 0


def with_share(model: dict, hw_in: dict, share: float) -> tuple[list, float]:
    """The speed when an engine says exactly how much of the model it put on the graphics card."""
    hw = {**DEFAULT_HW, **hw_in}
    active = plan(model, hw)["active"]
    return _speed(hw, model["layers"], gpu=active * share, ram=active * (1 - share))


def resized(model: dict, bpw: float) -> dict:
    k = bpw / (model["bitsPerWeight"] or bpw)
    return {**model, **{x: model[x] * k for x in ("weightBytes", "expertBytes", "embedBytes")}}


def sizes(model: dict, hw: dict | None = None) -> list[dict]:
    """The same model at other quantizations. Sizes scale with bits per weight."""
    rows = [{"name": n, "bpw": b, "bytes": m["weightBytes"], "best": plan(m, hw)["best"], "current": False} for n, b in QUANTS for m in [resized(model, b)]]
    if not model.get("manual"):
        rows.append({"name": "This file", "bpw": model["bitsPerWeight"], "bytes": model["weightBytes"], "best": plan(model, hw)["best"], "current": True})
    return sorted(rows, key=lambda r: (-r["bpw"], not r["current"]))


def from_numbers(total_b: float, active_b: float, bpw: float) -> dict:
    """A model from the numbers on its web page, before there's a file. Assumes 1 expert in 16 is used, and adjusts if that can't be."""
    active_b = min(active_b, total_b)
    moe = active_b < total_b * 0.9
    shared, experts, ratio = total_b, 0, 1
    if moe:
        ratio = 1 / 16
        experts = (total_b - active_b) / (1 - ratio)
        shared = total_b - experts
        if shared < total_b * 0.02:
            shared = total_b * 0.02
            experts = total_b - shared
            ratio = (active_b - shared) / experts
    def size(b):
        return b * 1e9 * bpw / 8
    n = 128 if moe else 0
    label = f"{total_b:g}B" + (f" ({active_b:g}B active)" if moe else "") + f" at {bpw:g} bits per weight"
    return {"name": label, "arch": "From the numbers you entered", "files": 0, "fileBytes": size(total_b), "weightBytes": size(total_b),
            "params": total_b * 1e9, "bitsPerWeight": bpw, "quant": "", "moe": moe, "expertCount": n, "expertUsed": n * ratio if moe else 0,
            "sharedExperts": 0, "expertBytes": size(experts), "embedBytes": 0, "layers": 48, "contextLength": 0, "kvPerToken": 48 * 8 * 128 * 2 * 2, "manual": True}
