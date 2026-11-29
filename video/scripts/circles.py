"""Rebuild the file circles of the analysed commit with the product's own code, so the film shows a circle and cuts
that checkGPT itself reports (the report only lists the first few cuts of each circle).

    ../.venv/bin/python scripts/circles.py <clone> <out.json>
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.analysis.roles import classify_roles  # noqa: E402
from engine.evaluation.cycle_cuts import allowed  # noqa: E402
from studio import discover, engine_bridge, pipeline, resolve  # noqa: E402

import networkx as nx  # noqa: E402


def cut_all(edges):
    """`engine.evaluation.cycle_cuts.file_cycle_cuts`, keeping every cut instead of the first five."""
    from engine.evaluation import cycle_cuts
    cycle_cuts.MAX_CYCLE_CUTS = 10**6
    return cycle_cuts.file_cycle_cuts(*edges)


def main(clone, out):
    root = Path(clone)
    cfg = pipeline.config()
    found = discover.discover(root, cfg["run"]["exclude"], cfg["embedding"]["maxDocs"])
    parsed = pipeline.parse_units(found["sources"], lambda *a, **k: None)
    units = {u.path: u for u in sorted((u for u in parsed if u is not None), key=lambda u: u.path)}
    engine_bridge.link_parsed(units)
    resolved = resolve.resolve(list(units.values()), list(units.values()), root)
    graph = resolve.analysis(list(units.values()), resolved.stated())
    roles = classify_roles([u.parsed for u in units.values()])
    circles = []
    for module, scc, cuts, total, count in cut_all((graph, roles)):
        inside = set(scc)
        inner = sorted({(e.source_file, e.target_file) for e in graph.edges
                        if e.source_file in inside and e.target_file in inside and e.source_file != e.target_file
                        and e.source_module == e.target_module == module and allowed("cycle", roles.get(e.source_file, "logic"))})
        circles.append({"module": module, "files": scc, "edges": inner, "total": total, "count": count,
                        "cuts": [[c.source_file, c.target_file, c.import_line] for c in cuts]})
    Path(out).write_text(json.dumps(circles))
    for c in circles[:14]:
        print(len(c["files"]), "files", c["total"], "cuts of", c["count"], c["files"][0].rsplit("/", 1)[-1])


if __name__ == "__main__":
    main(*sys.argv[1:3])
