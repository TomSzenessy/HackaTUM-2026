"""Map the intended rules onto the actual modules (#39).

The rules speak in selectors (layers, package fragments, globs); the actual graph speaks in
modules (`engine.languages.conventions.infer_module`). This module resolves every active rule to the
actual module pairs it constrains, so the intended graph and the actual graph share the
same nodes and can be compared edge by edge.

A module edge `A -> B` in the resolved graph means "some files of A are constrained in how
they may depend on some files of B":

- `forbidden`: a `forbidden` rule's source matches files in A and its target files in B
- `restricted`: an `allowed_only` rule's target lies in B and A holds outside code, so A may
  only reach B's allowed subpackages (or its ignored classes)
- `allowed`: an `allowed` rule (documentation: a diagram arrow, "A may only use B") says
  files of A depend on files of B
- whitelists (`only_depends_on`, `only_accessed_by`) are `forbidden` towards every module that
  holds files outside the whitelist

A pair keeps its strongest kind: `forbidden` over `restricted` over `allowed`; `rules` lists them all. Rules whose source and target meet inside one module
constrain that module internally; they are listed on the node (`internal_rules`), because the
actual module graph has no self-loops either.
"""

from __future__ import annotations

from collections.abc import Iterable

import networkx as nx

from engine.intended.model import FileFacts, IntendedRule, Selector

_RANK = {"allowed": 0, "restricted": 1, "forbidden": 2}


class ModuleResolver:
    """Which actual modules a rule's selectors reach; selector results are cached by label."""

    def __init__(self, files: dict[str, FileFacts]) -> None:
        self.facts = [files[path] for path in sorted(files)]
        self.matched: dict[str, set[str]] = {}

    def modules_of(self, selector: Selector) -> set[str]:
        label = selector.label()
        if label not in self.matched:
            self.matched[label] = {f.module for f in self.facts if f.module and selector.matches(f)}
        return self.matched[label]

    def _outside(self, inside: Selector, rule: IntendedRule) -> set[str]:
        return {
            f.module for f in self.facts
            if f.module and not inside.matches(f) and not any(e.matches(f) for e in rule.exceptions)
        }

    def resolve(self, rule: IntendedRule) -> tuple[set[str], set[str], str]:
        """(source modules, target modules, constraint kind) the rule constrains."""
        if rule.kind in ("forbidden", "allowed"):
            return self.modules_of(rule.source), self.modules_of(rule.target), rule.kind
        if rule.kind == "only_depends_on":
            return self.modules_of(rule.source), self._outside(rule.source, rule), "forbidden"
        if rule.kind == "only_accessed_by":
            return self._outside(rule.target, rule), self.modules_of(rule.target), "forbidden"
        sources = {f.module for f in self.facts if f.module and rule.source.matches(f) and not rule.target.matches(f)}
        return sources, self.modules_of(rule.target), "restricted"


def map_rules_to_modules(
    rules: Iterable[IntendedRule], files: dict[str, FileFacts]
) -> tuple[nx.DiGraph, dict[str, list[str]]]:
    """The intended graph on actual modules, and the modules each selector label matched."""
    resolver = ModuleResolver(files)
    graph = nx.DiGraph()
    for module in sorted({f.module for f in resolver.facts if f.module}):
        graph.add_node(module, internal_rules=[], metrics={})

    for rule in rules:
        if not rule.active:
            continue
        sources, targets, constraint = resolver.resolve(rule)
        for src in sorted(sources):
            for tgt in sorted(targets):
                if src == tgt:
                    if rule.kind == "forbidden" and not rule.cross_module_only and rule.name not in graph.nodes[src]["internal_rules"]:
                        graph.nodes[src]["internal_rules"].append(rule.name)
                    continue
                if graph.has_edge(src, tgt):
                    data = graph[src][tgt]
                    if rule.name not in data["rules"]:
                        data["rules"].append(rule.name)
                    if _RANK[constraint] > _RANK[data["constraint"]]:
                        data["constraint"] = constraint
                else:
                    graph.add_edge(src, tgt, constraint=constraint, rules=[rule.name], metrics={})

    return graph, {label: sorted(mods) for label, mods in sorted(resolver.matched.items())}
