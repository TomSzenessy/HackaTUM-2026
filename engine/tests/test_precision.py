"""#3 precision gate and #4 cycle cut set."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from engine.filters import SourceFile
from engine.parser import parse_source_file
from engine.roles import classify_role
from engine.scoring import DeterministicFinding, apply_precision_gate, module_cycle_cuts
from engine.models import EvidenceRef, ScoreBreakdown


def _parse(tmp_path: Path, rel: str, text: str):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    sf = SourceFile(rel_path=rel, abs_path=path, language="java", module="java:core", layer="domain")
    return parse_source_file(sf)


def _entity_source(n: int) -> str:
    fields = "\n".join(f"    private String f{i};" for i in range(n))
    accessors = "\n".join(
        f"    public String getF{i}() {{ return f{i}; }}\n    public void setF{i}(String v) {{ this.f{i} = v; }}"
        for i in range(n)
    )
    return f"package a.domain;\n@Entity\npublic class User {{\n{fields}\n{accessors}\n}}\n"


def test_entity_with_accessors_is_entity_and_cohesive(tmp_path: Path) -> None:
    pf = _parse(tmp_path, "src/main/java/a/domain/User.java", _entity_source(30))
    assert classify_role(pf) == "entity"
    assert pf.lcom == 0.0


def test_constants_holder_and_entry_point_roles(tmp_path: Path) -> None:
    consts = "package a;\npublic final class Constants {\n" + "\n".join(
        f'    public static final String K{i} = "v{i}";' for i in range(80)
    ) + "\n}\n"
    assert classify_role(_parse(tmp_path, "src/main/java/a/Constants.java", consts)) == "constants"
    app = "package a;\n@SpringBootApplication\npublic class ArtemisApp {\n public static void main(String[] a) {}\n}\n"
    assert classify_role(_parse(tmp_path, "src/main/java/a/ArtemisApp.java", app)) == "entrypoint"


def _finding(category: str, file: str, title: str) -> DeterministicFinding:
    return DeterministicFinding(
        id=title, category=category, severity="high", title=title, score=1.0,
        score_breakdown=ScoreBreakdown(severity=1, reach=1, churn=1), deterministic_facts=["f"],
        affected_nodes=[], affected_edges=[], evidence_refs=[EvidenceRef(file=file, start_line=1, end_line=1)],
        default_diagnosis="d", default_fix="x",
    )


def test_gate_drops_entity_hotspots_and_accessor_moves() -> None:
    roles = {"User.java": "entity", "Svc.java": "logic", "Consts.java": "constants"}
    findings = [
        _finding("hotspot", "User.java", "Low-cohesion god-file hotspot: User.java"),
        _finding("hotspot", "Consts.java", "Low-cohesion god-file hotspot: Consts.java"),
        _finding("hotspot", "Svc.java", "High-reach complexity hotspot: Svc.java"),
        _finding("misplaced_method", "Svc.java", "Misplaced method: Move Svc.getThing() to Repo"),
        _finding("misplaced_method", "Svc.java", "Misplaced method: Move Svc.computeBonus() to Exam"),
    ]
    kept = [f.title for f in apply_precision_gate(findings, roles)]
    assert kept == ["High-reach complexity hotspot: Svc.java", "Misplaced method: Move Svc.computeBonus() to Exam"]


def _edge(src_mod: str, tgt_mod: str, src_file: str, line: int = 1):
    return SimpleNamespace(source_module=src_mod, target_module=tgt_mod, source_file=src_file,
                           target_file=f"{tgt_mod}/T.java", import_line=line)


def test_cycle_cut_is_the_thin_back_edge_and_ignores_entry_point() -> None:
    edges = []
    for a, b in [("a", "b"), ("b", "c"), ("c", "d")]:
        edges += [_edge(a, b, f"{a}/F{i}.java", i + 1) for i in range(10)]
    edges.append(_edge("d", "a", "d/Back.java", 7))
    edges += [_edge("app", m, "app/App.java", 3) for m in "abcd"]
    edges += [_edge(m, "app", f"{m}/UsesApp.java", 4) for m in "a"]
    graph = SimpleNamespace(edges=edges)
    roles = {"app/App.java": "entrypoint"}
    results = module_cycle_cuts(graph, roles)
    assert len(results) == 1
    scc, cuts, total, total_imports = results[0]
    assert (total, total_imports) == (1, 1)
    assert scc == ["a", "b", "c", "d"]
    assert [(a, b, len(es)) for a, b, es in cuts] == [("d", "a", 1)]
    assert cuts[0][2][0].source_file == "d/Back.java"
