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


def _req(url: str, body: dict | None = None, timeout: float = 10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST" if data else "GET")
    return urllib.request.urlopen(req, timeout=timeout)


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
    ttft: float | None = None          # seconds until the first word appeared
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
                timeout: float = 600, seed: int | None = 42) -> Timing:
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
