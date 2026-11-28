"""File and module SCC reports with concrete import evidence."""

import json

import networkx as nx

from engine.analysis.dependency_cycles import build_dependency_cycles
from engine.analysis.graph import GraphAnalysis, ResolvedEdge
from engine.run import main


def test_export_distinguishes_sccs_and_supplies_real_cycle_edges(tmp_path):
    repo = tmp_path / "sample"
    sources = {
        "a/x.ts": "import './y';\n",
        "a/y.ts": "import './x';\nimport '../b/x';\n",
        "b/x.ts": "import '../a/y';\n",
        "c/x.ts": "import './y';\n",
        "c/y.ts": "import './x';\n",
        "d/x.ts": "import './x';\nimport './missing';\n",
        "e/x.ts": "import '../d/x';\n",
    }
    for path, source in sources.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source)
    out = tmp_path / "out"
    options = ["--repo", str(repo), "--out", str(out), "--no-llm", "--no-embeddings"]
    assert main(options) == 0
    report = json.loads((out / "report.json").read_text())["dependency_cycles"]
    assert report["schema_version"] == 1
    assert [group["members"] for group in report["file_cycles"]] == [
        ["a/x.ts", "a/y.ts", "b/x.ts"], ["c/x.ts", "c/y.ts"],
    ]
    assert [group["members"] for group in report["module_cycles"]] == [["web:a", "web:b"]]
    assert report["self_imports"] == [{"file": "d/x.ts", "line": 1}]
    assert report["unresolved_imports"] == [{"file": "d/x.ts", "line": 2}]
    file_edges = {
        ("a/x.ts", "a/y.ts", 1), ("a/y.ts", "a/x.ts", 1), ("a/y.ts", "b/x.ts", 2),
        ("b/x.ts", "a/y.ts", 1), ("c/x.ts", "c/y.ts", 1), ("c/y.ts", "c/x.ts", 1),
    }
    for group in report["file_cycles"] + report["module_cycles"]:
        hops = group["example"]
        assert all(a["target"] == b["source"] for a, b in zip(hops, hops[1:] + hops[:1]))
        assert all((hop["source_file"], hop["target_file"], hop["line"]) in file_edges for hop in hops)
    for group in report["file_cycles"]:
        assert all(hop["source"] == hop["source_file"] for hop in group["example"])
    exception = report["file_cycles"][0]["id"]
    assert main([*options, "--cycle-exception", exception, "--cycle-exception", "unknown"]) == 0
    repeated = json.loads((out / "report.json").read_text())["dependency_cycles"]
    assert [group["id"] for group in repeated["file_cycles"]] == [
        group["id"] for group in report["file_cycles"]
    ]
    assert repeated["file_cycles"][0]["excepted"] is True
    assert repeated["unmatched_exceptions"] == ["unknown"]


def test_empty_and_acyclic_graphs_have_no_cycle_groups(tmp_path):
    repo = tmp_path / "sample"
    repo.mkdir()
    out = tmp_path / "out"
    options = ["--repo", str(repo), "--out", str(out), "--no-llm", "--no-embeddings"]
    for sources in ({}, {"a.ts": "import './b';", "b.ts": "export const b = 1;"}):
        for name, source in sources.items():
            (repo / name).write_text(source)
        assert main(options) == 0
        report = json.loads((out / "report.json").read_text())["dependency_cycles"]
        assert report["file_cycles"] == report["module_cycles"] == []



def test_example_and_ids_are_independent_of_graph_insertion_order():
    edges = [
        ResolvedEdge("a", "b", "m", "m", "import", 1),
        ResolvedEdge("a", "c", "m", "m", "import", 2),
        ResolvedEdge("b", "a", "m", "m", "import", 1),
        ResolvedEdge("c", "a", "m", "m", "import", 1),
    ]

    def report(ordered_edges):
        graph = GraphAnalysis(
            file_graph=nx.DiGraph((e.source_file, e.target_file) for e in ordered_edges),
            module_graph=nx.DiGraph(), edges=ordered_edges,
            file_fan_in={}, file_fan_out={}, module_fan_in={}, module_fan_out={},
            file_cycles=[["c", "b", "a"]], module_cycles=[],
            files_in_cycle={"a", "b", "c"}, modules_in_cycle=set(),
        )
        return build_dependency_cycles(graph, set())

    result = report(edges)
    assert result == report(list(reversed(edges)))
    assert [hop.target for hop in result.file_cycles[0].example] == ["b", "a"]
