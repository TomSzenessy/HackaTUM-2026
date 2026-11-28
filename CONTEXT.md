# Project Context

<!-- index: design | Project vocabulary | A term is ambiguous or a domain model changes. -->

This glossary gives agents and designers shared language for an evolving
product. It defines meaning, not implementation or task status.

## Language

**Project**: a versioned product or creative work with a declared purpose and
quality bar.
_Avoid_: codebase when the product is not primarily code.

**Surface**: an independently owned and verifiable part of a project, such as a
web app, game runtime, render pipeline, data set, or public service.
_Avoid_: component when the unit of ownership and verification is meant.

**Module**: an implementation behind a small interface that hides complexity
and concentrates change.
_Avoid_: layer, component, or service when no interface is intended.

**Interface**: the complete knowledge a caller needs: inputs, outputs,
invariants, ordering, configuration, failure modes, and performance promises.
_Avoid_: signature when only the type-level surface is meant.

**Seam**: the location where an interface can be changed or an adapter chosen.
_Avoid_: boundary when the location of substitution is meant.

**Source of truth**: the one authoritative home for a changing fact; code or
configuration may own executable truth, while a document may own rationale.
_Avoid_: source, reference, or documentation without naming the owner.

**Quality oracle**: the independent, observable test or review that decides
whether a surface meets its declared bar.
_Avoid_: “looks good”, “works”, or “perfect” without an oracle.

**Regression record**: a durable test or incident artifact that demonstrates a
failure and prevents its return.
_Avoid_: log entry, screenshot, or issue without reproducible evidence.

**Write-ahead record**: the issue-backed intent, scope, and acceptance boundary
written before a change and reconciled with evidence afterward.
_Avoid_: permanent agent event log or duplicate task document.

**Handover**: a focused continuation record for a fresh actor, containing only
state and evidence that cannot be reconstructed from committed artifacts.
_Avoid_: full conversation transcript.

**Launch gate**: an external or operational condition that blocks a release
until named evidence exists.
_Avoid_: TODO, best effort, or “ready”.

**Skill**: a reviewed, versioned instruction package with a clear capability,
provenance, and safe invocation contract.
_Avoid_: prompt dump, untrusted script, or popular add-on.

**Binding**: a document's `<!-- covers: -->` declaration of the paths whose
behavior it explains; it makes the document checkable against the code.
_Avoid_: "related docs" or a manual cross-reference list.

**Adapter**: a generated, content-free host file (for example under `.claude/`)
that redirects a specific agent host to the canonical `.agents/` source.
_Avoid_: copying skill or role text into a host directory.

**Role**: a host-neutral subagent definition with an access boundary, a model
tier, and a fixed report format, used by the orchestrator for bounded work.
_Avoid_: persona or ad-hoc prompt.

## checkGPT domain terms

**Intended Architecture**: the module boundaries and dependency constraints
implied by folder hierarchy, layer conventions (`web`, `service`, `repository`,
`domain`, `client`, `shared`), and existing `ArchUnit` rules. In code it is an
`IntendedArchitecture` (`engine/intended/`): rules plus an intended graph in the
shape of the actual one, mapped onto the actual modules (`resolved_module_graph`),
checked against it per file edge by `compare_architectures`.

**Intended-architecture provider**: an `IntendedSource` that reads one kind of
declaration (ArchUnit tests, the layer convention, Biome/ESLint/dependency-cruiser/Nx
boundaries, workspace package dependencies, import-linter and Tach contracts,
PyTestArch / pytest-archon tests, ruff / flake8 / pylint banned imports, uv and poetry workspaces,
CMake targets, Bazel visibility, Go `internal/` packages, Markdown docs) into language-neutral
`IntendedRule`s with selectors (layer, package, path glob or regex, module). Rules from docs are not enforced: they shape the
intended graph but never flag an edge. _Avoid_: rule parser, when the rules are not read from a file.

**Language plugin**: everything the engine knows about one language (file
extensions, exclusions, modules and layers, parsing, import resolution) behind
`LanguageSupport` in `engine/languages/`. Java, TypeScript/JavaScript, Python
(`python.py`) and C/C++ (`cfamily.py`) have dedicated plugins; further languages share one tree-sitter plugin driven by a
`LanguageSpec`. _Avoid_: adding `if language == ...` branches outside a plugin.

**Intended-architecture metric**: an `IntendedMetric` that writes a named number
onto intended-graph edges or nodes after all providers ran; it may read the
actual graph.

**Actual Architecture**: the real directed dependency graph resolved from AST
imports combined with Git co-change coupling and selective semantic embeddings.

**Deterministic Spine**: Stages 1–5 of `engine/` (filtering, AST parsing,
dependency graph, Tarjan cycles, intended-architecture comparison, Git forensics,
DuckDB storage, and `Score = Severity × Reach × Churn` ranking) that execute
with zero LLM calls and emit a reproducible SHA-256 `determinism_hash`.

**Reach (Fan-In)**: the number of files or modules that depend on a node;
amplifies blast radius in `Score = Severity × Reach × Churn`.

**LCOM (Lack of Cohesion of Methods)**: deterministic Henderson-Sellers
cohesion metric normalized to `[0.0, 1.0]` computed from AST field accesses per
method inside a class.

**Tarjan SCC (Circular Dependency)**: a strongly connected component of size
`>= 2` in the file or module dependency graph detected via Tarjan's algorithm.

**Change Coupling (Co-Change)**: two files frequently modified in the same Git
commits (`shared_commits >= 3`, focused commits) despite having zero direct
import edge between them.

**Gatekeeper**: the DuckDB filter (`loc > 300 AND fan_in > 5 AND lcom > 0.7`)
that restricts Phase 3 method embeddings to high-risk, low-cohesion classes
instead of embedding an entire repository.

**Snapshot Diff**: a deterministic comparison between a historical Git baseline
(such as `2025-02-28`, run in a detached temporary `git worktree`) and `HEAD`,
classifying architectural drift into **Healthy Evolution**, **AI-Induced Decay**,
or **Mixed**.

**Studio**: checkGPT Studio (`studio/`), the primary UI: a local server and page
that analyse a repository with the engine and explain the results. It replaces
the deprecated `web/` app (#62).

**Static Output Contract**: the pair of static files (`report.json` +
`code_snippets.json`) under `web/public/data/<repo>/`, projected from the
engine's native contract (`engine/core/models.py`) by `engine/export/ui_export.py` into the
web types (`web/src/types.ts`) so the deprecated `web/` UI needs zero live backend at demo time.

## Resolution rule

When a term is ambiguous, choose one canonical word here and link the old term
to it in the relevant design note. Do not make two words carry the same concept.
