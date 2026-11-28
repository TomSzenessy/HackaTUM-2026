# Visual direction and UX design

<!-- index: design | Visual direction, design tokens, and UX principles for checkgtp | Designing, modifying, or reviewing any UI surface. -->
<!-- covers: web/src/styles.css web/src/atlas.css web/src/components/** web/src/pages/** design_ideas/** -->

The checkgtp Atlas puts the architecture graph beside the file or finding
inspector. The high-level graph is the entry point. Selecting a module reveals
its key files and their connections. A file opens its original source, and
the symbol picker jumps to an indexed declaration. The breadcrumb and repository
minimap give readers a way back from every level. On a narrow display the
minimap can collapse, and a selected source or finding appears before the graph.

The [dark sketch](../design_ideas/architecture_graph_inspector.html) inspired
the near-black surfaces and colored layers. The
[light sketch](../design_ideas/architecture_graph_inspector_light.html) inspired
light mode: cool slate surfaces and deeper versions of the same module colors.
The historical editorial design
is recorded in [the web design notes](../web/DESIGN.md).

## Design tokens

`web/src/styles.css` defines light and dark values for the same CSS custom
properties. An explicit preference is kept locally. The system preference
provides the initial value. The source panel uses a stable dark code palette in
both modes.

| Role | Tokens or treatment |
|---|---|
| Canvas and panels | `--paper`, `--paper-raised`, `--paper-soft`, `--paper-deep` |
| Text and dividers | `--ink`, `--muted`, `--line`, `--line-strong` |
| Module bands | UI in amber, API in violet, core in blue, data in green |
| Dependencies | Directed import arrows, width scaled to import count |
| Findings | Long dashes for cycles, dash-dot for rule breaks, dots for co-change; warning markers and textual labels accompany color |
| Type | Geist for the Atlas interface, Geist Mono for code and metrics, Instrument Serif for the editorial views |

Source highlights identify a cited range or selected definition. Finding panels
show measured facts, diagnosis and a suggested fix. Module and file nodes are
native buttons and the symbol picker is a labelled select. The graph scrolls
within its own bounds, including on mobile. Reduced motion and color contrast
are checked in the browser suite.
