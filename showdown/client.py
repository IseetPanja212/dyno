"""Talks to any OpenAI-compatible server (LM Studio, Ollama, Magnitude, llama.cpp server)
and times a streamed reply."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

KNOWN = {
    "LM Studio": "http://localhost:1234/v1",
    "Ollama": "http://localhost:11434/v1",
    "Magnitude": "http://localhost:10100/v1",
    "llama.cpp": "http://localhost:8080/v1",
}

THINK = re.compile(r"<think>[\s\S]*?</think>|<think>[\s\S]*$", re.I)


DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
HERE = re.compile(r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", re.I)


def _req(url: str, body: dict | None = None, timeout: float = 10):
    data = json.dumps(body).encode() if body is not None else None

    def go(address: str):
        req = urllib.request.Request(address, data=data, headers={"Content-Type": "application/json"}, method="POST" if data else "GET")
        # an engine on this computer is never reached through a company or VPN proxy, which would see every prompt
        return (DIRECT.open if HERE.match(address) else urllib.request.urlopen)(req, timeout=timeout)

    # For "localhost", Windows tries IPv6 first and can wait about two seconds before giving up,
    # which would be added to every "time to first word". Going straight to 127.0.0.1 avoids it.
    direct = re.sub(r"^http://localhost(?=[:/])", "http://127.0.0.1", url, flags=re.I)
    try:
        return go(direct)
    except urllib.error.HTTPError:
        raise
    except urllib.error.URLError as e:
        if direct == url or not isinstance(e.reason, ConnectionRefusedError):
            raise
        return go(url)


def _root(base: str) -> str:
    return re.sub(r"/v1/?$", "", base.rstrip("/"))


def _json(url: str, body: dict | None = None, timeout: float = 10):
    with _req(url, body, timeout) as r:
        return json.loads(r.read().decode() or "{}")


# ---------- things only the engine itself knows ----------
def model_info(name: str, base: str, model: str) -> dict:
    """The file behind a model name: its quantization (Q4_K_M, Q8_0) and size, when the engine says."""
    try:
        if name == "Ollama":
            d = _json(_root(base) + "/api/show", {"model": model}).get("details") or {}
            return {"quant": d.get("quantization_level") or "", "params": d.get("parameter_size") or ""}
        if name == "LM Studio":
            m = next((m for m in _json(_root(base) + "/api/v0/models").get("data", []) if m.get("id") == model), {})
            return {"quant": m.get("quantization") or "", "params": ""}
    except (OSError, ValueError, AttributeError):
        pass
    m = re.search(r"(?<![a-z0-9])(i?q\d(?:_[a-z0-9]+)*|f16|bf16|fp16|\d-?bit)(?![a-z0-9])", model, re.I)
    return {"quant": m[1].upper() if m else "", "params": ""}


def gpu_share(name: str, base: str, model: str) -> float | None:
    """How much of a loaded model sits in graphics memory, from 0 to 1. Only Ollama reports it."""
    if name != "Ollama":
        return None
    try:
        for m in _json(_root(base) + "/api/ps").get("models", []):
            if model in (m.get("name"), m.get("model")) or f"{model}:latest" == m.get("name"):
                return round(m["size_vram"] / m["size"], 3) if m.get("size") else None
    except (OSError, ValueError, AttributeError, KeyError):
        pass
    return None


def loaded_context(name: str, base: str, model: str) -> int | None:
    """How many tokens of context a loaded model was opened with, when the engine says."""
    try:
        if name == "Ollama":
            for m in _json(_root(base) + "/api/ps").get("models", []):
                if model in (m.get("name"), m.get("model")) or f"{model}:latest" == m.get("name"):
                    return m.get("context_length") or None
        if name == "LM Studio":
            m = next((m for m in _json(_root(base) + "/api/v0/models").get("data", []) if m.get("id") == model), {})
            return m.get("loaded_context_length") or None
        if name == "llama.cpp":
            return (_json(_root(base) + "/props").get("default_generation_settings") or {}).get("n_ctx") or None
    except (OSError, ValueError, AttributeError):
        pass
    return None


def unload(name: str, base: str, model: str) -> bool:
    """Asks an engine to let go of a model's memory, so it doesn't crowd the next one. Engines load it again when needed."""
    try:
        if name == "Ollama":  # an empty request with keep_alive 0 is how Ollama's API unloads
            _json(_root(base) + "/api/generate", {"model": model, "keep_alive": 0}, timeout=30)
            return True
        if name == "LM Studio":  # LM Studio 0.4 and later
            done = False
            d = _json(_root(base) + "/api/v1/models")
            for m in d.get("models") or d.get("data") or []:
                ids = [i.get("id") for i in m.get("loaded_instances") or []]
                if model in (m.get("key"), m.get("id"), *ids):
                    for i in ids:
                        _json(_root(base) + "/api/v1/models/unload", {"instance_id": i}, timeout=30)
                        done = True
            return done
    except (OSError, ValueError, AttributeError):
        pass
    return False


def load(name: str, base: str, model: str) -> bool:
    """Loads a model in LM Studio when loading on demand is turned off there."""
    if name != "LM Studio":
        return False
    try:
        _json(_root(base) + "/api/v1/models/load", {"model": model}, timeout=300)
        return True
    except (OSError, ValueError):
        return False


def list_models(base: str, timeout: float = 4) -> list[str]:
    with _req(base.rstrip("/") + "/models", timeout=timeout) as r:
        data = json.loads(r.read().decode())
    return [m["id"] for m in data.get("data", []) if "embed" not in m.get("id", "").lower()]


def detect(extra: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Which known servers answer on this computer, and which models they list."""
    found = {}
    for name, url in {**KNOWN, **(extra or {})}.items():
        try:
            found[name] = list_models(url)
        except (urllib.error.URLError, OSError, ValueError):
            pass
    return found


@dataclass
class Timing:
    text: str = ""
    ttft: float | None = None          # seconds until the first word appeared, thinking included
    answer_at: float | None = None     # seconds until the first word of the answer itself, after any thinking
    finish: str = ""                   # why the reply ended: "stop", or "length" if it ran out of room
    total: float = 0.0                 # seconds for the whole reply
    output_tokens: int = 0
    prompt_tokens: int | None = None
    tokens_counted: bool = False       # True if counted from stream chunks rather than reported by the server
    error: str = ""
    raw_chunks: int = field(default=0, repr=False)

    @property
    def gen_tps(self) -> float | None:
        """Tokens per second while writing, after the first token."""
        if self.ttft is None or self.output_tokens < 2:
            return None
        span = self.total - self.ttft
        return (self.output_tokens - 1) / span if span > 0 else None

    @property
    def prompt_tps(self) -> float | None:
        """Prompt tokens read per second (time to first token covers reading the prompt)."""
        if not self.prompt_tokens or not self.ttft:
            return None
        return self.prompt_tokens / self.ttft

    @property
    def answer(self) -> str:
        return THINK.sub("", self.text).strip()


def stream_chat(base: str, model: str, messages: list[dict], max_tokens: int = 256, temperature: float = 0.0,
                timeout: float = 600, seed: int | None = 42, stop=None) -> Timing:
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
            "stream": True, "stream_options": {"include_usage": True}}
    if seed is not None:
        body["seed"] = seed
    t = Timing()
    deltas, reported = 0, None
    start = time.perf_counter()
    try:
        with _req(base.rstrip("/") + "/chat/completions", body, timeout=timeout) as r:
            for raw in r:
                if stop is not None and stop.is_set():  # leaving here closes the connection, so the engine stops writing
                    raise KeyboardInterrupt
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                t.raw_chunks += 1
                usage = chunk.get("usage")
                if usage:
                    reported = usage.get("completion_tokens")
                    t.prompt_tokens = usage.get("prompt_tokens") or t.prompt_tokens
                for choice in chunk.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = (delta.get("content") or "") + (delta.get("reasoning_content") or delta.get("reasoning") or "")
                    if piece:
                        if t.ttft is None:
                            t.ttft = time.perf_counter() - start
                        t.text += delta.get("content") or ""
                        deltas += 1
                        if t.answer_at is None and delta.get("content") and t.answer:
                            t.answer_at = time.perf_counter() - start
                    t.finish = choice.get("finish_reason") or t.finish
    except urllib.error.HTTPError as e:
        t.error = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}"
    except (urllib.error.URLError, OSError) as e:
        t.error = str(getattr(e, "reason", e))
    t.total = time.perf_counter() - start
    # Prefer the server's own token count. Otherwise count streamed pieces (usually one token each).
    if reported:
        t.output_tokens = reported
    else:
        t.output_tokens, t.tokens_counted = deltas, True
    return t
