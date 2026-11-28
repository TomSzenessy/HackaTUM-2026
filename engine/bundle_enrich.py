"""Enrich a shipped web bundle with zones and HTTP call edges (#41) without a native engine run.

`ui_export` derives both from the native report; the shipped bundles were exported before zones
and HTTP edges existed and carry live-LLM diagnoses that must not be regenerated. This CLI reads the
bundle's pinned source (a GitHub source archive or a checkout at `meta.current_commit_sha`) and
applies the same functions `ui_export` uses. Nothing else in `report.json` changes.

Usage:
    python -m engine.bundle_enrich --bundle web/public/data/calcom --source calcom.tar.gz
"""

from __future__ import annotations

import argparse
import json
import sys
import tarfile
import tempfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Any

from engine.filters import SourceFile, discover_source_files
from engine.http_links import HTTP_SOURCE_DIRS, detect_http_links, ui_edges
from engine.parser import _count_non_blank_loc
from engine.zones import file_zone, module_zones, ui_layer

_KEPT_SUFFIXES = (".java", ".ts", ".tsx", "package.json")


def extract_archive(archive: Path, dest: Path, commit: str) -> Path:
    """Unpack the source files of a GitHub archive (top directory `<repo>-<sha>`) into dest."""
    root: Path | None = None
    with tarfile.open(archive, "r|gz") as tar:
        for entry in tar:
            top, _, rel = entry.name.partition("/")
            if root is None:
                if commit not in top:
                    raise SystemExit(f"archive {archive} is {top!r}, not commit {commit}")
                root = dest / top
            parts = PurePosixPath(rel).parts
            if not entry.isfile() or not rel.endswith(_KEPT_SUFFIXES) or ".." in parts or "node_modules" in parts:
                continue
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(entry).read())  # type: ignore[union-attr]
    if root is None:
        raise SystemExit(f"{archive} is empty")
    return root


def enrich(report: dict[str, Any], source: Path) -> dict[str, Any]:
    """Update `report` (a UI bundle report dict) in place; returns before/after statistics."""
    graph = report["graph"]
    analysed = discover_source_files(source)
    everything = discover_source_files(source, include_dirs=HTTP_SOURCE_DIRS)
    module_ids = {m["id"] for m in graph["modules"] if not m["id"].startswith("other:")}
    found = {f.module for f in analysed}
    file_ids = {f["id"] for f in graph["files"]}
    if not module_ids <= found or not file_ids <= {f.rel_path for f in analysed}:
        raise SystemExit("source does not match the bundle: modules or files are missing")

    rows = []
    folded_votes: dict[str, tuple[Counter, Counter]] = defaultdict(lambda: (Counter(), Counter()))
    for f in analysed:
        rows.append((f.module, f.rel_path, f.layer, f.language,
                     _count_non_blank_loc(f.abs_path.read_text(encoding="utf-8", errors="replace"))))
        folded_votes[f.module][0][f.layer] += 1
        folded_votes[f.module][1][f.language] += 1
    zones = module_zones(rows)

    before = Counter(m["layer"] for m in graph["modules"])
    for m in graph["modules"]:
        if m["id"] in zones:
            m["layer"] = zones[m["id"]]
    after = Counter(m["layer"] for m in graph["modules"])

    # Modules folded into "+N smaller" keep their pre-zone layer (scoring.py: dominant layer/language).
    def pick(counter: Counter) -> str:
        return max(counter.items(), key=lambda kv: (kv[1], kv[0]))[0]

    node_ids = {m["id"] for m in graph["modules"]}
    plate = {m["id"] for m in graph["modules"] if not m["id"].startswith("other:")}

    def module_of(module: str) -> str | None:
        if module in plate:
            return module
        layers, languages = folded_votes.get(module, (Counter(), Counter()))
        if not layers:
            return None
        node = f"other:{ui_layer(pick(layers), pick(languages))}"
        return node if node in node_ids else None

    module_by_file = {f.rel_path: f.module for f in everything}
    links = detect_http_links(
        (f.rel_path, f.abs_path.read_text(encoding="utf-8", errors="replace")) for f in everything
    )
    source_by_path = {f.rel_path: f for f in everything}
    edges = ui_edges(
        links, lambda path: module_of(module_by_file[path]), file_ids, node_ids,
        lambda path: file_zone(path, source_by_path[path].layer, source_by_path[path].language),
    )
    graph["edges"] = [e for e in graph["edges"] if e["edge_type"] != "http_call"] + edges
    report["meta"]["http_links"] = links.stats()

    by_zone = Counter()
    zone_of = {m["id"] for m in graph["modules"]}
    for e in edges:
        if e["source_id"] in zone_of:  # module-level edges only
            by_zone[(e["source_zone"], e["target_zone"])] += e["weight"]
    return {
        "zones_before": dict(before), "zones_after": dict(after), "http_links": links.stats(),
        "module_http_edges": sum(1 for e in edges if e["source_id"] in zone_of),
        "http_weight_by_zone": {f"{a}->{b}": w for (a, b), w in sorted(by_zone.items())},
        "links": links,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Add zones and HTTP call edges to a shipped web bundle")
    parser.add_argument("--bundle", required=True, type=Path, help="web/public/data/<slug>")
    parser.add_argument("--source", required=True, type=Path, help="source archive (tar.gz) or checkout at the bundle commit")
    args = parser.parse_args(argv)
    path = args.bundle / "report.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    commit = report["meta"]["current_commit_sha"]
    with tempfile.TemporaryDirectory() as tmp:
        source = extract_archive(args.source, Path(tmp), commit) if args.source.is_file() else args.source
        stats = enrich(report, source)
    stats.pop("links")
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=1), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
