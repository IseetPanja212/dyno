"""Builds GGUF test files and the answers the reader should give, using the official
`gguf` package (pip install gguf numpy) as the reference.

  python tools/make_samples.py OUT_DIR

Writes:
  small.gguf       written by gguf.GGUFWriter, with a 300,000-word vocabulary so the header
                   is bigger than the first read and the reader has to fetch more
  moe-30b.gguf     a 30B-parameter mixture-of-experts layout (128 experts, 8 used), written
                   header-only and extended as a sparse file, so it takes no real disk space
  dense-8b-00001-of-00002.gguf / -00002-of-00002.gguf   a dense model split in two
  expected.json    what gguf.GGUFReader reports for each file
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np
import gguf

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "samples")
OUT.mkdir(parents=True, exist_ok=True)
Q = gguf.GGMLQuantizationType


def small():
    path = OUT / "small.gguf"
    w = gguf.GGUFWriter(str(path), "llama")
    w.add_name("Tiny test model")
    w.add_block_count(2)
    w.add_context_length(4096)
    w.add_embedding_length(64)
    w.add_head_count(4)
    w.add_head_count_kv(2)
    w.add_token_list([f"tok{i}" for i in range(300_000)])
    w.add_array("test.small_ints", [1, 2, 3])
    w.add_float32("test.pi", 3.14159)
    w.add_bool("test.flag", True)
    rng = np.random.default_rng(0)
    w.add_tensor("token_embd.weight", rng.standard_normal((300, 64), dtype=np.float32))
    for b in range(2):
        w.add_tensor(f"blk.{b}.attn_q.weight", rng.standard_normal((64, 64)).astype(np.float16))
        w.add_tensor(f"blk.{b}.ffn_up.weight", rng.standard_normal((128, 64), dtype=np.float32))
        w.add_tensor(f"blk.{b}.attn_norm.weight", np.ones(64, dtype=np.float32))
    w.add_tensor("output.weight", rng.standard_normal((300, 64)).astype(np.float16))
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
    return path


# ---- header-only writer for big layouts (verified below with gguf.GGUFReader) ----
def s(x):
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def kv(key, vtype, value):
    out = s(key) + struct.pack("<I", vtype)
    if vtype == 4:
        return out + struct.pack("<I", value)
    if vtype == 6:
        return out + struct.pack("<f", value)
    if vtype == 8:
        return out + s(value)
    raise ValueError(vtype)


def write_layout(path, meta, tensors, extra_bytes=0):
    """tensors: list of (name, dims (fastest first, as GGUF stores them), ggml type)."""
    sizes = []
    for name, dims, t in tensors:
        blk, tsize = gguf.GGML_QUANT_SIZES[Q(t)]
        n = int(np.prod(dims))
        assert n % blk == 0, name
        sizes.append(n // blk * tsize)
    body = struct.pack("<IIQQ", 0x46554747, 3, len(tensors), len(meta))
    body += b"".join(kv(k, vt, v) for k, vt, v in meta)
    offset = 0
    for (name, dims, t), size in zip(tensors, sizes):
        body += s(name) + struct.pack("<I", len(dims)) + b"".join(struct.pack("<Q", d) for d in dims) + struct.pack("<IQ", t, offset)
        offset += (size + 31) // 32 * 32
    data_start = (len(body) + 31) // 32 * 32
    with open(path, "wb") as fh:
        fh.write(body)
        fh.truncate(data_start + offset + extra_bytes)  # sparse: no real disk space used
    return path


def moe30b():
    L, E, H, F, X, V = 48, 128, 2048, 768, 8, 151936
    meta = [("general.architecture", 8, "qwen3moe"), ("general.name", 8, "Test MoE 30B"), ("general.alignment", 4, 32),
            ("qwen3moe.block_count", 4, L), ("qwen3moe.context_length", 4, 40960), ("qwen3moe.embedding_length", 4, H),
            ("qwen3moe.attention.head_count", 4, 32), ("qwen3moe.attention.head_count_kv", 4, 4),
            ("qwen3moe.attention.key_length", 4, 128), ("qwen3moe.attention.value_length", 4, 128),
            ("qwen3moe.expert_count", 4, E), ("qwen3moe.expert_used_count", 4, X), ("qwen3moe.expert_feed_forward_length", 4, F)]
    t = [("token_embd.weight", [H, V], Q.Q4_K)]
    for b in range(L):
        p = f"blk.{b}."
        t += [(p + "attn_norm.weight", [H], Q.F32), (p + "attn_q.weight", [H, 4096], Q.Q4_K), (p + "attn_k.weight", [H, 512], Q.Q4_K),
              (p + "attn_v.weight", [H, 512], Q.Q6_K), (p + "attn_output.weight", [4096, H], Q.Q4_K), (p + "ffn_norm.weight", [H], Q.F32),
              (p + "ffn_gate_inp.weight", [H, E], Q.F32), (p + "ffn_gate_exps.weight", [H, F, E], Q.Q4_K),
              (p + "ffn_up_exps.weight", [H, F, E], Q.Q4_K), (p + "ffn_down_exps.weight", [F, H, E], Q.Q6_K)]
    t += [("output_norm.weight", [H], Q.F32), ("output.weight", [H, V], Q.Q6_K)]
    return write_layout(OUT / "moe-30b.gguf", meta, t)


def dense8b_split():
    L, H, V = 32, 4096, 128256
    base = [("general.architecture", 8, "llama"), ("general.name", 8, "Test Dense 8B"), ("llama.block_count", 4, L),
            ("llama.context_length", 4, 131072), ("llama.embedding_length", 4, H), ("llama.attention.head_count", 4, 32),
            ("llama.attention.head_count_kv", 4, 8)]
    layers = []
    for b in range(L):
        p = f"blk.{b}."
        layers += [(p + "attn_norm.weight", [H], Q.F32), (p + "attn_q.weight", [H, H], Q.Q4_K), (p + "attn_k.weight", [H, 1024], Q.Q4_K),
                   (p + "attn_v.weight", [H, 1024], Q.Q6_K), (p + "attn_output.weight", [H, H], Q.Q4_K), (p + "ffn_norm.weight", [H], Q.F32),
                   (p + "ffn_gate.weight", [H, 14336], Q.Q4_K), (p + "ffn_up.weight", [H, 14336], Q.Q4_K), (p + "ffn_down.weight", [14336, H], Q.Q6_K)]
    first = [("token_embd.weight", [H, V], Q.Q4_K)] + layers[: len(layers) // 2]
    second = layers[len(layers) // 2:] + [("output_norm.weight", [H], Q.F32), ("output.weight", [H, V], Q.Q6_K)]
    a = write_layout(OUT / "dense-8b-00001-of-00002.gguf", base + [("split.count", 4, 2)], first)
    b = write_layout(OUT / "dense-8b-00002-of-00002.gguf", [("general.architecture", 8, "llama"), ("split.count", 4, 2)], second)
    return [a, b]


def reference(path):
    r = gguf.GGUFReader(str(path))
    return {
        "tensors": [[t.name, int(t.tensor_type), int(t.n_bytes)] for t in r.tensors],
        "fields": {k: (f.contents() if not k.startswith("tokenizer.") else None) for k, f in r.fields.items() if not k.startswith("GGUF.")},
    }


files = [small(), moe30b(), *dense8b_split()]
expected = {p.name: reference(p) for p in files}
(OUT / "expected.json").write_text(json.dumps(expected))
for p in files:
    print(f"{p.name}: {p.stat().st_size / 1e9:.2f} GB on paper, {len(expected[p.name]['tensors'])} tensors")
