"""Per-file inspection records for the report: symbols, dependencies, co-change partners, semantic neighbours and related docs."""

from __future__ import annotations

import math
from pathlib import PurePosixPath
from typing import Any

from engine.core.db import AnalysisDB
from engine.analysis.git_forensics import GitForensics
from engine.analysis.graph import GraphAnalysis
from engine.core.models import CoChangePartner, FileDependencyRef, FileInspection, FileSymbol, RelatedDoc, SemanticNeighbor
from engine.core.code import ParsedFile
from engine.evaluation.embedding_backends import embed_texts_detailed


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
