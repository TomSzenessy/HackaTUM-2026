"""Declared TypeScript boundaries (Biome, ESLint, dependency-cruiser, Nx), workspace dependencies,
generic ArchUnit forms, and documentation names for workspaces (#39, #40)."""

from __future__ import annotations

import json
from pathlib import Path

from engine.intended import analyze_architecture, discover_with_context
from engine.intended.archunit import extract_generic_archunit_rules, package_selector
from engine.intended.jsliteral import JsSource
from engine.intended.model import FileFacts, Selector
from engine.analysis.parser import parse_source_file
from engine.tests.test_architecture_characterization import _write


def _pkg(name: str, deps: tuple[str, ...] = (), extra: dict | None = None) -> str:
    return json.dumps({"name": name, "dependencies": {d: "*" for d in deps}, **(extra or {})})


# lib must not use features; api may only use types; lib -> features and api -> lib break that.
MONO = {
    "package.json": json.dumps({"name": "mono", "private": True, "workspaces": ["packages/*", "apps/*"]}),
    "packages/lib/package.json": _pkg("@acme/lib", ("@acme/types",)),
    "packages/lib/src/index.ts": "import { f } from '@acme/features';\nimport { u } from './util';\nexport const lib = 1;\n",
    "packages/lib/src/util.ts": "export const u = 1;\n",
    "packages/features/package.json": _pkg("@acme/features", ("@acme/lib",)),
    "packages/features/src/index.ts": "import { lib } from '@acme/lib';\nexport const f = 1;\n",
    "packages/types/package.json": _pkg("@acme/types"),
    "packages/types/src/index.ts": "export type T = number;\n",
    "apps/api/package.json": _pkg("@acme/api", ("@acme/types",)),
    "apps/api/src/main.ts": "import { T } from '@acme/types';\nimport { lib } from '@acme/lib';\nimport { x } from './x';\n",
    "apps/api/src/x.ts": "export const x = 1;\n",
}

BIOME = """{
  "$schema": "https://biomejs.dev/schemas/2.0.0/schema.json",
  // comments are fine
  "overrides": [
    { "includes": ["packages/lib/**/*.{ts,tsx}"],
      "linter": { "rules": { "style": { "noRestrictedImports": { "level": "error", "options": {
        "patterns": [ { "group": ["@acme/features", "@acme/features/**"], "message": "lib must not use features" } ]
      } } } } } },
    { "includes": ["apps/api/**"],
      "linter": { "rules": { "style": { "noRestrictedImports": { "level": "error", "options": {
        "patterns": [ { "group": ["@acme/*", "@acme/**", "!@acme/types", "!@acme/types/**"], "message": "api only uses types" } ]
      } } } } } },
    { "includes": ["packages/types/**"],
      "linter": { "rules": { "style": { "noRestrictedImports": "off" } } } }
  ]
}
"""

ESLINT_FLAT = """import base from "./base.mjs";
const shared = { files: ["**/*.ts"] };
export default [
  ...base,
  shared,
  {
    files: ["packages/lib/**/*.ts"],
    rules: {
      "no-restricted-imports": ["error", { patterns: [{ group: ["@acme/features"], message: "lib must not use features" }] }],
      "@typescript-eslint/no-restricted-imports": ["error", { paths: [{ name: "@acme/types", importNames: ["T"] }] }],
    },
  },
  {
    files: ["apps/api/**/*.ts"],
    rules: { "no-restricted-imports": ["error", { patterns: ["@acme/*", "!@acme/types"] }] },
  },
  {
    rules: {
      "import/no-restricted-paths": ["error", { zones: [{ target: "./packages/types", from: "./packages/lib", message: "types stay leaf" }] }],
      "computed-rule": makeRule(),
    },
  },
];
"""

DEPCRUISE = """/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    { name: "lib-not-features", severity: "error", comment: "lib must not use features",
      from: { path: "^packages/lib" }, to: { path: "^packages/features" } },
    { name: "api-not-lib", severity: "warn", from: { path: "^apps/api", pathNot: "\\\\.spec\\\\.ts$" }, to: { path: "^packages/lib" } },
    { name: "same-folder", from: { path: "^packages/([^/]+)/" }, to: { path: "^packages/$1/" } },
    { name: "no-circular", severity: "warn", from: {}, to: { circular: true } },
    { name: "off-rule", severity: "ignore", from: { path: "^apps" }, to: { path: "^packages" } },
  ],
  allowed: [ { from: { path: "^packages/features" }, to: { path: "^packages/lib" } } ],
  options: { doNotFollow: { path: "node_modules" } },
};
"""

NX_ESLINT = """{
  "root": true,
  "overrides": [ { "files": ["*.ts"], "rules": {
    "@nx/enforce-module-boundaries": ["error", { "depConstraints": [
      { "sourceTag": "type:lib", "onlyDependOnLibsWithTags": ["type:util"] },
      { "sourceTag": "type:app", "notDependOnLibsWithTags": ["type:lib"] }
    ] }]
  } } ]
}
"""


def _analyze(tmp_path: Path, extra: dict[str, str]):
    _write(tmp_path, {**MONO, **extra})
    sources, ctx = discover_with_context(tmp_path)
    parsed = [parse_source_file(sf) for sf in sources]
    return (parsed, ctx, *analyze_architecture(tmp_path, parsed, ctx))


def _broken(graph) -> list[tuple[str, str, str | None]]:
    return sorted((e.source_file, e.target_file, e.rule_violated.split(":", 1)[0] if e.rule_violated else None)
                  for e in graph.edges if e.is_archunit_violation)


def _rules(intended, provider: str):
    return [r for r in intended.rules if r.provider == provider]


# --- literal reader ---------------------------------------------------------------------------


def test_js_source_reads_literals_and_skips_computed_values() -> None:
    js = JsSource(ESLINT_FLAT)
    files = [js.value_or_none(k.value_pos) for k in js.find("files")]
    assert files == [["**/*.ts"], ["packages/lib/**/*.ts"], ["apps/api/**/*.ts"]]
    (computed,) = js.find("computed-rule")
    assert js.value_or_none(computed.value_pos) is None
    (hit,) = js.find("import/no-restricted-paths")
    assert js.value(hit.value_pos)[1]["zones"][0]["message"] == "types stay leaf"


# --- Biome ------------------------------------------------------------------------------------


def test_biome_restrictions_flag_the_violating_imports(tmp_path: Path) -> None:
    _, ctx, graph, intended, _ = _analyze(tmp_path, {"biome.json": BIOME})
    assert ctx.config_files["biome"] == [tmp_path / "biome.json"]
    assert len(_rules(intended, "biome")) == 2  # the switched-off one is skipped
    assert _broken(graph) == [
        ("apps/api/src/main.ts", "packages/lib/src/index.ts", "biome"),
        ("packages/lib/src/index.ts", "packages/features/src/index.ts", "biome"),
    ]


def test_package_name_rules_never_flag_imports_inside_the_package(tmp_path: Path) -> None:
    _, _, graph, intended, _ = _analyze(tmp_path, {"biome.json": BIOME})
    api_rule = [r for r in _rules(intended, "biome") if "api" in r.message][0]
    assert api_rule.cross_module_only
    inside = [e for e in graph.edges if e.source_file == "apps/api/src/main.ts" and e.target_file == "apps/api/src/x.ts"]
    assert inside and not inside[0].is_archunit_violation


def test_lint_rules_map_onto_the_workspace_modules(tmp_path: Path) -> None:
    _, _, _, intended, _ = _analyze(tmp_path, {"biome.json": BIOME})
    edges = intended.resolved_module_graph.edges
    assert edges["web:packages/lib", "web:packages/features"]["constraint"] == "forbidden"
    assert edges["web:apps/api", "web:packages/lib"]["constraint"] == "forbidden"
    assert edges["web:apps/api", "web:packages/types"]["constraint"] == "allowed"  # declared in package.json


# --- ESLint -----------------------------------------------------------------------------------


def test_eslint_flat_config_restrictions_and_zones(tmp_path: Path) -> None:
    _, _, graph, intended, _ = _analyze(tmp_path, {"eslint.config.mjs": ESLINT_FLAT})
    rules = _rules(intended, "eslint")
    assert [r.kind for r in rules] == ["forbidden", "forbidden", "forbidden"]  # importNames restriction skipped
    zone = rules[-1]
    assert (zone.source.label(), zone.target.label()) == ("glob:packages/types/*", "glob:packages/lib/*")
    assert _broken(graph) == [
        ("apps/api/src/main.ts", "packages/lib/src/index.ts", "eslint"),
        ("packages/lib/src/index.ts", "packages/features/src/index.ts", "eslint"),
    ]


def test_eslintrc_in_a_package_and_package_json_eslint_config(tmp_path: Path) -> None:
    rc = json.dumps({"rules": {"no-restricted-imports": ["error", "@acme/features"]}})
    api = json.loads(MONO["apps/api/package.json"])
    api["eslintConfig"] = {"rules": {"no-restricted-imports": [2, {"paths": ["@acme/lib"]}]}}
    _, _, graph, intended, _ = _analyze(tmp_path, {"packages/lib/.eslintrc.json": rc, "apps/api/package.json": json.dumps(api)})
    rules = _rules(intended, "eslint")
    assert sorted(r.file for r in rules) == ["apps/api/package.json", "packages/lib/.eslintrc.json"]
    assert {r.source.label() for r in rules} == {"glob:packages/lib/*", "glob:apps/api/*"}
    assert len(_broken(graph)) == 2


# --- dependency-cruiser -----------------------------------------------------------------------


def test_dependency_cruiser_forbidden_and_allowed_rules(tmp_path: Path) -> None:
    _, _, graph, intended, comparison = _analyze(tmp_path, {".dependency-cruiser.js": DEPCRUISE})
    rules = _rules(intended, "dependency-cruiser")
    names = [(r.name.rsplit("#", 1)[1], r.kind, r.enforced) for r in rules]
    assert names == [("lib-not-features", "forbidden", True), ("api-not-lib", "forbidden", True), ("allowed", "allowed", False)]
    assert rules[1].source == Selector(any_of=(Selector(path_regex="^apps/api"),), not_any=(Selector(path_regex="\\.spec\\.ts$"),))
    assert [b[:2] for b in _broken(graph)] == [
        ("apps/api/src/main.ts", "packages/lib/src/index.ts"),
        ("packages/lib/src/index.ts", "packages/features/src/index.ts"),
    ]
    assert {(v.rule.file, v.rule.line) for v in comparison.violations if v.rule.provider == "dependency-cruiser"} == {
        (".dependency-cruiser.js", 4), (".dependency-cruiser.js", 6),
    }


def test_eslint_boundaries_literal_element_types(tmp_path: Path) -> None:
    config = json.dumps({
        "settings": {"boundaries/elements": [
            {"type": "lib", "pattern": "packages/lib"},
            {"type": "features", "pattern": "packages/features"},
            {"type": "types", "pattern": "packages/types"},
            {"type": "api", "mode": "full", "pattern": "apps/api/**/*.ts"},
        ]},
        "rules": {"boundaries/element-types": ["error", {"default": "allow", "rules": [
            {"from": "lib", "disallow": ["features"]},
            {"from": ["api"], "disallow": ["lib", "types"]},
            {"from": "api", "allow": ["types"]},
        ]}]},
    }, indent=2)
    _, _, graph, intended, comparison = _analyze(tmp_path, {".eslintrc.json": config})
    assert _broken(graph) == [
        ("apps/api/src/main.ts", "packages/lib/src/index.ts", "eslint"),
        ("packages/lib/src/index.ts", "packages/features/src/index.ts", "eslint"),
    ]
    assert len(_rules(intended, "eslint")) == 2
    expected_line = next(i for i, line in enumerate(config.splitlines(), 1) if '"boundaries/element-types"' in line)
    assert {(v.rule.file, v.rule.line) for v in comparison.violations if v.rule.provider == "eslint"} == {
        (".eslintrc.json", expected_line),
    }

    ignored = json.loads(config)
    ignored["ignorePatterns"] = ["apps/api/src/main.ts"]
    _, _, graph, intended, _ = _analyze(tmp_path, {".eslintrc.json": json.dumps(ignored)})
    assert not _broken(graph)
    assert not _rules(intended, "eslint")


# --- Nx ---------------------------------------------------------------------------------------


def test_nx_dep_constraints_over_project_tags(tmp_path: Path) -> None:
    tags = {
        "packages/lib/project.json": {"name": "lib", "tags": ["type:lib"]},
        "packages/features/project.json": {"name": "features", "tags": ["type:lib"]},
        "packages/types/project.json": {"name": "types", "tags": ["type:util"]},
        "apps/api/project.json": {"name": "api", "tags": ["type:app"]},
    }
    _, _, graph, intended, _ = _analyze(tmp_path, {".eslintrc.json": NX_ESLINT, **{k: json.dumps(v) for k, v in tags.items()}})
    rules = _rules(intended, "nx")
    assert sorted((r.kind, r.source.label()) for r in rules) == [
        ("forbidden", "glob:apps/api/*"),
        ("only_depends_on", "glob:packages/features/*"),
        ("only_depends_on", "glob:packages/lib/*"),
    ]
    # lib -> features (a lib may only use utils), features -> lib likewise, api -> lib (apps must not use libs)
    assert [b[:2] for b in _broken(graph)] == [
        ("apps/api/src/main.ts", "packages/lib/src/index.ts"),
        ("packages/features/src/index.ts", "packages/lib/src/index.ts"),
        ("packages/lib/src/index.ts", "packages/features/src/index.ts"),
    ]


# --- workspace dependencies and docs ----------------------------------------------------------


def test_workspace_dependencies_are_documented_edges_and_never_flag(tmp_path: Path) -> None:
    _, _, graph, intended, _ = _analyze(tmp_path, {})
    rules = _rules(intended, "workspace-dependencies")
    assert sorted(r.name for r in rules) == [
        "workspace:@acme/api->@acme/types", "workspace:@acme/features->@acme/lib", "workspace:@acme/lib->@acme/types"
    ]
    assert all(r.kind == "allowed" and not r.enforced for r in rules)
    assert _broken(graph) == [] and not intended.has_declared_rules


def test_docs_name_workspace_packages_by_package_name_or_folder(tmp_path: Path) -> None:
    doc = "```mermaid\nflowchart LR\n  api --> types\n```\n\n`@acme/lib` must not depend on `@acme/features`.\n"
    _, _, _, intended, _ = _analyze(tmp_path, {"docs/architecture.md": doc})
    rules = _rules(intended, "documentation")
    assert [(r.kind, r.source.label(), r.target.label()) for r in rules] == [
        ("allowed", "mod:web:apps/api", "mod:web:packages/types"),
        ("forbidden", "mod:web:packages/lib", "mod:web:packages/features"),
    ]


def test_snapshot_entry_points_see_the_same_rule_sources(tmp_path: Path) -> None:
    from engine.history.diff import _analyze_snapshot_metrics

    _write(tmp_path, {**MONO, "biome.json": BIOME})
    metrics = _analyze_snapshot_metrics(tmp_path, "HEAD")
    assert ("packages/lib/src/index.ts", "packages/features/src/index.ts") in metrics["violation_sigs"]


# --- ArchUnit beyond the single package pair --------------------------------------------------

J = "src/main/java/org/acme/app"
T = "src/test/java/org/acme/app/arch"
JAVA = {
    f"{J}/web/WebController.java": (
        "package org.acme.app.web;\nimport org.acme.app.service.OrderService;\n"
        "import org.acme.app.repository.OrderRepository;\nclass WebController {}\n"
    ),
    f"{J}/service/OrderService.java": (
        "package org.acme.app.service;\nimport org.acme.app.repository.OrderRepository;\n"
        "import org.acme.app.web.WebController;\nclass OrderService {}\n"
    ),
    f"{J}/repository/OrderRepository.java": (
        "package org.acme.app.repository;\nimport org.acme.app.util.Ids;\nclass OrderRepository {}\n"
    ),
    f"{J}/util/Ids.java": "package org.acme.app.util;\nimport org.acme.app.service.OrderService;\nclass Ids {}\n",
    f"{T}/ArchitectureTest.java": (
        "class ArchitectureTest {\n"
        "  static final String REPO = \"..repo\" + \"sitory..\";\n"
        "  @ArchTest static final ArchRule layers = layeredArchitecture().consideringAllDependencies()\n"
        "      .layer(\"Web\").definedBy(\"..web..\")\n"
        "      .layer(\"Service\").definedBy(\"..service..\")\n"
        "      .layer(\"Repo\").definedBy(REPO)\n"
        "      .whereLayer(\"Web\").mayNotBeAccessedByAnyLayer()\n"
        "      .whereLayer(\"Service\").mayOnlyBeAccessedByLayers(\"Web\")\n"
        "      .whereLayer(\"Repo\").mayOnlyBeAccessedByLayers(\"Service\");\n"
        "  @ArchTest static final ArchRule util = classes().that().resideInAPackage(\"..util..\")\n"
        "      .should().onlyDependOnClassesThat().resideInAnyPackage(\"..util..\", \"java..\");\n"
        "  @ArchTest static final ArchRule repo = classes().that().resideInAPackage(\"..repository..\")\n"
        "      .should().onlyBeAccessed().byAnyPackage(\"..service..\", \"..repository..\");\n"
        "  @ArchTest static final ArchRule many = noClasses().that().resideInAnyPackage(\"..web..\", \"..util..\")\n"
        "      .should().accessClassesThat().resideInAPackage(\"..repository..\");\n"
        "  @ArchTest static final ArchRule annotated = noClasses().that().areAnnotatedWith(Foo.class)\n"
        "      .should().dependOnClassesThat().resideInAPackage(\"..web..\");\n"
        "  // @ArchTest static final ArchRule commented = noClasses().that().resideInAnyPackage(\"..x..\")\n"
        "}\n"
    ),
}


def test_archunit_package_patterns() -> None:
    assert package_selector("..service..") == Selector(package_contains="service")
    assert package_selector("org.acme..") == Selector(package_prefix="org.acme")
    ending, exact = package_selector("..web"), package_selector("org.acme")
    inside = lambda selector, package: selector.matches(FileFacts("A.java", "java", package, "A"))
    assert inside(ending, "org.web") and not inside(ending, "org.web.dto") and not inside(ending, "org.cobweb")
    assert inside(exact, "org.acme") and not inside(exact, "org.acme.web")
    assert package_selector("..app.(*)..") is None


def test_a_rule_without_a_source_covers_only_the_classes_it_is_checked_against(tmp_path: Path) -> None:
    test = """
import com.tngtech.archunit.lang.ArchRule;

class ContractArchitectureTest {
    private static final JavaClasses DOMAIN = IMPORTER.importPackages("org.app.domain");
    private static final JavaClasses PORTS = IMPORTER.importClasses(Port.class);

    @Test
    void contracts() {
        noClasses().should().dependOnClassesThat().resideInAPackage("..web..").check(DOMAIN);
        noClasses().should().dependOnClassesThat().resideInAPackage("..web..").check(PORTS);
        noClasses().should().dependOnClassesThat().resideInAPackage("..legacy..").check(productionClasses);
    }
}
"""
    _write(tmp_path, {"src/test/java/org/app/ContractArchitectureTest.java": test})
    rules = extract_generic_archunit_rules(discover_with_context(tmp_path)[1].config_files["archunit"], tmp_path)
    assert [(r.line, r.source) for r in rules] == [(10, Selector(package_prefix="org.app.domain")), (12, Selector())]


def test_archunit_layered_whitelists_and_package_lists(tmp_path: Path) -> None:
    _write(tmp_path, JAVA)
    sources, ctx = discover_with_context(tmp_path)
    parsed = [parse_source_file(sf) for sf in sources]
    graph, intended, _ = analyze_architecture(tmp_path, parsed, ctx)
    generic = [r for r in intended.rules if r.provider == "java-archunit"]
    assert [(r.kind, r.line) for r in generic] == [
        ("forbidden", 3), ("forbidden", 3), ("forbidden", 3),
        ("only_depends_on", 10), ("only_accessed_by", 12), ("forbidden", 14),
    ]  # the annotated rule and the commented one are skipped
    flagged = {(e.source_file.split("/")[-1], e.target_file.split("/")[-1]) for e in graph.edges if e.is_archunit_violation}
    assert flagged == {
        ("OrderService.java", "WebController.java"),  # Web may not be accessed by any layer
        ("WebController.java", "OrderRepository.java"),  # Repo only by Service; repository only by service/repository
        ("Ids.java", "OrderService.java"),  # util may only depend on util
    }
    assert intended.has_declared_rules
