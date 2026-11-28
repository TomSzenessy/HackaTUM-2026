"""Rule rediscovery (#11): infer module boundaries from the graph, compare with declared rules.

Without reading any ArchUnit test, every module's *de facto public surface* is inferred from
where other modules' imports land: the module's subpackages (api, domain, service, ...) that
receive at least `share` of its incoming cross-module imports. Then the declared module-API
rules (`extract_module_api_rules`) are compared with that inference:

- agreement: for declared modules, the share of incoming imports that land in the declared
  allowed subpackages, and whether the inferred surface is inside the declared one
- what the rules miss: modules without a declared rule whose other-module imports reach into
  internal subpackages (service, repository, web, ...), i.e. candidate rules, with evidence

Usage:
    python -m engine.rule_rediscovery --repo /path/to/Artemis
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from engine.filters import discover_source_files
from engine.graph import GraphAnalysis
from engine.intended import IntendedContext, analyze_architecture
from engine.parser import ModuleApiRule, ParsedFile, parse_source_file

INTERNAL_HINTS = ("service", "repository", "web", "internal", "impl", "config")


def _module_root(packages: list[str]) -> str:
    """Longest common package prefix of a module's files."""
    split = [p.split(".") for p in packages if p]
    if not split:
        return ""
    prefix = []
    for parts in zip(*split):
        if len(set(parts)) != 1:
            break
        prefix.append(parts[0])
    return ".".join(prefix)


def rediscover(parsed: list[ParsedFile], graph: GraphAnalysis, rules: list[ModuleApiRule], share: float = 0.05) -> dict:
    pkg_of = {pf.source.rel_path: pf.package_name or "" for pf in parsed if pf.source.language == "java"}
    pkgs_by_module: dict[str, list[str]] = defaultdict(list)
    for pf in parsed:
        if pf.source.language == "java" and pf.package_name:
            pkgs_by_module[pf.source.module].append(pf.package_name)
    roots = {m: _module_root(ps) for m, ps in pkgs_by_module.items()}

    incoming: dict[str, Counter] = defaultdict(Counter)
    examples: dict[tuple[str, str], list[str]] = defaultdict(list)
    for e in graph.edges:
        if e.source_module == e.target_module or e.target_file not in pkg_of or e.source_file not in pkg_of:
            continue
        root = roots.get(e.target_module, "")
        tgt_pkg = pkg_of[e.target_file]
        if not root or not tgt_pkg.startswith(root):
            continue
        sub = tgt_pkg[len(root):].lstrip(".").split(".", 1)[0] or "(root)"
        incoming[e.target_module][sub] += 1
        if len(examples[(e.target_module, sub)]) < 3:
            examples[(e.target_module, sub)].append(f"{e.source_file}:{e.import_line}")

    declared = {r.module_package: r for r in rules}
    modules = []
    for module, counts in sorted(incoming.items()):
        total = sum(counts.values())
        surface = sorted(sub for sub, n in counts.items() if n / total >= share)
        rule = declared.get(roots.get(module, ""))
        entry = {
            "module": module,
            "package": roots.get(module, ""),
            "incoming_imports": total,
            "inferred_surface": surface,
            "declared_surface": list(rule.allowed_subpackages) if rule else None,
        }
        if rule:
            allowed = sum(n for sub, n in counts.items() if sub in rule.allowed_subpackages)
            entry["in_declared_surface_pct"] = round(100.0 * allowed / total, 1)
            entry["inferred_within_declared"] = set(surface) <= set(rule.allowed_subpackages)
        else:
            leaks = {sub: n for sub, n in counts.items() if sub in INTERNAL_HINTS}
            entry["internal_imports"] = sum(leaks.values())
            entry["internal_examples"] = {sub: examples[(module, sub)] for sub in sorted(leaks)}
        modules.append(entry)

    declared_entries = [m for m in modules if m["declared_surface"] is not None]
    undeclared = sorted((m for m in modules if m["declared_surface"] is None and m.get("internal_imports")),
                        key=lambda m: (-m["internal_imports"], m["module"]))
    return {
        "declared_rules": len(rules),
        "declared_modules_seen": len(declared_entries),
        "agreement_pct": round(
            100.0 * sum(m["inferred_within_declared"] for m in declared_entries) / len(declared_entries), 1
        ) if declared_entries else None,
        "median_in_declared_surface_pct": (
            sorted(m["in_declared_surface_pct"] for m in declared_entries)[len(declared_entries) // 2]
            if declared_entries else None
        ),
        "candidate_rules": undeclared[:15],
        "modules": modules,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Infer module boundaries from imports and compare with declared rules")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    archunit: list[Path] = []
    parsed = [parse_source_file(sf) for sf in discover_source_files(repo, archunit_out=archunit)]
    graph, intended, _ = analyze_architecture(repo, parsed, IntendedContext(archunit_files=archunit))
    rules = [r for r in intended.declared_origins() if isinstance(r, ModuleApiRule)]
    result = rediscover(parsed, graph, rules)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(f"declared module rules: {result['declared_rules']} | agreement (inferred surface within declared): "
          f"{result['agreement_pct']}% | median share of imports inside the declared surface: "
          f"{result['median_in_declared_surface_pct']}%")
    for m in result["candidate_rules"][:8]:
        print(f"  candidate rule for {m['module']}: {m['internal_imports']} imports reach "
              f"{', '.join(m['internal_examples'])} (e.g. {next(iter(m['internal_examples'].values()))[0]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
