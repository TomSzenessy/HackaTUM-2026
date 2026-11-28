# Product research and references

<!-- index: design | Comparable architecture analysis tools, design references, and checkGPT positioning | Scoping features or evaluating architectural visualization trade-offs. -->
<!-- covers: docs/product/features.csv -->

## Target benchmark & reference sources

1. **ls1intum/Artemis (Primary Target 300k+ LOC Monorepo)** —
   https://github.com/ls1intum/Artemis
   - Large Spring Boot (Java) + Angular (TypeScript) learning platform with
     explicit modular package boundaries and `ArchUnit` architecture tests.
     Validates the need for aggressive filtering (excluding `i18n`, `liquibase`,
     generated files, and test fixtures) and intended-vs-actual comparison.
2. **ArchUnit (Intended Architecture Rules for Java)** —
   https://www.archunit.org/
   - Industry standard for encoding intended package and layering constraints in
     Java tests (`noClasses().that().resideInAPackage(...)`). checkGPT parses
     existing ArchUnit rules directly to surface intended-vs-actual violations
     in the dependency graph.
3. **CodeScene (Behavioral Code Analysis & Change Coupling)** —
   https://codescene.com/
   - Pioneered combining structural complexity with Git churn and temporal
     change coupling ("hotspots" = complexity × churn). Users often note that
     raw hotspot lists still require manual inspection to explain *why* two
     files couple—checkGPT pairs deterministic facts with a bounded
     `temperature=0` LLM Judge on only the Top 10 findings.
4. **SonarQube (Static Analysis Baseline)** —
   https://www.sonarsource.com/products/sonarqube/
   - Broadly adopted static analyzer, frequently criticized on 300k+ LOC repos
     for generating thousands of unprioritized warnings ("warning fatigue")
     without system-level architectural storytelling or click-through graph
     traceability.
5. **Cytoscape.js (Graph Visualization Engine)** — considered for the former `web/` UI (since removed);
   checkGPT Studio (the shipped UI, #62) draws its maps with d3 on SVG and canvas instead —
   https://js.cytoscape.org/
   - Battle-tested directed graph rendering library supporting deterministic
     preset layered layouts, class-based dim/highlight transitions, and smooth
     subgraph camera fitting for large software dependency graphs.

## checkGPT positioning angle

| Gap in existing tools | checkGPT solution |
|---|---|
| 500-warning linter dumps with no prioritization | Ruthless deterministic ranking via `Score = Severity × Reach (Fan-In) × Churn` showing only Top 5–10 findings |
| Hallucinated LLM architecture reviews over raw code | 100% deterministic Stages 1–5 with SHA-256 `determinism_hash`; LLM receives ONLY Top 10 facts + exact line slices |
| Disconnected graphs and source files | One-click traceability from finding → highlighted files on the Studio map → whole file with the finding's lines marked |
| Heavy live server setup for demos | Offline DuckDB engine exporting static `report.json` + `code_snippets.json` with zero live backend at demo time |
| No visibility into post-AI architectural drift | Built-in Pre- vs. Post-March 2025 Snapshot Diff classifying **Healthy Evolution** vs. **AI-Induced Decay** |
