"""Phase 3 Selective Embeddings (Gatekeeper), DuckDB Vector Search & Commit Clustering.

Misplaced methods (classes that pass the gatekeeper, their methods compared with their own and other classes) and
divergent change (commit messages clustered by meaning). Vectors come from `embedding_backends.py`;
per-file inspection records from `file_inspections.py`.
"""

from __future__ import annotations

import hashlib
import math
from functools import lru_cache
from pathlib import PurePosixPath

from engine.core.config import SEVERITY_WEIGHTS
from engine.core.db import AnalysisDB
from engine.analysis.git_forensics import GitForensics
from engine.analysis.graph import GraphAnalysis
from engine.core.models import EvidenceRef, ScoreBreakdown
from engine.core.code import ClassInfo, MethodInfo, ParsedFile
from engine.evaluation.embedding_backends import mean_vector, cosine_distance, cosine_similarity, embed_texts_detailed
from engine.evaluation.ranking import DeterministicFinding

# DEPRECATED(remove-by=2026-12-31, use=engine.evaluation.embedding_backends / engine.evaluation.file_inspections): the
# names below moved out of this module; they stay importable here (and through the old `engine.embeddings` name) until then.
from engine.evaluation.embedding_backends import (  # noqa: E402,F401
    DEFAULT_HF_EMBEDDING_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    DEFAULT_TRUNCATE_DIM,
    EmbeddingBatchResult,
)
from engine.evaluation.file_inspections import build_file_inspections  # noqa: E402,F401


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
            loo_centroid = mean_vector(peer_vecs)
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

        vector_rows.append((snapshot, "commit_cluster", rel_path, mean_vector(batch.vectors)))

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
