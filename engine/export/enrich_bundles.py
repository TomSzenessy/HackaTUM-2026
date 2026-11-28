"""Upgrade shipped web bundles (web/public/data/<slug>/) with real neural embeddings & Semantic Radar insights.

Replaces local-tfidf fallback neighbors in `file_inspections` with real neural 256d embeddings
(`text-embedding-3-small` via `.env`, or `local-st` `google/embeddinggemma-2`) and computes
`semantic_insights` (Cross-Module Semantic Twins, Undocumented Bottlenecks, and pre-scored
neural concept queries) directly inside each bundle's `report.json`.

Usage:
    .venv/bin/python -m engine.export.enrich_bundles --data-root web/public/data
"""

from __future__ import annotations

import argparse
import json
import math
import time
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from engine.evaluation.embedding_backends import DEFAULT_HF_EMBEDDING_MODEL, DEFAULT_TRUNCATE_DIM, embed_texts_detailed
from engine.core.envfile import get_setting

CONCEPT_QUERIES: dict[str, list[tuple[str, str]]] = {
    "artemis": [
        ("Grading & Assessments", "automatic grading, assessment results, exam evaluation, feedback scores"),
        ("Programming Exercises & Git", "programming exercise repository git build plan template submission"),
        ("User & Course Access Control", "authentication authorization user roles course permissions security"),
        ("Frontend Angular Services", "angular frontend service alert translate directive websocket ui state"),
    ],
    "calcom": [
        ("Booking & Slot Scheduling", "booking creation availability slots calendar schedule timezones"),
        ("App Store & Calendar Sync", "google calendar office365 app store integration oauth credentials"),
        ("Team & Org Permissions", "organization team membership roles authentication session permissions"),
        ("Database & Validation", "prisma repository user booking database query zod schema validation"),
    ],
    "keycloak": [
        ("OAuth2, OIDC & Tokens", "openid connect oauth2 jwt token issuer authorization flow session"),
        ("User Storage & Federation", "user profile storage federation ldap provider persistence model"),
        ("Realm & Admin Configuration", "realm configuration admin rest api client policy management"),
        ("Crypto, Keys & Hostname", "cryptography keys certificates signature hostname uri provider"),
    ],
}

DEFAULT_CONCEPTS: list[tuple[str, str]] = [
    ("Auth & Security", "authentication authorization security tokens permissions roles"),
    ("Data & Persistence", "database repository query persistence schema model entity"),
    ("API & Routing", "controller rest endpoint api router request response handler"),
    ("Core Business Logic", "service workflow orchestration domain logic calculation"),
]


def _file_text(f: dict[str, Any], insp: dict[str, Any] | None, snippet: str | None) -> str:
    path = f["path"]
    name = PurePosixPath(path).name
    syms = ""
    deps = ""
    if insp:
        s_list = [s["name"] for s in (insp.get("symbols") or [])[:16]]
        if s_list:
            syms = f" Symbols: {', '.join(s_list)}."
        imp_list = [d["label"] for d in (insp.get("imports") or [])[:8]]
        if imp_list:
            deps = f" Imports: {', '.join(imp_list)}."
    body = ""
    if snippet:
        body = "\n" + "\n".join(ln for ln in snippet.splitlines() if ln.strip())[:700]
    return f"title: {name} ({f['module_id']}) | text: Path {path}. Language {f['language']}.{syms}{deps}{body}"


def _sim_matrix(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    try:
        import torch

        ta = torch.tensor(a, dtype=torch.float32)
        tb = torch.tensor(b, dtype=torch.float32)
        return (ta @ tb.T).clamp(-1.0, 1.0).tolist()
    except Exception:
        return [[sum(x * y for x, y in zip(va, vb)) for vb in b] for va in a]


def enrich_bundle(
    slug: str,
    bundle_dir: Path,
    *,
    backend: str,
    model: str,
    truncate_dim: int,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    report_path = bundle_dir / "report.json"
    snippets_path = bundle_dir / "code_snippets.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    snippets = json.loads(snippets_path.read_text(encoding="utf-8")) if snippets_path.is_file() else {}

    files: list[dict[str, Any]] = report["graph"]["files"]
    modules_by_id = {m["id"]: m for m in report["graph"]["modules"]}
    inspections: dict[str, dict[str, Any]] = report.get("file_inspections") or {}

    # Build direct file-level import set so we can identify zero-import cross-module twins
    direct_pairs: set[tuple[str, str]] = set()
    for e in report["graph"]["edges"]:
        if e.get("edge_type") == "import":
            direct_pairs.add((e["source_id"], e["target_id"]))
            direct_pairs.add((e["target_id"], e["source_id"]))

    # Collect unique docs referenced across existing file_inspections
    docs_map: dict[str, dict[str, str]] = {}
    for insp in inspections.values():
        for d in insp.get("related_docs") or []:
            if d["path"] not in docs_map:
                docs_map[d["path"]] = {
                    "path": d["path"],
                    "title": d.get("title") or PurePosixPath(d["path"]).stem,
                    "excerpt": d.get("excerpt") or "",
                }
    doc_list = [docs_map[p] for p in sorted(docs_map.keys())]

    concepts = CONCEPT_QUERIES.get(slug, DEFAULT_CONCEPTS)

    file_texts = [_file_text(f, inspections.get(f["id"]), snippets.get(f["id"])) for f in files]
    doc_texts = [f"title: {d['title']} ({d['path']}) | text: {d['excerpt']}" for d in doc_list]
    concept_texts = [f"task: code retrieval | query: {q}" for _, q in concepts]

    all_texts = file_texts + doc_texts + concept_texts
    batch = embed_texts_detailed(
        all_texts,
        model=model,
        backend=backend,
        truncate_dim=truncate_dim,
        strict=False,
    )

    n_files = len(files)
    n_docs = len(doc_list)
    file_vecs = batch.vectors[:n_files]
    doc_vecs = batch.vectors[n_files : n_files + n_docs]
    concept_vecs = batch.vectors[n_files + n_docs :]

    ff_sim = _sim_matrix(file_vecs, file_vecs)
    fd_sim = _sim_matrix(file_vecs, doc_vecs) if n_docs else []
    cf_sim = _sim_matrix(concept_vecs, file_vecs) if concept_vecs else []

    emb_label = f"{batch.backend}:{batch.model} ({batch.dimensions}d)"
    file_idx_by_id = {f["id"]: i for i, f in enumerate(files)}

    # 1. Upgrade/create file_inspections for ALL shipped files so clicking any file shows neural peers & docs
    for i, f in enumerate(files):
        fid = f["id"]
        insp = inspections.setdefault(
            fid,
            {
                "file_id": fid,
                "imports": [],
                "imported_by": [],
                "co_changed_with": [],
                "similar_files": [],
                "related_docs": [],
                "symbols": [],
                "embedding_source": emb_label,
            },
        )
        row = ff_sim[i]
        ranked = sorted(((j, row[j]) for j in range(n_files) if j != i), key=lambda kv: (-kv[1], files[kv[0]]["id"]))
        sim_neighbors = []
        for j, s in ranked[:5]:
            if s <= 0.2:
                continue
            other = files[j]
            same_mod = other["module_id"] == f["module_id"]
            other_mod_name = modules_by_id.get(other["module_id"], {}).get("name") or other["module_id"]
            sim_neighbors.append({
                "file_id": other["id"],
                "label": PurePosixPath(other["path"]).name,
                "module": other["module_id"],
                "layer": modules_by_id.get(other["module_id"], {}).get("layer", "service"),
                "similarity": round(float(s), 4),
                "reason": "Same-module semantic peer" if same_mod else f"Cross-module semantic twin ({other_mod_name})",
            })
        insp["similar_files"] = sim_neighbors
        insp["embedding_source"] = emb_label

        if n_docs:
            existing_explicit = {
                d["path"] for d in (insp.get("related_docs") or [])
                if d.get("match_type") in ("explicit", "both")
            }
            drow = fd_sim[i]
            dranked = sorted(((dj, drow[dj]) for dj in range(n_docs)), key=lambda kv: (-kv[1], doc_list[kv[0]]["path"]))
            new_docs = []
            for dj, ds in dranked:
                d = doc_list[dj]
                if d["path"] in existing_explicit or ds >= 0.35:
                    mtype = "both" if (d["path"] in existing_explicit and ds >= 0.35) else ("explicit" if d["path"] in existing_explicit else "semantic")
                    new_docs.append({
                        "path": d["path"],
                        "title": d["title"],
                        "match_type": mtype,
                        "similarity": round(max(float(ds), 0.85 if mtype == "explicit" else float(ds)), 4),
                        "excerpt": d["excerpt"],
                    })
                    if len(new_docs) >= 4:
                        break
            if new_docs:
                insp["related_docs"] = new_docs
    report["file_inspections"] = inspections

    # 2. Cross-Module Semantic Twins (top 8 pairs across DIFFERENT non-other modules)
    twins: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for i in range(n_files):
        fa = files[i]
        ma = fa["module_id"]
        if ma.startswith("other:"):
            continue
        for j in range(i + 1, n_files):
            fb = files[j]
            mb = fb["module_id"]
            if mb == ma or mb.startswith("other:"):
                continue
            s = ff_sim[i][j]
            if s < 0.62:
                continue
            pair = (fa["id"], fb["id"])
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            has_imp = pair in direct_pairs
            blast_comb = (fa.get("blast_radius", {}).get("files", 0) or 0) + (fb.get("blast_radius", {}).get("files", 0) or 0)
            score = s * (1.15 if not has_imp else 0.92) * (1.0 + math.log1p(blast_comb) * 0.12)
            mod_a_name = modules_by_id.get(ma, {}).get("name", ma)
            mod_b_name = modules_by_id.get(mb, {}).get("name", mb)
            twins.append({
                "file_a": fa["id"],
                "module_a": ma,
                "module_a_name": mod_a_name,
                "file_b": fb["id"],
                "module_b": mb,
                "module_b_name": mod_b_name,
                "similarity": round(float(s), 4),
                "has_direct_import": has_imp,
                "blast_files_combined": blast_comb,
                "why": (
                    f"{'No direct import' if not has_imp else 'Imported'} — closely overlapping responsibilities across {mod_a_name} and {mod_b_name}."
                ),
                "_rank": score,
            })
    twins.sort(key=lambda t: (-t["_rank"], -t["similarity"], t["file_a"]))
    # Ensure diverse files (each file appears at most twice)
    picked_twins: list[dict[str, Any]] = []
    used_counts: dict[str, int] = defaultdict(int)
    for t in twins:
        if used_counts[t["file_a"]] >= 2 or used_counts[t["file_b"]] >= 2:
            continue
        used_counts[t["file_a"]] += 1
        used_counts[t["file_b"]] += 1
        t.pop("_rank", None)
        picked_twins.append(t)
        if len(picked_twins) >= 6:
            break

    # 3. Undocumented High-Impact Bottlenecks
    undoc: list[dict[str, Any]] = []
    for i, f in enumerate(files):
        blast_f = f.get("blast_radius", {}).get("files", 0) or 0
        blast_m = len(f.get("blast_radius", {}).get("modules", []) or [])
        if blast_f < 3 and f["hotspot_score"] < 65:
            continue
        best_sim = 0.0
        best_doc = None
        if n_docs:
            best_j = max(range(n_docs), key=lambda dj: fd_sim[i][dj])
            best_sim = round(float(fd_sim[i][best_j]), 4)
            best_doc = doc_list[best_j]
        insp = inspections.get(f["id"])
        has_explicit = bool(
            insp and any(d.get("match_type") in ("explicit", "both") for d in (insp.get("related_docs") or []))
        )
        risk = (1.0 + math.log1p(blast_f) * 2.0 + f["hotspot_score"] / 40.0) * (1.0 - best_sim) * (1.0 if not has_explicit else 0.45)
        mod_name = modules_by_id.get(f["module_id"], {}).get("name", f["module_id"])
        undoc.append({
            "file_id": f["id"],
            "module_id": f["module_id"],
            "module_name": mod_name,
            "hotspot_score": f["hotspot_score"],
            "churn": f["churn"],
            "loc": f["loc"],
            "blast_files": blast_f,
            "blast_modules": blast_m,
            "has_test_file": f["has_test_file"],
            "has_explicit_doc": has_explicit,
            "best_doc_sim": best_sim,
            "best_doc_path": best_doc["path"] if best_doc else None,
            "best_doc_title": best_doc["title"] if best_doc else None,
            "_risk": risk,
        })
    undoc.sort(key=lambda u: (-u["_risk"], -u["blast_files"], u["file_id"]))
    picked_undoc = [{k: v for k, v in u.items() if k != "_risk"} for u in undoc[:6]]

    # 4. Pre-scored Neural Concept Queries
    concept_results = []
    for ci, (label, query_text) in enumerate(concepts):
        row = cf_sim[ci]
        top_hits = sorted(range(n_files), key=lambda j: (-row[j], files[j]["id"]))[:6]
        concept_results.append({
            "label": label,
            "query": query_text,
            "hits": [
                {
                    "file_id": files[j]["id"],
                    "module_id": files[j]["module_id"],
                    "module_name": modules_by_id.get(files[j]["module_id"], {}).get("name", files[j]["module_id"]),
                    "similarity": round(float(row[j]), 4),
                    "blast_files": files[j].get("blast_radius", {}).get("files", 0) or 0,
                    "hotspot_score": files[j]["hotspot_score"],
                }
                for j in top_hits
            ],
        })

    report["semantic_insights"] = {
        "backend": batch.backend,
        "model": batch.model,
        "dimensions": batch.dimensions,
        "embedded_files": n_files,
        "embedded_docs": n_docs,
        "cross_module_twins": picked_twins,
        "undocumented_hotspots": picked_undoc,
        "concept_queries": concept_results,
    }

    report_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "slug": slug,
        "backend": batch.backend,
        "model": batch.model,
        "files": n_files,
        "docs": n_docs,
        "twins": len(picked_twins),
        "undoc": len(picked_undoc),
        "sec": round(time.perf_counter() - t0, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enrich shipped web bundles with real neural embeddings")
    parser.add_argument("--data-root", type=Path, default=Path("web/public/data"))
    parser.add_argument("--backend", default="auto", choices=["auto", "openai", "local-st", "ollama", "local-tfidf"])
    parser.add_argument("--model", default=None)
    parser.add_argument("--truncate-dim", type=int, default=DEFAULT_TRUNCATE_DIM)
    args = parser.parse_args(argv)

    backend = args.backend
    if backend == "auto":
        backend = "openai" if get_setting("OPENAI_API_KEY") else "local-st"
    model = args.model or ("text-embedding-3-small" if backend == "openai" else DEFAULT_HF_EMBEDDING_MODEL)

    for entry in sorted(args.data_root.iterdir()):
        if entry.is_dir() and (entry / "report.json").is_file():
            res = enrich_bundle(entry.name, entry, backend=backend, model=model, truncate_dim=args.truncate_dim)
            print(f"[enrich] {res['slug']}: {res['files']} files, {res['docs']} docs -> "
                  f"{res['backend']}:{res['model']} ({res['twins']} twins, {res['undoc']} undoc) in {res['sec']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
