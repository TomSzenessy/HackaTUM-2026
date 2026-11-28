"""Static artifact exporter: writes report.json and code_snippets.json."""

from __future__ import annotations

import json
from pathlib import Path

from engine.core.models import ArchitectureReport, CodeSnippets


def collect_code_snippets(repo_root: Path, report: ArchitectureReport) -> CodeSnippets:
    """Read full source contents ONLY for files referenced in report.findings[].evidence_refs."""
    referenced: set[str] = set()
    for finding in report.findings:
        for ref in finding.evidence_refs:
            referenced.add(ref.file)

    snippets: CodeSnippets = {}
    for rel_path in sorted(referenced):
        abs_path = repo_root / rel_path
        if abs_path.is_file():
            snippets[rel_path] = abs_path.read_text(encoding="utf-8", errors="replace")
    return snippets


def export_static_artifacts(
    out_dir: Path,
    report: ArchitectureReport,
    snippets: CodeSnippets,
) -> tuple[Path, Path]:
    """Write report.json and code_snippets.json to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "report.json"
    snippets_path = out_dir / "code_snippets.json"

    report_path.write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    snippets_path.write_text(
        json.dumps(snippets, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report_path, snippets_path
