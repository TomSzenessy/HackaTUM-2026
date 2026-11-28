"""Text -> normalised vectors, through one of four backends selected explicitly or via environment:

  1. `local-st`: Local `sentence-transformers` running `google/embeddinggemma-2` with
     selective text-only loading (`vision_config=None, audio_config=None` -> 270M params),
     safe `bfloat16`/`float32` precision (never `float16`), and Matryoshka truncation (256d/768d).
  2. `ollama`: Local Ollama native `/api/embed` (e.g. `embeddinggemma-2`).
  3. `openai`: Any OpenAI-compatible `/v1/embeddings` endpoint.
  4. `local-tfidf`: 100% deterministic pure-Python identifier-semantic TF-IDF fallback for offline CI.

Plus the vector math the detectors share (cosine similarity and distance, mean vector).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass
from typing import Any

from engine.core.envfile import get_setting


DEFAULT_HF_EMBEDDING_MODEL = "google/embeddinggemma-2"
DEFAULT_OLLAMA_MODEL = "embeddinggemma-2"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_TRUNCATE_DIM = 256  # MRL 3x storage savings with near-lossless MTEB Code (76.18 vs 78.68)
EMBED_BATCH_SIZE = 32
MAX_TEXT_CHARS = 1800

# Cached local SentenceTransformer models keyed by (model_name, truncate_dim)
_ST_MODEL_CACHE: dict[tuple[str, int | None], Any] = {}

_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\b)|[A-Z]?[a-z]+|\d+")
_STOPWORDS = frozenset(
    {
        "get",
        "set",
        "is",
        "has",
        "the",
        "and",
        "for",
        "with",
        "from",
        "this",
        "that",
        "void",
        "return",
        "public",
        "private",
        "fix",
        "feat",
        "chore",
        "refactor",
        "update",
        "add",
        "remove",
        "merge",
        "impl",
        "service",
        "class",
        "method",
        "to",
        "in",
        "of",
        "on",
        "a",
        "an",
        # prompt scaffolding words must not shape local-tfidf vectors (#23)
        "title",
        "text",
        "module",
        "layer",
        "task",
        "query",
        "clustering",
        "retrieval",
        "fields",
        "methods",
        "identifiers",
    }
)


@dataclass(frozen=True)
class EmbeddingBatchResult:
    vectors: list[list[float]]
    backend: str  # "local-st" | "ollama" | "openai" | "local-tfidf"
    model: str
    dimensions: int
    elapsed_ms: float


def _tokenize_semantic(text: str) -> list[str]:
    """Split camelCase, snake_case, and prose into normalized semantic stems."""
    raw_tokens = _CAMEL_RE.findall(text)
    tokens: list[str] = []
    for tok in raw_tokens:
        low = tok.lower()
        if len(low) >= 3 and low not in _STOPWORDS:
            tokens.append(low)
    return tokens


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    return max(-1.0, min(1.0, dot))


def cosine_distance(a: list[float], b: list[float]) -> float:
    return round(1.0 - cosine_similarity(a, b), 4)


def mean_vector(vecs: list[list[float]]) -> list[float]:
    if not vecs:
        return []
    dim = len(vecs[0])
    acc = [0.0] * dim
    for v in vecs:
        for i in range(dim):
            acc[i] += v[i]
    return _normalize([x / len(vecs) for x in acc])


def _local_tfidf_embeddings(texts: list[str], dim: int = 128) -> list[list[float]]:
    """Deterministic feature-hashed TF-IDF embeddings for offline semantic clustering."""
    tokenized = [_tokenize_semantic(t) for t in texts]
    n_docs = max(1, len(tokenized))
    df: Counter[str] = Counter()
    for toks in tokenized:
        for t in set(toks):
            df[t] += 1

    vectors: list[list[float]] = []
    for toks in tokenized:
        vec = [0.0] * dim
        tf = Counter(toks)
        for tok, count in tf.items():
            idf = math.log((n_docs + 1) / (df[tok] + 1)) + 1.0
            weight = (1.0 + math.log(count)) * idf
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight
        vectors.append(_normalize(vec))
    return vectors


def _get_sentence_transformer(model_name: str, truncate_dim: int | None = None) -> Any:
    """Load `google/embeddinggemma-2` selectively in 270M text-only mode with safe precision."""
    key = (model_name, truncate_dim)
    if key in _ST_MODEL_CACHE:
        return _ST_MODEL_CACHE[key]

    import torch
    from sentence_transformers import SentenceTransformer

    # EmbeddingGemma 2 invariant: NEVER use float16 (causes NaN/degradation).
    # Use bfloat16 on CUDA/MPS when supported, else float32.
    if torch.cuda.is_available() and torch.cuda.is_bf16_supported():
        dtype = torch.bfloat16
        device = "cuda"
    elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        dtype = torch.float32
        device = "mps"
    else:
        dtype = torch.float32
        device = "cpu"

    kwargs: dict[str, Any] = {
        "device": device,
        "model_kwargs": {"torch_dtype": dtype},
    }
    if truncate_dim is not None:
        kwargs["truncate_dim"] = truncate_dim

    # Selective text-only encoder loading for EmbeddingGemma 2 (270M instead of 740M)
    if "embeddinggemma-2" in model_name.lower():
        kwargs["config_kwargs"] = {"vision_config": None, "audio_config": None}

    st_model = SentenceTransformer(model_name, **kwargs)
    _ST_MODEL_CACHE[key] = st_model
    return st_model


def _embed_via_sentence_transformers(
    texts: list[str],
    model_name: str,
    truncate_dim: int | None = None,
) -> list[list[float]]:
    st_model = _get_sentence_transformer(model_name, truncate_dim=truncate_dim)
    clipped = [t[:MAX_TEXT_CHARS] for t in texts]
    raw = st_model.encode(
        clipped,
        batch_size=EMBED_BATCH_SIZE,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    return [[float(x) for x in row] for row in raw]


def _embed_via_ollama(
    texts: list[str],
    model: str,
    base_url: str,
    timeout: float = 60.0,
) -> list[list[float]]:
    """Call Ollama native `/api/embed` in batches and return L2-normalized vectors."""
    endpoint = base_url.rstrip("/")
    if endpoint.endswith("/v1"):
        endpoint = endpoint[:-3]
    url = f"{endpoint}/api/embed"

    all_vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = [t[:MAX_TEXT_CHARS] for t in texts[i : i + EMBED_BATCH_SIZE]]
        body = json.dumps({"model": model, "input": batch, "truncate": True}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        embs = payload.get("embeddings")
        if not isinstance(embs, list) or len(embs) != len(batch):
            raise RuntimeError(f"Unexpected Ollama /api/embed response shape for model {model}")
        all_vectors.extend(_normalize([float(x) for x in vec]) for vec in embs)
    return all_vectors


def _embed_via_openai(
    texts: list[str],
    model: str,
    base_url: str | None,
    api_key: str,
) -> list[list[float]]:
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)
    all_vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = [t[:MAX_TEXT_CHARS] for t in texts[i : i + EMBED_BATCH_SIZE]]
        resp = client.embeddings.create(model=model, input=batch)
        all_vectors.extend(_normalize([float(x) for x in item.embedding]) for item in resp.data)
    return all_vectors


def _warn_fallback(backend: str, exc: Exception) -> None:
    print(f"[checkgpt] embeddings: {backend} backend failed ({type(exc).__name__}); falling back", file=sys.stderr)


def embed_texts_detailed(
    texts: list[str],
    model: str | None = None,
    base_url: str | None = None,
    backend: str | None = None,
    truncate_dim: int | None = None,
    strict: bool = False,
) -> EmbeddingBatchResult:
    """Embed texts using local SentenceTransformers (`google/embeddinggemma-2`), Ollama, OpenAI, or TF-IDF."""
    t0 = time.perf_counter()
    if not texts:
        return EmbeddingBatchResult([], "local-tfidf", "none", 0, 0.0)

    resolved_backend = backend or get_setting("EMBEDDING_BACKEND")
    resolved_url = base_url or get_setting("EMBEDDING_BASE_URL")
    resolved_model = model or get_setting("EMBEDDING_MODEL")
    api_key = get_setting("EMBEDDING_API_KEY") or get_setting("OPENAI_API_KEY")

    # Auto-detect local SentenceTransformers if a HuggingFace repo ID (e.g. google/embeddinggemma-2) is passed
    if resolved_backend == "local-st" or (
        resolved_backend is None and resolved_model and "/" in resolved_model and not resolved_url
    ):
        hf_model = resolved_model or DEFAULT_HF_EMBEDDING_MODEL
        try:
            vecs = _embed_via_sentence_transformers(texts, hf_model, truncate_dim=truncate_dim)
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return EmbeddingBatchResult(vecs, "local-st", hf_model, len(vecs[0]), ms)
        except Exception as exc:
            if strict:
                raise
            _warn_fallback("local-st", exc)

    # Ollama native `/api/embed` (an explicit backend always wins over URL heuristics, #23)
    if resolved_backend == "ollama" or (
        resolved_backend is None
        and resolved_url
        and ("11434" in resolved_url or not resolved_url.rstrip("/").endswith("/v1"))
    ):
        o_model = resolved_model or DEFAULT_OLLAMA_MODEL
        o_url = resolved_url or DEFAULT_OLLAMA_URL
        try:
            vecs = _embed_via_ollama(texts, model=o_model, base_url=o_url)
            if truncate_dim and len(vecs[0]) > truncate_dim:
                vecs = [_normalize(v[:truncate_dim]) for v in vecs]
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return EmbeddingBatchResult(vecs, "ollama", o_model, len(vecs[0]), ms)
        except Exception as exc:
            if strict:
                raise
            _warn_fallback("ollama", exc)

    # OpenAI-compatible `/v1/embeddings`
    if resolved_backend != "local-tfidf" and (
        resolved_backend == "openai"
        or resolved_url
        or (api_key and get_setting("USE_REMOTE_EMBEDDINGS") == "1")
    ):
        try:
            vecs = _embed_via_openai(
                texts,
                model=resolved_model or DEFAULT_OLLAMA_MODEL,
                base_url=resolved_url or get_setting("OPENAI_BASE_URL"),
                api_key=api_key or "local",
            )
            if truncate_dim and len(vecs[0]) > truncate_dim:
                vecs = [_normalize(v[:truncate_dim]) for v in vecs]
            ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return EmbeddingBatchResult(vecs, "openai", resolved_model or DEFAULT_OLLAMA_MODEL, len(vecs[0]), ms)
        except Exception as exc:
            if strict:
                raise
            _warn_fallback("openai", exc)

    # Deterministic offline TF-IDF fallback (honours truncate_dim like the neural backends, #23)
    vecs = _local_tfidf_embeddings(texts)
    if truncate_dim and vecs and len(vecs[0]) > truncate_dim:
        vecs = [_normalize(v[:truncate_dim]) for v in vecs]
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return EmbeddingBatchResult(vecs, "local-tfidf", "tfidf-128", len(vecs[0]), ms)
