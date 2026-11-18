"""Thin wrapper around model calls.

Everything in the project (ingest, retrieval, agent, eval) talks to models
only through this module. Switching providers means changing the code in
here, not the callers.

Chat (default DeepSeek, OpenAI-compatible API):
- key: DEEPSEEK_API_KEY or OPENAI_API_KEY in the environment
- model: LLM_CHAT_MODEL, default "deepseek-flash" (DeepSeek) or
  "gpt-5-mini" (OpenAI)
- base URL: LLM_BASE_URL, default https://api.deepseek.com for DeepSeek
- DeepSeek has no embeddings endpoint, so chat and embeddings use
  different providers by design.

Embeddings (default local Ollama):
- provider: LLM_EMBED_PROVIDER, default "ollama"
- model: LLM_EMBED_MODEL, default "nomic-embed-text" (768-dim)
- host: OLLAMA_HOST, default http://localhost:11434
- "openai" uses text-embedding-3-small via OPENAI_API_KEY; "fake" is the
  offline FakeEmbedder for plumbing tests only.

A chat helper command can stand in for a key:
- LLM_CHAT_HELPER: a command that reads {"model","messages","temperature"}
  JSON on stdin and prints the reply text on stdout. Used to call DeepSeek
  through a stored credential without putting the key in the environment.

For offline development / tests, FakeEmbedder gives deterministic,
content-based vectors so ingest + retrieval can be exercised without any
model. It is NOT a real embedding model: its similarities are only
useful for smoke-testing the plumbing, never for judging retrieval
quality.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

DEFAULT_CHAT_MODEL = os.environ.get("LLM_CHAT_MODEL", "gpt-5-mini")
DEFAULT_EMBED_MODEL = os.environ.get("LLM_EMBED_MODEL", "text-embedding-3-small")
DEEPSEEK_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


class LLMClient:
    """Chat + embeddings through an OpenAI-compatible API."""

    def __init__(self, api_key: str | None = None,
                 chat_model: str = DEFAULT_CHAT_MODEL,
                 embed_model: str = DEFAULT_EMBED_MODEL,
                 base_url: str | None = None):
        api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "No API key: set OPENAI_API_KEY in the environment "
                "to use the LLM API."
            )
        from openai import OpenAI  # imported lazily so offline code paths work

        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self.chat_model = chat_model
        self.embed_model = embed_model

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        resp = self._client.chat.completions.create(
            model=self.chat_model,
            messages=messages,
            temperature=temperature,
        )
        return resp.choices[0].message.content or ""

    def embed(self, texts: list[str], task: str = "document") -> list[list[float]]:
        """Embed a batch of texts. Returns one vector per text.

        task is accepted for API compatibility with OllamaEmbedder
        (which prefixes by task); OpenAI's embedding model needs none.
        """
        out: list[list[float]] = []
        for i in range(0, len(texts), 100):
            batch = texts[i:i + 100]
            resp = self._client.embeddings.create(
                model=self.embed_model, input=batch
            )
            out.extend([d.embedding for d in resp.data])
        return out


class _HelperChat:
    """Chat via an external helper command (stdin JSON in, reply text out)."""

    def __init__(self, command: str, model: str):
        self._command = command
        self._model = model

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        payload = json.dumps({
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
        }).encode("utf-8")
        proc = subprocess.run(
            self._command.split(), input=payload,
            capture_output=True, timeout=180,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Chat helper failed ({self._command}): "
                f"{proc.stderr.decode('utf-8', 'replace').strip()}"
            )
        return proc.stdout.decode("utf-8").strip()


def get_chat_fn():
    """Return a chat function for the configured provider.

    DeepSeek first (DEEPSEEK_API_KEY, model deepseek-flash by default),
    then OpenAI (OPENAI_API_KEY), then an LLM_CHAT_HELPER command.
    Raises RuntimeError when none is available.
    """
    if os.environ.get("DEEPSEEK_API_KEY"):
        client = LLMClient(
            api_key=os.environ["DEEPSEEK_API_KEY"],
            chat_model=os.environ.get("LLM_CHAT_MODEL", "deepseek-flash"),
            base_url=DEEPSEEK_BASE_URL,
        )
        return client.chat
    if os.environ.get("OPENAI_API_KEY"):
        return LLMClient().chat
    helper = os.environ.get("LLM_CHAT_HELPER")
    if helper:
        return _HelperChat(
            helper, os.environ.get("LLM_CHAT_MODEL", "deepseek-flash"),
        ).chat
    raise RuntimeError(
        "No chat API key: set DEEPSEEK_API_KEY (or OPENAI_API_KEY) in the "
        "environment, or set LLM_CHAT_HELPER to a command that serves "
        "chat completions."
    )


class OllamaEmbedder:
    """Embeddings from a local Ollama server (default nomic-embed-text).

    The task argument exists for API compatibility with embedders that
    need different prefixes per task. nomic-embed-text via Ollama scores
    worse here with the usual search_query/search_document prefixes
    (measured 2026-11-16: prefixed retrieval recall 0/15 vs 2/15
    unprefixed on the golden set), so no prefix is applied.
    """

    def __init__(self, model: str = "nomic-embed-text",
                 host: str = OLLAMA_HOST):
        # NOTE: DEFAULT_EMBED_MODEL is the OpenAI default; the Ollama
        # default is set by get_embedder() below.
        self.model = model
        self.host = host.rstrip("/")
        try:
            with urllib.request.urlopen(self.host + "/api/tags",
                                        timeout=5) as r:
                r.read()
        except Exception as e:
            raise RuntimeError(
                "Ollama is not reachable at "
                f"{self.host}. Start it with `ollama serve` (and pull the "
                f"model once with `ollama pull {model}`), or set "
                "LLM_EMBED_PROVIDER=openai|fake."
            ) from e

    def embed(self, texts: list[str], task: str = "document") -> list[list[float]]:
        """Embed texts. task is accepted for API compatibility and
        ignored: no prefix is applied (see the class docstring)."""
        out: list[list[float]] = []
        for i in range(0, len(texts), 100):
            out.extend(self._embed_batch(texts[i:i + 100]))
        return out

    def _post_json(self, path: str, payload: dict) -> dict:
        """POST JSON and return the parsed response.

        Retries a few times: Ollama unloads the model after a while idle,
        and the first request while it reloads can fail with a transient
        404 (or a connection error). Sleeping and retrying covers that
        window instead of failing the whole ingest/eval run.
        """
        data = json.dumps(payload).encode("utf-8")
        last_exc: Exception | None = None
        for attempt in range(4):
            req = urllib.request.Request(
                self.host + path, data=data,
                headers={"Content-Type": "application/json"}, method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.loads(r.read())
            except (urllib.error.HTTPError, urllib.error.URLError) as e:
                last_exc = e
                if attempt < 3:
                    time.sleep(2)
        raise last_exc  # type: ignore[misc]

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        try:
            return self._post_json(
                "/api/embed", {"model": self.model, "input": batch}
            )["embeddings"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        # Older Ollama: /api/embeddings takes one prompt per call.
        vecs = []
        for text in batch:
            vecs.append(self._post_json(
                "/api/embeddings", {"model": self.model, "prompt": text}
            )["embedding"])
        return vecs


class FakeEmbedder:
    """Deterministic bag-of-words vectors for offline smoke tests.

    Each token hashes into one of ``dim`` buckets; the vector is L2
    normalised, so cosine similarity roughly reflects word overlap.
    Good enough to check that ingest -> retrieve -> answer plumbing works
    end to end. Never use it to tune thresholds or judge quality.
    """

    def __init__(self, dim: int = 512):
        self.dim = dim

    def embed(self, texts: list[str], task: str = "document") -> list[list[float]]:
        vecs = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in _TOKEN_RE.findall(text.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vecs.append([v / norm for v in vec])
        return vecs


def get_embedder():
    """Return an embedding function for the configured provider.

    Default is local Ollama (nomic-embed-text, 768-dim). Set
    LLM_EMBED_PROVIDER=openai for text-embedding-3-small via OPENAI_API_KEY,
    or =fake for the offline FakeEmbedder. Raises RuntimeError when the
    configured provider is not reachable.
    """
    provider = os.environ.get("LLM_EMBED_PROVIDER", "ollama")
    if provider == "openai":
        return LLMClient().embed
    if provider == "fake":
        return FakeEmbedder().embed
    if provider == "ollama":
        model = os.environ.get("LLM_EMBED_MODEL", "nomic-embed-text")
        return OllamaEmbedder(model=model).embed
    raise RuntimeError(
        f"Unknown LLM_EMBED_PROVIDER: {provider!r} "
        "(expected ollama, openai or fake)"
    )


def describe_embedder() -> str:
    """Short human-readable description of the configured embedder."""
    provider = os.environ.get("LLM_EMBED_PROVIDER", "ollama")
    if provider == "openai":
        return ("openai:"
                + os.environ.get("LLM_EMBED_MODEL", "text-embedding-3-small"))
    if provider == "fake":
        return "fake:512-dim"
    return ("ollama:"
            + os.environ.get("LLM_EMBED_MODEL", "nomic-embed-text")
            + f" (768-dim) @ {OLLAMA_HOST}")
