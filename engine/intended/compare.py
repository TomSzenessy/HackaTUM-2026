"""Compare the intended architecture with the actual dependency graph (#39)."""

from __future__ import annotations

from dataclasses import dataclass

from engine.analysis.graph import GraphAnalysis, ResolvedEdge
from engine.intended.model import FileFacts, IntendedArchitecture, IntendedRule, Selector


@dataclass
class EdgeViolation:
    """An actual edge with the rules it breaks; `declared` outranks `convention` (#26)."""

    edge: ResolvedEdge
    declared: IntendedRule | None = None
    convention: IntendedRule | None = None

    @property
    def rule(self) -> IntendedRule:
        return self.declared or self.convention  # type: ignore[return-value]


@dataclass
class ArchitectureComparison:
    violations: list[EdgeViolation]
    layer_violations: list[ResolvedEdge]
    archunit_violations: list[ResolvedEdge]
    unconstrained_modules: list[str]  # actual modules no active rule selects


def _decides(rule: IntendedRule, src: FileFacts, tgt: FileFacts) -> bool | None:
    """Return True for a violation and None to continue checking other rules."""
    if not rule.active or rule.kind == "allowed":
        return None
    if rule.cross_module_only and src.module == tgt.module:
        return None
    if rule.requires_package and not (src.package and tgt.package):
        return None
    if rule.kind == "only_depends_on":
        if not rule.source.matches(src) or rule.source.matches(tgt):
            return None
        return None if any(e.matches(tgt) for e in rule.exceptions) else True
    if rule.kind == "only_accessed_by":
        if not rule.target.matches(tgt) or rule.target.matches(src):
            return None
        return None if any(e.matches(src) for e in rule.exceptions) else True
    if rule.kind == "forbidden":
        return True if rule.source.matches(src) and rule.target.matches(tgt) else None
    if not rule.target.matches(tgt) or rule.target.matches(src) or not rule.source.matches(src):
        return None
    base = rule.target.package_prefix
    pkg = tgt.package or ""
    sub = pkg[len(base) + 1:].split(".", 1)[0] if base and pkg != base else ""
    if sub in rule.allowed_subpackages or f"{pkg}.{tgt.class_name}" in rule.ignored_classes:
        return None
    return True


def first_violation(rules: list[IntendedRule], src: FileFacts, tgt: FileFacts) -> IntendedRule | None:
    for rule in rules:
        if _decides(rule, src, tgt):
            return rule
    return None


def compare_architectures(intended: IntendedArchitecture, actual: GraphAnalysis) -> ArchitectureComparison:
    """Check every actual edge against the intended rules, in rule order; the first violated rule wins.

    Declared and convention rules are judged separately, so an edge can break both; the
    declared rule names the edge (`archunit_violation`, `rule_violated`). For backward
    compatibility the verdicts are also written onto `actual`: each `ResolvedEdge`'s flags,
    `edge_type` and `rule_violated`, and `layer_violations`, `archunit_violations`,
    `layered_convention` and `has_declared_rules`. Running it twice gives the same result.
    """
    enforced = [r for r in intended.rules if r.enforced]
    declared = [r for r in enforced if r.declared]
    convention = [r for r in enforced if not r.declared]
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

    active = [r for r in enforced if r.active]
    any_file = Selector()
    constrained = {
        actual.file_graph.nodes[path].get("module")
        for path, facts in intended.files.items()
        if path in actual.file_graph
        and any(
            (facts.package or not r.requires_package)
            and (
                ((r.kind != "only_depends_on" or r.target != any_file) and r.target.matches(facts))
                or (r.kind in ("forbidden", "only_depends_on") and r.source.matches(facts))
            )
            for r in active
        )
    }
    unconstrained = sorted(str(m) for m in actual.module_graph.nodes if m not in constrained)
    return ArchitectureComparison(violations, layer_violations, archunit_violations, unconstrained)
