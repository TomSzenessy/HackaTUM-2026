"""Full-graph blast ratio, independent of the UI bundle's sample."""

import json

from engine.run import main


def test_blast_ratio_uses_reverse_edges_and_full_denominator(tmp_path):
    repo = tmp_path / "fixture"
    repo.mkdir()
    for name, content in {
        "a.ts": "import './b';",
        "b.ts": "import './c';",
        "c.ts": "export const c = 1;",
    }.items():
        (repo / name).write_text(content)
    out = tmp_path / "out"
    assert main([
        "--repo", str(repo), "--out", str(out), "--snapshot", "fixture",
        "--no-llm", "--no-embeddings", "--blast-path-limit", "1",
    ]) == 0
    change_reach = json.loads((out / "report.json").read_text())["change_reach"]
    assert change_reach["snapshot"] == "fixture"
    assert change_reach["denominator"] == 2
    files = change_reach["files"]
    assert files["c.ts"]["dependent_count"] == 2
    assert files["c.ts"]["blast_ratio"] == 1
    assert files["c.ts"]["direct_dependents"] == ["b.ts"]
    assert files["c.ts"]["paths"] == [{"file": "b.ts", "distance": 1, "path": ["c.ts", "b.ts"]}]
    assert files["c.ts"]["paths_truncated"] is True
    assert files["a.ts"]["dependent_count"] == 0


def test_change_reach_deduplicates_diamonds_and_cycles():
    import networkx as nx

    from engine.analysis.change_reach import build_change_reach

    edges = [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d"), ("d", "a")]
    graph = nx.DiGraph(edges)
    graph.add_node("isolated", module="x")
    graph.nodes["a"]["module"] = "a"
    graph.nodes["b"]["module"] = "b"
    graph.nodes["c"]["module"] = "b"
    graph.nodes["d"]["module"] = "d"
    other = nx.DiGraph()
    other.add_nodes_from(graph.nodes(data=True))
    other.add_edges_from(reversed(edges))
    result = build_change_reach(graph, "head", "abc", 20)
    assert result == build_change_reach(other, "head", "abc", 20)
    d = result.files["d"]
    assert d.dependent_count == 3
    assert d.blast_ratio == 0.75
    assert d.affected_components == ["a", "b"]
    assert d.direct_dependents == ["b", "c"]
    assert [p.path for p in d.paths] == [["d", "b"], ["d", "c"], ["d", "b", "a"]]
    assert result.files["isolated"].blast_ratio == 0
    assert build_change_reach(nx.DiGraph(), "head", "abc", 20).denominator == 0
    singleton = nx.DiGraph()
    singleton.add_edge("only", "only")
    assert build_change_reach(singleton, "head", "abc", 20).files["only"].blast_ratio == 0
