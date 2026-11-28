"""CLI entry point for the deterministic codebase architecture analyzer & LLM judge.

Usage:
    python -m engine.run --repo <path> --out web/public/data/<name>
    python -m engine.run --repo <path> --out web/public/data/<name> --baseline-date 2025-02-28
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timezone
from pathlib import Path

from engine.core.config import DEFAULT_LLM_MODEL
from engine.history.ai_evidence import analyze_ai_assistance
from engine.history.commit_topics import build_commit_topics
from engine.evaluation.cost import estimate_tokens
from engine.core.db import AnalysisDB
from engine.core.envfile import get_setting
from engine.history.diff import compute_snapshot_diff, resolve_commit_before_date
from engine.evaluation.embedding_backends import DEFAULT_TRUNCATE_DIM
from engine.evaluation.embeddings import detect_divergent_change_clusters, detect_misplaced_methods
from engine.evaluation.file_inspections import build_file_inspections
from engine.export.exporter import collect_code_snippets, export_static_artifacts
from engine.analysis.git_forensics import analyze_git_history
from engine.evaluation.judge import run_llm_judge
from engine.analysis.roles import classify_roles
from engine.core.models import ArchitectureReport, ReportMeta
from engine.analysis.graph import build_dependency_graph
from engine.analysis.dependency_cycles import build_dependency_cycles
from engine.analysis.change_reach import build_change_reach
from engine.intended import build_intended_graph, compare_architectures, discover_with_context
from engine.intended.storage import (
    edge_rule_names,
    intended_module_edge_rows,
    intended_rule_rows,
)
from engine.analysis.parser import parse_source_files
from engine.evaluation.ranking import apply_precision_gate, rank_top_findings, select_top_findings
from engine.evaluation.scoring import build_architecture_graph, compute_determinism_hash, compute_health_scores


def run_pipeline(
    repo_root: Path,
    out_dir: Path,
    db_path: Path | None = None,
    snapshot: str = "HEAD",
    max_commits: int = 2000,
    top_k: int = 10,
    use_llm: bool = True,
    llm_model: str = DEFAULT_LLM_MODEL,
    enable_embeddings: bool = True,
    gatekeeper_min_loc: int = 300,
    gatekeeper_min_fan_in: int = 5,
    gatekeeper_min_lcom: float = 0.7,
    embedding_model: str | None = None,
    embedding_url: str | None = None,
    embedding_backend: str | None = None,
    embedding_truncate_dim: int | None = None,
    baseline_ref: str | None = None,
    baseline_date: str | None = None,
    ai_since: str | None = "2025-03-01",
    cycle_exceptions: tuple[str, ...] = (),
    blast_path_limit: int = 20,
) -> ArchitectureReport:
    """Execute Stages 1-5 deterministically + Phase 3 embeddings/diff + LLM Judge + static export."""
    started = time.perf_counter()
    repo_root = repo_root.resolve()
    out_dir = out_dir.resolve()
    db_file = db_path.resolve() if db_path else (out_dir / "analysis.duckdb")

    # Stage 1: Aggressive file filtering + the files declaring or documenting the intended architecture
    source_files, context = discover_with_context(repo_root)
    doc_files = [(path.relative_to(repo_root).as_posix(), path) for path in context.doc_files]

    # Stage 2: Deterministic AST parsing (tree-sitter-language-pack)
    parsed_files = parse_source_files(source_files)

    # Stage 3: actual dependency graph (Fan-In/Out, Tarjan SCC cycles), intended architecture
    # (ArchUnit, layering, Biome/ESLint/dependency-cruiser/Nx, workspace deps, docs) mapped onto the actual
    # modules, and the per-edge rule check (#39)
    graph = build_dependency_graph(parsed_files)  # actual: imports only
    intended = build_intended_graph(  # intended: rules from providers, mapped onto the actual modules
        repo_root,
        parsed_files,
        context,
        actual=graph,
    )
    comparison = compare_architectures(intended, graph)  # also flags the violating edges on `graph`
    declared_rules = intended.declared_origins()
    roles = classify_roles(parsed_files)

    # Stage 4: Git forensics (churn + hidden co-change coupling)
    tracked_set = {pf.source.rel_path for pf in parsed_files}
    direct_pairs = {(e.source_file, e.target_file) for e in graph.edges}
    git_data = analyze_git_history(
        repo_root=repo_root,
        tracked_files=tracked_set,
        direct_import_pairs=direct_pairs,
        snapshot=snapshot,
        max_commits=max_commits,
        revision="HEAD",
    )

    # Persist into single embedded DuckDB (core + intended-architecture tables) + run Phase 3 Gatekeeper, Commit Clustering & File Inspector
    extra_findings = []
    file_inspections = {}
    commit_topics = None
    db = AnalysisDB(db_file)
    try:
        db.clear_snapshot(snapshot)
        fm_rows = []
        for pf in parsed_files:
            rel = pf.source.rel_path
            fan_in = graph.file_fan_in.get(rel, 0)
            fan_out = graph.file_fan_out.get(rel, 0)
            churn = git_data.file_churn.get(rel, 0)
            layer = pf.source.layer
            file_complexity = sum(m.complexity for m in pf.methods) or 1
            highest_lcom = max(pf.classes, key=lambda cls: cls.lcom, default=None)
            fm_rows.append(
                (
                    f"{snapshot}:file:{rel}",
                    snapshot,
                    rel,
                    pf.source.module,
                    pf.source.language,
                    highest_lcom.name if highest_lcom is not None else None,
                    None,
                    1,
                    pf.total_lines,
                    pf.loc,
                    pf.lcom,
                    fan_in,
                    fan_out,
                    churn,
                    layer,
                    file_complexity,
                )
            )
            for idx, m in enumerate(pf.methods):
                fm_rows.append(
                    (
                        f"{snapshot}:method:{rel}:{m.class_name or ''}:{m.method_name}:{m.start_line}:{idx}",
                        snapshot,
                        rel,
                        pf.source.module,
                        pf.source.language,
                        m.class_name,
                        m.method_name,
                        m.start_line,
                        m.end_line,
                        m.loc,
                        pf.lcom,
                        fan_in,
                        fan_out,
                        churn,
                        layer,
                        m.complexity,
                    )
                )
        db.insert_files_and_methods(fm_rows)

        broken = edge_rule_names(comparison)
        edge_rows = [
            (
                snapshot,
                e.source_file,
                e.target_file,
                e.source_module,
                e.target_module,
                e.edge_type,
                e.is_cycle,
                e.is_layer_violation,
                e.is_archunit_violation,
                e.rule_violated,
                *broken.get((e.source_file, e.target_file), (None, None)),
            )
            for e in graph.edges
        ]
        db.insert_dependency_edges(edge_rows)
        # Intended architecture: its rules and its graph mapped onto the actual modules (#39)
        db.insert_intended_rules(intended_rule_rows(snapshot, intended))
        db.insert_intended_module_edges(intended_module_edge_rows(snapshot, intended))
        db.insert_commit_history(git_data.commit_rows)

        if enable_embeddings:
            commit_topics = build_commit_topics(
                repo_root, "HEAD", git_data, roles, graph.file_fan_in,
                backend=embedding_backend, model=embedding_model,
                base_url=embedding_url, truncate_dim=embedding_truncate_dim,
            )
            extra_findings.extend(
                detect_misplaced_methods(
                    db=db,
                    parsed_files=parsed_files,
                    graph=graph,
                    git_data=git_data,
                    snapshot=snapshot,
                    min_loc=gatekeeper_min_loc,
                    min_fan_in=gatekeeper_min_fan_in,
                    min_lcom=gatekeeper_min_lcom,
                    embedding_model=embedding_model,
                    embedding_url=embedding_url,
                    embedding_backend=embedding_backend,
                    truncate_dim=embedding_truncate_dim,
                )
            )
            extra_findings.extend(
                detect_divergent_change_clusters(
                    db=db,
                    parsed_files=parsed_files,
                    graph=graph,
                    snapshot=snapshot,
                    embedding_model=embedding_model,
                    embedding_url=embedding_url,
                    embedding_backend=embedding_backend,
                    truncate_dim=embedding_truncate_dim,
                )
            )
            file_inspections = build_file_inspections(
                db=db,
                parsed_files=parsed_files,
                doc_files=doc_files,
                graph=graph,
                git_data=git_data,
                snapshot=snapshot,
                embedding_model=embedding_model,
                embedding_url=embedding_url,
                embedding_backend=embedding_backend,
                truncate_dim=embedding_truncate_dim,
            )
    finally:
        db.close()

    # Stage 5: Deterministic scoring, ruthless Top K selection, health scores, determinism hash
    base_findings = rank_top_findings(parsed_files, graph, git_data, top_k=top_k * 2)
    merged = apply_precision_gate(base_findings + extra_findings, roles)
    det_findings = select_top_findings(merged, top_k)

    health_scores = compute_health_scores(parsed_files, graph, git_data)
    arch_graph = build_architecture_graph(parsed_files, graph, git_data)
    det_hash = compute_determinism_hash(
        parsed_files, graph, det_findings, git_data, health_scores, declared_rules
    )

    # Stage 6: LLM Judge (ONLY Top K findings + exact code slices)
    judge_result = run_llm_judge(
        repo_root=repo_root,
        det_findings=det_findings,
        use_llm=use_llm,
        model=llm_model,
        determinism_hash=det_hash,
    )

    languages = sorted({pf.source.language for pf in parsed_files})
    report = ArchitectureReport(
        meta=ReportMeta(
            repo_name=repo_root.name,
            commit_sha=git_data.commit_sha,
            snapshot=snapshot,
            analyzed_loc=sum(pf.loc for pf in parsed_files),
            source_tokens_estimate=estimate_tokens(source_files),
            analyzed_files=len(parsed_files),
            analyzed_modules=len(arch_graph.modules),
            languages=languages,
            determinism_hash=det_hash,
            llm_model=judge_result.llm_model,
            llm_input_tokens=judge_result.input_tokens,
            llm_output_tokens=judge_result.output_tokens,
            llm_cost_eur=judge_result.cost_eur,
            archunit_rules_detected=len(declared_rules),
            import_resolution=graph.import_resolution,
            generated_at=datetime.now(timezone.utc).isoformat(),
        ),
        health_scores=health_scores,
        graph=arch_graph,
        findings=judge_result.findings,
        snapshot_diff=None,
        ai_assistance=(
            analyze_ai_assistance(repo_root, ai_since, {pf.source.rel_path for pf in parsed_files})
            if ai_since
            else None
        ),
        file_inspections=file_inspections,
        commit_topics=commit_topics,
        dependency_cycles=build_dependency_cycles(graph, set(cycle_exceptions)),
        change_reach=build_change_reach(
            graph.file_graph, snapshot, git_data.commit_sha, blast_path_limit,
            import_resolution=graph.import_resolution,
            external_import_count=graph.external_import_count,
        ),
    )

    # Phase 3 Bonus: Pre- vs. Post-March 2025 Snapshot Diff
    resolved_baseline = baseline_ref
    resolved_label = baseline_ref
    if not resolved_baseline and baseline_date:
        resolved_baseline = resolve_commit_before_date(repo_root, baseline_date)
        resolved_label = f"Baseline ({baseline_date})"

    if resolved_baseline:
        report.snapshot_diff = compute_snapshot_diff(
            repo_root=repo_root,
            current_report=report,
            baseline_ref=resolved_baseline,
            baseline_label=resolved_label,
            max_commits=max_commits,
        )

    report.meta.pipeline_runtime_sec = round(time.perf_counter() - started, 1)
    snippets = collect_code_snippets(repo_root, report)
    export_static_artifacts(out_dir, report, snippets)
    return report


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze a codebase deterministically and export static report.json + code_snippets.json"
    )
    parser.add_argument("--repo", required=True, type=Path, help="Path to target git repository")
    parser.add_argument("--out", required=True, type=Path, help="Output directory (e.g. web/public/data/artemis)")
    parser.add_argument("--db", type=Path, default=None, help="Optional path to analysis.duckdb")
    parser.add_argument("--snapshot", default="HEAD", help="Report and database snapshot label (default: HEAD)")
    parser.add_argument("--max-commits", type=_positive_int, default=2000, help="Max git commits to scan")
    parser.add_argument("--top-k", type=_positive_int, default=10, help="Number of top findings to keep (>= 1)")
    parser.add_argument("--no-llm", action="store_true", help="Skip LLM Judge call (deterministic fallback)")
    parser.add_argument("--no-embeddings", action="store_true", help="Disable Phase 3 selective embeddings & commit clustering")
    parser.add_argument("--embedding-model", default=None, help="Embedding model name (e.g. google/embeddinggemma-2)")
    parser.add_argument("--embedding-url", default=None, help="Embedding server URL (e.g. http://localhost:11434)")
    parser.add_argument("--embedding-backend", default=None, choices=["local-st", "ollama", "openai", "local-tfidf"], help="Embedding backend")
    parser.add_argument("--embedding-dim", type=int, default=DEFAULT_TRUNCATE_DIM, help="Matryoshka truncation dimension (128, 256, 512, 768); default matches embeddings_cli")
    parser.add_argument("--cycle-exception", action="append", default=[], help="Flag a cycle ID as an accepted exception")
    parser.add_argument("--blast-path-limit", type=int, default=20, help="Maximum example paths per file (default: 20)")
    parser.add_argument("--baseline", default=None, help="Historical git SHA/tag for snapshot diff")
    parser.add_argument("--baseline-date", default=None, help="Historical ISO date (e.g. 2025-02-28) for snapshot diff")
    parser.add_argument("--ai-since", default="2025-03-01", help="Count git-declared AI-assisted commits since this date ('' to skip)")
    parser.add_argument(
        "--model",
        default=None,
        help=f"OpenAI-compatible model name (default: OPENAI_MODEL from env/.env, else {DEFAULT_LLM_MODEL})",
    )
    args = parser.parse_args(argv)
    if args.blast_path_limit < 0:
        parser.error("--blast-path-limit must be >= 0")

    report = run_pipeline(
        repo_root=args.repo,
        out_dir=args.out,
        db_path=args.db,
        snapshot=args.snapshot,
        max_commits=args.max_commits,
        top_k=args.top_k,
        use_llm=not args.no_llm,
        llm_model=args.model or get_setting("OPENAI_MODEL") or DEFAULT_LLM_MODEL,
        enable_embeddings=not args.no_embeddings,
        embedding_model=args.embedding_model,
        embedding_url=args.embedding_url,
        embedding_backend=args.embedding_backend,
        embedding_truncate_dim=args.embedding_dim,
        baseline_ref=args.baseline,
        baseline_date=args.baseline_date,
        ai_since=args.ai_since or None,
        cycle_exceptions=tuple(args.cycle_exception),
        blast_path_limit=args.blast_path_limit,
    )
    diff_msg = (
        f" | Diff={report.snapshot_diff.classification} (health {report.snapshot_diff.health_delta:+.1f})"
        if report.snapshot_diff
        else ""
    )
    print(
        f"[checkgpt] Analyzed {report.meta.repo_name} ({report.meta.commit_sha}): "
        f"{report.meta.analyzed_files} files, {report.meta.analyzed_loc:,} LOC, "
        f"{report.meta.analyzed_modules} modules, {len(report.findings)} top findings | "
        f"Health={report.health_scores.overall}/100 | Hash={report.meta.determinism_hash} | "
        f"LLM cost=€{report.meta.llm_cost_eur:.4f}{diff_msg}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
