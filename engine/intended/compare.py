"""Compare the intended architecture with the actual dependency graph (#39)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from engine.graph import GraphAnalysis, ResolvedEdge
from engine.intended.model import FileFacts, IntendedArchitecture, IntendedRule


@dataclass
class EdgeViolation:
    """An actual edge with the rules it breaks; `declared` outranks `convention` (#26)."""

    edge: ResolvedEdge
    declared: IntendedRule | None = None
    convention: IntendedRule | None = None

    @property
    def rule(self) -> IntendedRule:
        return self.declared or self.convention  # type: ignore[return-value]


ModuleEdgeStatus = Literal["violates", "conforms", "unconstrained"]


@dataclass(frozen=True)
class ModuleEdgeComparison:
    """One actual cross-module dependency `source -> target` against the intended graph on modules.

    - `violates`: at least one of its file edges breaks a rule
    - `conforms`: the intended graph constrains the pair and no file edge breaks a rule
    - `unconstrained`: no rule speaks about the pair, so there is nothing to compare against

    `bypasses_api`: the pair is `restricted` (module-API rule on `target`) and every file edge
    goes to internals; the dependency exists but never through the declared API.
    """

    source_module: str
    target_module: str
    actual_edges: int
    violating_edges: int
    intended_constraint: str | None  # "forbidden" | "restricted" | None
    rules: tuple[str, ...]
    status: ModuleEdgeStatus
    bypasses_api: bool = False


@dataclass(frozen=True)
class ModuleConformance:
    """Per actual module: whether any rule covers it and where its violations are."""

    module: str
    constrained: bool
    internal_violations: int  # violating file edges inside the module
    outgoing_violations: int  # violating file edges to other modules
    incoming_violations: int  # violating file edges from other modules


@dataclass
class ArchitectureComparison:
    violations: list[EdgeViolation]
    layer_violations: list[ResolvedEdge]
    archunit_violations: list[ResolvedEdge]
    unconstrained_modules: list[str]  # actual modules no active rule selects
    # Structural comparison on the shared module nodes (#39):
    # module pairs that depend on each other only through internals of a module-API target
    missing_expected_dependencies: list[tuple[str, str]] = field(default_factory=list)
    # actual module edges the intended graph forbids or restricts and that are broken
    unexpected_module_edges: list[tuple[str, str]] = field(default_factory=list)
    module_edges: list[ModuleEdgeComparison] = field(default_factory=list)
    modules: list[ModuleConformance] = field(default_factory=list)


def _decides(rule: IntendedRule, src: FileFacts, tgt: FileFacts) -> bool | None:
    """True: the edge breaks the rule; False: the rule permits it and ends the search; None: not applicable."""
    if not rule.active:
        return None
    if (rule.source.uses_package or rule.target.uses_package) and not (src.package and tgt.package):
        return None
    if rule.kind == "forbidden":
        return True if rule.source.matches(src) and rule.target.matches(tgt) else None
    if not rule.target.matches(tgt) or rule.target.matches(src) or not rule.source.matches(src):
        return None
    base = rule.target.package_prefix
    pkg = tgt.package or ""
    sub = pkg[len(base) + 1:].split(".", 1)[0] if base and pkg != base else ""
    return not (sub in rule.allowed_subpackages or f"{pkg}.{tgt.class_name}" in rule.ignored_classes)


def first_violation(rules: list[IntendedRule], src: FileFacts, tgt: FileFacts) -> IntendedRule | None:
    for rule in rules:
        verdict = _decides(rule, src, tgt)
        if verdict is not None:
            return rule if verdict else None
    return None


def compare_architectures(intended: IntendedArchitecture, actual: GraphAnalysis) -> ArchitectureComparison:
    """Check every actual edge against the intended rules, in rule order; the first rule that decides wins.

    Declared and convention rules are judged separately, so an edge can break both; the
    declared rule names the edge (`archunit_violation`, `rule_violated`). For backward
    compatibility the verdicts are also written onto `actual`: each `ResolvedEdge`'s flags,
    `edge_type` and `rule_violated`, and `layer_violations`, `archunit_violations`,
    `layered_convention` and `has_declared_rules`. Running it twice gives the same result.
    """
    declared = [r for r in intended.rules if r.declared]
    convention = [r for r in intended.rules if not r.declared]
    violations: list[EdgeViolation] = []
    layer_violations: list[ResolvedEdge] = []
    archunit_violations: list[ResolvedEdge] = []

    for edge in actual.edges:
        src, tgt = intended.files.get(edge.source_file), intended.files.get(edge.target_file)
        d = first_violation(declared, src, tgt) if src and tgt else None
        c = first_violation(convention, src, tgt) if src and tgt else None
        edge.is_archunit_violation = d is not None
        edge.is_layer_violation = c is not None
        edge.rule_violated = (d or c).message if (d or c) else None
        edge.edge_type = "archunit_violation" if d else ("layer_violation" if c else "import")
        if d or c:
            violations.append(EdgeViolation(edge, d, c))
        if c:
            layer_violations.append(edge)
        if d:
            archunit_violations.append(edge)

    actual.layer_violations = layer_violations
    actual.archunit_violations = archunit_violations
    actual.layered_convention = intended.layered_convention
    actual.has_declared_rules = intended.has_declared_rules

    active = [r for r in intended.rules if r.active]
    constrained = {
        actual.file_graph.nodes[path].get("module")
        for path, facts in intended.files.items()
        if path in actual.file_graph
        and any(r.target.matches(facts) or (r.kind == "forbidden" and r.source.matches(facts)) for r in active)
    }
    unconstrained = sorted(str(m) for m in actual.module_graph.nodes if m not in constrained)
    module_edges = compare_module_graphs(intended, actual, violations)
    return ArchitectureComparison(
        violations,
        layer_violations,
        archunit_violations,
        unconstrained,
        missing_expected_dependencies=[(m.source_module, m.target_module) for m in module_edges if m.bypasses_api],
        unexpected_module_edges=[(m.source_module, m.target_module) for m in module_edges if m.status == "violates"],
        module_edges=module_edges,
        modules=_module_conformance(actual, violations, set(unconstrained)),
    )


def compare_module_graphs(
    intended: IntendedArchitecture, actual: GraphAnalysis, violations: list[EdgeViolation]
) -> list[ModuleEdgeComparison]:
    """Lay the intended graph on modules over the actual module graph, one row per actual module edge."""
    edge_counts: Counter[tuple[str, str]] = Counter()
    for e in actual.edges:
        if e.source_module != e.target_module:
            edge_counts[(e.source_module, e.target_module)] += 1
    violating: Counter[tuple[str, str]] = Counter(
        (v.edge.source_module, v.edge.target_module) for v in violations if v.edge.source_module != v.edge.target_module
    )
    resolved = intended.resolved_module_graph
    rows: list[ModuleEdgeComparison] = []
    for pair in sorted(edge_counts):
        total, bad = edge_counts[pair], violating[pair]
        data = resolved.edges[pair] if resolved.has_edge(*pair) else None
        constraint = data["constraint"] if data else None
        status: ModuleEdgeStatus = "violates" if bad else ("conforms" if data else "unconstrained")
        rows.append(
            ModuleEdgeComparison(
                source_module=pair[0],
                target_module=pair[1],
                actual_edges=total,
                violating_edges=bad,
                intended_constraint=constraint,
                rules=tuple(data["rules"]) if data else (),
                status=status,
                bypasses_api=constraint == "restricted" and bad == total,
            )
        )
    return rows


def _module_conformance(
    actual: GraphAnalysis, violations: list[EdgeViolation], unconstrained: set[str]
) -> list[ModuleConformance]:
    internal: Counter[str] = Counter()
    outgoing: Counter[str] = Counter()
    incoming: Counter[str] = Counter()
    for v in violations:
        src, tgt = v.edge.source_module, v.edge.target_module
        if src == tgt:
            internal[src] += 1
        else:
            outgoing[src] += 1
            incoming[tgt] += 1
    return [
        ModuleConformance(str(m), str(m) not in unconstrained, internal[m], outgoing[m], incoming[m])
        for m in sorted(actual.module_graph.nodes, key=str)
    ]
