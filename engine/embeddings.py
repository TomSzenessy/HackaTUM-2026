"""Phase 3 Selective Embeddings (Gatekeeper), DuckDB Vector Search & Commit Clustering.

Supported embedding backends (selected explicitly or via environment):
  1. `local-st`: Local `sentence-transformers` running `google/embeddinggemma-2` with
     selective text-only loading (`vision_config=None, audio_config=None` -> 270M params),
     safe `bfloat16`/`float32` precision (never `float16`), and Matryoshka truncation (256d/768d).
  2. `ollama`: Local Ollama native `/api/embed` (e.g. `embeddinggemma-2`).
  3. `openai`: Any OpenAI-compatible `/v1/embeddings` endpoint.
  4. `local-tfidf`: 100% deterministic pure-Python identifier-semantic TF-IDF fallback for offline CI.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import time
from functools import lru_cache
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from engine.config import SEVERITY_WEIGHTS
from engine.db import AnalysisDB
from engine.envfile import get_setting
from engine.git_forensics import GitForensics
from engine.graph import GraphAnalysis
from engine.models import (
    CoChangePartner,
    EvidenceRef,
    FileDependencyRef,
    FileInspection,
    FileSymbol,
    RelatedDoc,
    ScoreBreakdown,
    SemanticNeighbor,
)
from engine.parser import ClassInfo, MethodInfo, ParsedFile
from engine.scoring import DeterministicFinding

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


def _mean_vector(vecs: list[list[float]]) -> list[float]:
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


def embed_texts(
    texts: list[str],
    model: str | None = None,
    base_url: str | None = None,
    backend: str | None = None,
    truncate_dim: int | None = None,
) -> list[list[float]]:
    """Convenience wrapper returning normalized embedding vectors."""
    return embed_texts_detailed(
        texts, model=model, base_url=base_url, backend=backend, truncate_dim=truncate_dim
    ).vectors


@lru_cache(maxsize=512)
def _file_lines(path: str) -> tuple[str, ...]:
    """Each suspicious file is read once, not once per method (#23)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return tuple(handle.read().splitlines())
    except OSError:
        return ()


def _read_code_window(pf: ParsedFile, start_line: int, end_line: int, max_chars: int = 900) -> str:
    lines = _file_lines(str(pf.source.abs_path))
    if not lines:
        return ""
    snippet = "\n".join(lines[max(0, start_line - 1) : min(len(lines), end_line)])
    return snippet[:max_chars]


def _class_doc(pf: ParsedFile, cls: ClassInfo) -> str:
    """Format a class document using EmbeddingGemma 2 retrieval-friendly title/text structure."""
    method_names = ", ".join(m.method_name for m in cls.methods[:25])
    field_names = ", ".join(sorted(cls.fields)[:25])
    return (
        f"title: {cls.name} ({pf.source.module}) | "
        f"text: Class {cls.name} in module {pf.source.module} (layer {pf.source.layer}). "
        f"Fields: {field_names}. Methods: {method_names}."
    )


def _method_doc(pf: ParsedFile, cls: ClassInfo, method: MethodInfo) -> str:
    """Format a method document combining signature, identifiers, and actual source body."""
    body = _read_code_window(pf, method.start_line, method.end_line, max_chars=900)
    refs = " ".join(sorted(method.referenced_fields)[:30])
    return (
        f"title: {method.method_name} | "
        f"text: Method {method.method_name} identifiers: {refs}.\n{body}"
    )


def _commit_doc(message: str) -> str:
    return f"task: clustering | query: {message}"


MAX_CANDIDATE_CLASSES = 250


def candidate_classes(
    suspicious_pairs: list[tuple[ParsedFile, ClassInfo]],
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
) -> list[tuple[ParsedFile, ClassInfo]]:
    """Classes worth comparing a suspicious class's methods against (#23): the suspicious classes,
    classes in files they import or are imported by, then the rest of their modules, capped at
    MAX_CANDIDATE_CLASSES (was: every class in the repository)."""
    by_path = {pf.source.rel_path: pf for pf in parsed_files}
    suspicious_paths = {pf.source.rel_path for pf, _ in suspicious_pairs}
    modules = {pf.source.module for pf, _ in suspicious_pairs}
    neighbours: set[str] = set()
    for e in graph.edges:
        if e.source_file in suspicious_paths:
            neighbours.add(e.target_file)
        if e.target_file in suspicious_paths:
            neighbours.add(e.source_file)
    tiers = [
        sorted(suspicious_paths),
        sorted(neighbours - suspicious_paths),
        sorted(pf.source.rel_path for pf in parsed_files if pf.source.module in modules) ,
    ]
    picked: list[tuple[ParsedFile, ClassInfo]] = []
    seen: set[tuple[str, str]] = set()
    for tier in tiers:
        for path in tier:
            pf = by_path.get(path)
            for cls in pf.classes if pf else []:
                key = (path, cls.name)
                if len(cls.methods) >= 2 and key not in seen:
                    seen.add(key)
                    picked.append((pf, cls))
                    if len(picked) >= MAX_CANDIDATE_CLASSES:
                        return picked
    return picked


def detect_misplaced_methods(
    db: AnalysisDB,
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    git_data: GitForensics,
    snapshot: str = "HEAD",
    min_loc: int = 300,
    min_fan_in: int = 5,
    min_lcom: float = 0.7,
    max_findings: int = 4,
    embedding_model: str | None = None,
    embedding_url: str | None = None,
    embedding_backend: str | None = None,
    truncate_dim: int | None = None,
) -> list[DeterministicFinding]:
    """Phase 3 Gatekeeper: selectively embed suspicious classes and find misplaced outlier methods."""
    suspicious = db.query_suspicious_classes(
        snapshot=snapshot,
        min_loc=min_loc,
        min_fan_in=min_fan_in,
        min_lcom=min_lcom,
    )
    if not suspicious:
        return []

    by_path = {pf.source.rel_path: pf for pf in parsed_files}

    suspicious_pairs: list[tuple[ParsedFile, ClassInfo]] = []
    for path, cname, *_ in suspicious[:12]:
        pf = by_path.get(path)
        if not pf:
            continue
        cls = next((c for c in pf.classes if c.name == cname), None)
        if cls and len(cls.methods) >= 3:
            suspicious_pairs.append((pf, cls))

    if not suspicious_pairs:
        return []

    all_classes = candidate_classes(suspicious_pairs, parsed_files, graph)
    if len(all_classes) < 2:
        return []

    class_keys = [f"{pf.source.rel_path}::{cls.name}" for pf, cls in all_classes]
    class_docs = [_class_doc(pf, cls) for pf, cls in all_classes]

    method_records: list[tuple[ParsedFile, ClassInfo, int]] = []
    method_docs: list[str] = []
    for pf, cls in suspicious_pairs:
        for m_idx, m in enumerate(cls.methods):
            if m.method_name == "<init>":
                continue
            method_records.append((pf, cls, m_idx))
            method_docs.append(_method_doc(pf, cls, m))

    if not method_records:
        return []

    batch = embed_texts_detailed(
        class_docs + method_docs,
        model=embedding_model,
        base_url=embedding_url,
        backend=embedding_backend,
        truncate_dim=truncate_dim,
    )
    class_vecs = dict(zip(class_keys, batch.vectors[: len(class_keys)]))
    method_vecs = batch.vectors[len(class_keys) :]

    vector_rows: list[tuple[str, str, str, list[float]]] = []
    for key, vec in class_vecs.items():
        vector_rows.append((snapshot, "class", key, vec))

    methods_by_class: dict[str, list[tuple[int, list[float]]]] = {}
    for rec_idx, (pf, cls, m_idx) in enumerate(method_records):
        ckey = f"{pf.source.rel_path}::{cls.name}"
        m = cls.methods[m_idx]
        mkey = f"{ckey}.{m.method_name}:{m.start_line}"
        mvec = method_vecs[rec_idx]
        vector_rows.append((snapshot, "method", mkey, mvec))
        methods_by_class.setdefault(ckey, []).append((rec_idx, mvec))

    db.insert_vectors(vector_rows)

    is_neural = batch.backend in ("local-st", "ollama", "openai")
    min_loo_dist = 0.18 if is_neural else 0.45
    min_class_margin = 0.04 if is_neural else 0.12
    max_target_dist = 0.65

    findings: list[DeterministicFinding] = []
    for ckey, m_entries in methods_by_class.items():
        if len(m_entries) < 3:
            continue
        own_class_vec = class_vecs.get(ckey)

        for entry_idx, (rec_idx, mvec) in enumerate(m_entries):
            pf, cls, m_idx = method_records[rec_idx]
            m = cls.methods[m_idx]
            local_field_hits = len(m.referenced_fields & cls.fields)

            # Leave-one-out method centroid (avoids pulling the centroid toward the outlier itself)
            peer_vecs = [v for j, (_, v) in enumerate(m_entries) if j != entry_idx]
            loo_centroid = _mean_vector(peer_vecs)
            dist_loo = cosine_distance(mvec, loo_centroid)

            # Apples-to-apples distance against own class document vs. nearest foreign class document
            dist_own_class = cosine_distance(mvec, own_class_vec) if own_class_vec else dist_loo

            # Nearest foreign class among the (<= MAX_CANDIDATE_CLASSES) embedded candidates, in memory:
            # one pass instead of one DuckDB scan per method (#23). Vectors are L2-normalised.
            best = max(
                ((k, cosine_similarity(mvec, v)) for k, v in class_vecs.items() if k != ckey),
                key=lambda kv: (kv[1], kv[0]),
                default=None,
            )
            if best is None or not math.isfinite(best[1]):
                continue
            best_target_key, best_target_sim = best[0], round(best[1], 6)
            best_target_dist = round(1.0 - float(best_target_sim), 4)

            margin = round(dist_own_class - best_target_dist, 4)
            if (
                dist_loo >= min_loo_dist
                and margin >= min_class_margin
                and best_target_dist <= max_target_dist
            ):
                tgt_path, tgt_cls_name = best_target_key.split("::", 1)
                tgt_pf = by_path[tgt_path]
                fan_in = max(1, graph.file_fan_in.get(pf.source.rel_path, 0))
                churn = max(1, git_data.file_churn.get(pf.source.rel_path, 0))
                sev = SEVERITY_WEIGHTS["misplaced_method"] * (1.0 + margin * 2.5)
                score = round(sev * fan_in * max(1.0, churn ** 0.5), 2)

                findings.append(
                    DeterministicFinding(
                        id=f"misplaced-{hashlib.sha1(f'{ckey}.{m.method_name}:{m.start_line}'.encode()).hexdigest()[:8]}",  # overloads stay distinct (#22)
                        category="misplaced_method",
                        severity="high" if score >= 80 else "medium",
                        title=f"Misplaced method: Move {cls.name}.{m.method_name}() to {tgt_cls_name}",
                        score=score,
                        score_breakdown=ScoreBreakdown(
                            severity=round(sev, 2), reach=float(fan_in), churn=float(churn)
                        ),
                        deterministic_facts=[
                            f"Gatekeeper selected {cls.name} (LOC={cls.loc}, Fan-In={fan_in}, LCOM={cls.lcom:.2f}).",
                            f"Method {m.method_name}() (lines {m.start_line}-{m.end_line}) accesses {local_field_hits} local fields of {cls.name}.",
                            f"DuckDB vector search ({batch.backend}:{batch.model}, {batch.dimensions}d): LOO peer-centroid distance = {dist_loo:.2f}; distance to own class {cls.name} = {dist_own_class:.2f} vs. nearest target {tgt_cls_name} = {best_target_dist:.2f} (margin +{margin:.2f}).",
                        ],
                        affected_nodes=sorted(
                            {pf.source.rel_path, tgt_path, pf.source.module, tgt_pf.source.module}
                        ),
                        affected_edges=[],
                        evidence_refs=[
                            EvidenceRef(
                                file=pf.source.rel_path,
                                start_line=m.start_line,
                                end_line=m.end_line,
                                symbol=f"{cls.name}.{m.method_name}",
                                note=f"Suggested target: {tgt_cls_name} ({PurePosixPath(tgt_path).name})",
                            )
                        ],
                        default_diagnosis=(
                            f"{cls.name}.{m.method_name}() is a semantic outlier inside a low-cohesion class "
                            f"(LCOM={cls.lcom:.2f}) and aligns much closer with {tgt_cls_name}'s domain vocabulary."
                        ),
                        default_fix=(
                            f"Move {m.method_name}() from {cls.name} into {tgt_cls_name} ({tgt_path}) "
                            "and delegate or update direct callers."
                        ),
                    )
                )

    findings.sort(key=lambda f: (-f.score, f.id))
    return findings[:max_findings]


def assign_commit_topics(vectors: list[list[float]], similarity_threshold: float) -> list[int]:
    """Assign topics in input order against their first vector, with stable ties."""
    representatives: list[list[float]] = []
    assignments = []
    for vec in vectors:
        best_idx = -1
        best_sim = -1.0
        for idx, representative in enumerate(representatives):
            sim = cosine_similarity(vec, representative)
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx < 0 or best_sim < similarity_threshold:
            best_idx = len(representatives)
            representatives.append(vec)
        assignments.append(best_idx + 1)
    return assignments


def commit_topic_threshold(backend: str) -> float:
    return 0.25 if backend == "local-tfidf" else 0.82


def _cluster_commit_messages(
    messages: list[str],
    vecs: list[list[float]],
    similarity_threshold: float,
) -> list[list[str]]:
    clusters: dict[int, list[str]] = {}
    for message, topic in zip(messages, assign_commit_topics(vecs, similarity_threshold)):
        clusters.setdefault(topic, []).append(message)
    return sorted(clusters.values(), key=lambda c: (-len(c), c[0]))


def detect_divergent_change_clusters(
    db: AnalysisDB,
    parsed_files: list[ParsedFile],
    graph: GraphAnalysis,
    snapshot: str = "HEAD",
    min_commits: int = 6,
    min_clusters: int = 3,
    max_findings: int = 3,
    embedding_model: str | None = None,
    embedding_url: str | None = None,
    embedding_backend: str | None = None,
    truncate_dim: int | None = None,
) -> list[DeterministicFinding]:
    """Phase 3 Commit-Message Clustering: flag high-churn files changed for too many unrelated reasons."""
    file_commits = db.query_high_churn_commits(snapshot=snapshot, min_commits=min_commits)
    if not file_commits:
        return []

    by_path = {pf.source.rel_path: pf for pf in parsed_files}
    findings: list[DeterministicFinding] = []
    vector_rows: list[tuple[str, str, str, list[float]]] = []

    for rel_path, raw_msgs in sorted(file_commits.items()):
        pf = by_path.get(rel_path)
        if not pf:
            continue
        distinct_msgs = list(dict.fromkeys(m.strip() for m in raw_msgs if m.strip()))
        if len(distinct_msgs) < min_commits:
            continue

        batch = embed_texts_detailed(
            [_commit_doc(m) for m in distinct_msgs],
            model=embedding_model,
            base_url=embedding_url,
            backend=embedding_backend,
            truncate_dim=truncate_dim,
        )
        sim_threshold = commit_topic_threshold(batch.backend)
        clusters = _cluster_commit_messages(distinct_msgs, batch.vectors, sim_threshold)
        if len(clusters) < min_clusters:
            continue

        vector_rows.append((snapshot, "commit_cluster", rel_path, _mean_vector(batch.vectors)))

        reach = max(1, graph.file_fan_in.get(rel_path, 0))
        churn = len(raw_msgs)
        sev = SEVERITY_WEIGHTS["divergent_change"] * min(2.0, 0.7 + len(clusters) * 0.25)
        score = round(sev * reach * max(1.0, churn ** 0.5), 2)

        sample_themes = "; ".join(f'"{c[0][:48]}" ({len(c)}x)' for c in clusters[:4])
        findings.append(
            DeterministicFinding(
                id=f"divergent-{hashlib.sha1(rel_path.encode()).hexdigest()[:8]}",
                category="divergent_change",
                severity="high" if score >= 80 else "medium",
                title=f"Divergent change ({len(clusters)} unrelated commit clusters): {PurePosixPath(rel_path).name}",
                score=score,
                score_breakdown=ScoreBreakdown(
                    severity=round(sev, 2), reach=float(reach), churn=float(churn)
                ),
                deterministic_facts=[
                    f"{rel_path} was modified in {churn} commits spanning {len(clusters)} semantically disjoint commit-message clusters ({batch.backend}:{batch.model}, {batch.dimensions}d).",
                    f"Representative unrelated change reasons: {sample_themes}.",
                    f"File metrics: LOC={pf.loc}, LCOM={pf.lcom:.2f}, Fan-In={graph.file_fan_in.get(rel_path, 0)}.",
                ],
                affected_nodes=[rel_path, pf.source.module],
                affected_edges=[],
                evidence_refs=[
                    EvidenceRef(
                        file=rel_path,
                        start_line=1,
                        end_line=min(35, pf.total_lines),
                        note=f"{len(clusters)} disjoint commit themes across {churn} commits",
                    )
                ],
                default_diagnosis=(
                    f"{PurePosixPath(rel_path).name} suffers from Divergent Change: unrelated business concerns "
                    f"({len(clusters)} distinct commit clusters) repeatedly force edits to the same file."
                ),
                default_fix=(
                    f"Decompose {PurePosixPath(rel_path).name} by change axis (one cohesive class/module per "
                    "independent feature concern) so future changes remain localized."
                ),
            )
        )

    db.insert_vectors(vector_rows)
    findings.sort(key=lambda f: (-f.score, f.id))
    return findings[:max_findings]


def _extract_doc_title_and_excerpt(rel_path: str, text: str) -> tuple[str, str]:
    title = PurePosixPath(rel_path).stem.replace("-", " ").replace("_", " ").title()
    excerpt_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--"):
            continue
        if stripped.startswith("# ") and title == PurePosixPath(rel_path).stem.replace("-", " ").replace("_", " ").title():
            title = stripped[2:].strip()
            continue
        if not stripped.startswith("#") and not stripped.startswith("|") and not stripped.startswith("```"):
            excerpt_lines.append(stripped)
            if len(" ".join(excerpt_lines)) >= 180:
                break
    excerpt = " ".join(excerpt_lines)[:200].strip() or f"Documentation file {rel_path}"
    return title, excerpt


def _file_embedding_doc(pf: ParsedFile) -> str:
    cls_names = ", ".join(c.name for c in pf.classes[:8])
    method_names = ", ".join(m.method_name for m in pf.methods[:20])
    return (
        f"title: {PurePosixPath(pf.source.rel_path).name} ({pf.source.module}) | "
        f"text: Path {pf.source.rel_path}. Layer {pf.source.layer}. Language {pf.source.language}. "
        f"Classes: {cls_names}. Methods: {method_names}."
    )


def build_file_inspections(
    db: AnalysisDB,
    parsed_files: list[ParsedFile],
    doc_files: list[tuple[str, Any]],
    graph: GraphAnalysis,
    git_data: GitForensics,
    snapshot: str = "HEAD",
    max_inspected_files: int = 120,
    embedding_model: str | None = None,
    embedding_url: str | None = None,
    embedding_backend: str | None = None,
    truncate_dim: int | None = None,
) -> dict[str, FileInspection]:
    """Build DuckDB embedding-backed File X-Ray inspections (imports, callers, similar files, related docs)."""
    if not parsed_files:
        return {}

    by_path = {pf.source.rel_path: pf for pf in parsed_files}

    # Index incoming & outgoing edges per file
    outgoing: dict[str, list[FileDependencyRef]] = {}
    incoming: dict[str, list[FileDependencyRef]] = {}
    for e in graph.edges:
        src_pf = by_path.get(e.source_file)
        tgt_pf = by_path.get(e.target_file)
        if not src_pf or not tgt_pf:
            continue
        outgoing.setdefault(e.source_file, []).append(
            FileDependencyRef(
                file_id=e.target_file,
                label=PurePosixPath(e.target_file).name,
                module=e.target_module,
                layer=tgt_pf.source.layer,
                edge_type=e.edge_type,  # type: ignore[arg-type]
                is_cycle=e.is_cycle,
                is_violation=e.is_layer_violation or e.is_archunit_violation,
                rule_violated=e.rule_violated,
            )
        )
        incoming.setdefault(e.target_file, []).append(
            FileDependencyRef(
                file_id=e.source_file,
                label=PurePosixPath(e.source_file).name,
                module=e.source_module,
                layer=src_pf.source.layer,
                edge_type=e.edge_type,  # type: ignore[arg-type]
                is_cycle=e.is_cycle,
                is_violation=e.is_layer_violation or e.is_archunit_violation,
                rule_violated=e.rule_violated,
            )
        )

    cochange_map: dict[str, list[CoChangePartner]] = {}
    for pair in git_data.cochange_pairs:
        if pair.file_a in by_path and pair.file_b in by_path:
            cochange_map.setdefault(pair.file_a, []).append(
                CoChangePartner(
                    file_id=pair.file_b,
                    label=PurePosixPath(pair.file_b).name,
                    module=by_path[pair.file_b].source.module,
                    shared_commits=pair.shared_commits,
                    confidence=pair.confidence,
                )
            )
            cochange_map.setdefault(pair.file_b, []).append(
                CoChangePartner(
                    file_id=pair.file_a,
                    label=PurePosixPath(pair.file_a).name,
                    module=by_path[pair.file_a].source.module,
                    shared_commits=pair.shared_commits,
                    confidence=pair.confidence,
                )
            )

    # Prioritize highest-impact files for embedding & inspection
    ranked = sorted(
        parsed_files,
        key=lambda pf: (
            -(
                pf.loc
                * (1.0 + pf.lcom)
                * (1 + graph.file_fan_in.get(pf.source.rel_path, 0))
                * ((1 + git_data.file_churn.get(pf.source.rel_path, 0)) ** 0.5)
            ),
            pf.source.rel_path,
        ),
    )
    selected = ranked[:max_inspected_files]

    # Prepare doc metadata & raw text
    doc_records: list[tuple[str, str, str, str]] = []  # (rel_path, title, excerpt, raw_text)
    for rel_doc, abs_doc in doc_files:
        try:
            raw = abs_doc.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        title, excerpt = _extract_doc_title_and_excerpt(rel_doc, raw)
        doc_records.append((rel_doc, title, excerpt, raw[:2000]))

    file_texts = [_file_embedding_doc(pf) for pf in selected]
    doc_texts = [
        f"title: {title} ({rel}) | text: {raw[:1400]}"
        for rel, title, _, raw in doc_records
    ]

    batch = embed_texts_detailed(
        file_texts + doc_texts,
        model=embedding_model,
        base_url=embedding_url,
        backend=embedding_backend,
        truncate_dim=truncate_dim,
    )
    file_vecs = batch.vectors[: len(selected)]
    doc_vecs = batch.vectors[len(selected) :]

    # Store file & doc vectors into DuckDB `vectors` table
    vec_rows: list[tuple[str, str, str, list[float]]] = []
    for pf, vec in zip(selected, file_vecs):
        if any(v != 0.0 for v in vec):
            vec_rows.append((snapshot, "file", pf.source.rel_path, vec))
    for (rel_doc, _, _, _), vec in zip(doc_records, doc_vecs):
        if any(v != 0.0 for v in vec):
            vec_rows.append((snapshot, "doc", rel_doc, vec))
    db.insert_vectors(vec_rows)

    doc_meta_by_path = {rel: (title, excerpt, raw.lower()) for rel, title, excerpt, raw in doc_records}
    emb_label = f"{batch.backend}:{batch.model} ({batch.dimensions}d)"

    inspections: dict[str, FileInspection] = {}
    for pf, fvec in zip(selected, file_vecs):
        fid = pf.source.rel_path
        has_signal = any(v != 0.0 for v in fvec)

        # 1. Semantically similar files via DuckDB native SQL `list_cosine_similarity`
        similar: list[SemanticNeighbor] = []
        if has_signal:
            hits = db.query_nearest_neighbors(
                snapshot=snapshot,
                entity_type="file",
                query_embedding=fvec,
                top_k=6,
                exclude_id=fid,
            )
            for other_id, sim in hits:
                if other_id not in by_path or not math.isfinite(sim) or sim <= 0.05:
                    continue
                other_pf = by_path[other_id]
                same_mod = other_pf.source.module == pf.source.module
                reason = (
                    "Same-module semantic peer"
                    if same_mod
                    else f"Cross-module semantic twin ({other_pf.source.module})"
                )
                similar.append(
                    SemanticNeighbor(
                        file_id=other_id,
                        label=PurePosixPath(other_id).name,
                        module=other_pf.source.module,
                        layer=other_pf.source.layer,
                        similarity=round(max(0.0, min(1.0, float(sim))), 4),
                        reason=reason,
                    )
                )
                if len(similar) >= 5:
                    break

        # 2. Connected Docs (explicit filename/class/module mentions + DuckDB cosine similarity)
        stem_lower = PurePosixPath(fid).stem.lower()
        mod_short = pf.source.module.split(":", 1)[-1].lower()
        doc_hits: dict[str, tuple[str, float]] = {}
        if has_signal and doc_records:
            for dpath, sim in db.query_nearest_neighbors(
                snapshot=snapshot,
                entity_type="doc",
                query_embedding=fvec,
                top_k=4,
            ):
                if dpath in doc_meta_by_path and math.isfinite(sim) and sim > 0.05:
                    doc_hits[dpath] = ("semantic", max(0.0, min(1.0, float(sim))))

        for dpath, (_, _, raw_low) in doc_meta_by_path.items():
            if (len(stem_lower) >= 5 and stem_lower in raw_low) or fid.lower() in raw_low:
                if dpath in doc_hits:
                    doc_hits[dpath] = ("both", max(doc_hits[dpath][1], 0.85))
                else:
                    doc_hits[dpath] = ("explicit", 0.88)
            elif len(mod_short) >= 4 and mod_short in dpath.lower() and dpath in doc_hits:
                doc_hits[dpath] = ("both", min(0.99, doc_hits[dpath][1] + 0.08))

        related_docs = [
            RelatedDoc(
                path=dpath,
                title=doc_meta_by_path[dpath][0],
                match_type=mtype,  # type: ignore[arg-type]
                similarity=round(sim, 4),
                excerpt=doc_meta_by_path[dpath][1],
            )
            for dpath, (mtype, sim) in sorted(
                doc_hits.items(),
                key=lambda kv: (0 if kv[1][0] != "semantic" else 1, -kv[1][1], kv[0]),
            )[:4]
        ]

        symbols = [
            FileSymbol(
                name=c.name,
                kind="class",
                start_line=c.start_line,
                end_line=c.end_line,
                loc=c.loc,
            )
            for c in pf.classes[:6]
        ] + [
            FileSymbol(
                name=f"{m.class_name}.{m.method_name}" if m.class_name else m.method_name,
                kind="method",
                start_line=m.start_line,
                end_line=m.end_line,
                loc=m.loc,
            )
            for m in sorted(pf.methods, key=lambda x: -x.loc)[:12]
        ]

        inspections[fid] = FileInspection(
            file_id=fid,
            imports=sorted(outgoing.get(fid, []), key=lambda x: (not x.is_violation, not x.is_cycle, x.file_id))[:25],
            imported_by=sorted(incoming.get(fid, []), key=lambda x: (not x.is_violation, not x.is_cycle, x.file_id))[:25],
            co_changed_with=sorted(cochange_map.get(fid, []), key=lambda x: (-x.shared_commits, x.file_id))[:8],
            similar_files=similar,
            related_docs=related_docs,
            symbols=symbols,
            embedding_source=emb_label,
        )

    return inspections
