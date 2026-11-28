# Visual direction and UX design

<!-- index: design | Visual direction, design tokens, and UX principles for checkgtp | Designing, modifying, or reviewing any UI surface. -->
<!-- covers: web/src/styles.css web/src/atlas.css web/src/components/** web/src/pages/** design_ideas/** -->

The checkgtp Atlas starts coarse. The start view holds a compact header (repository
name, one stats line and the overall health score with its delta against the
baseline), the breadcrumb, the zone map at full width and a one-line footnote
with a mini legend. Up to four zone cards (Frontend, API, Business logic, Data)
show module count, LOC and findings; aggregated arrows show the data flow between
them. Imports are single lines with a filled arrowhead and log-scaled width; HTTP
calls are double lines with an open chevron and a label such as "HTTP · 214 calls",
so the two read apart without colour. The footnote says the arrows are static
imports and detected HTTP calls, not runtime traffic.

A click on a zone card expands it in place into its modules. Other zones stay
cards, and several zones can be open at once. An arrow ends at a module when its
zone is open and at the zone card otherwise; HTTP arrows follow the `source_zone` /
`target_zone` of the call, so a Java feature module that holds REST resources
still draws Frontend to API. Cycle and layer-break styling appears between two
modules.

Going deeper is a graphical zoom, never a list. Each level is a layer of the same
stage:

| Level | What it shows |
|---|---|
| Zones | Zone cards, or modules inside the open zones. |
| Module | Files grouped by sub-directory into titled cluster frames; file nodes sized by LOC with hotspot marks; import arrows; outside links as stubs ("Used by", "Depends on") that zoom to the neighbour; a "+N more files" node for files not shipped in the bundle. With more than eight clusters only cluster nodes show first. |
| Cluster | The files of one cluster, drawn larger. |
| File | A symbol map (classes as frames, methods as blocks whose height follows their line span, in code order) beside the code viewer. A click on a block highlights the definition. Bundles without symbols show the code and a notice. |

The clicked node grows to fill the stage in about 300 ms, the new level fades in
inside it and the parent stays faintly visible behind; closing (breadcrumb, Zoom
out, Escape) plays it backwards. Under `prefers-reduced-motion` the zoom becomes a
cross-fade. The minimap (zones and modules, active module marked) appears from the
module level on and collapses on a phone. The inspector appears only once a module,
file or finding is selected and keeps facts, diagnosis and fix apart. Zone cards
stack vertically on a narrow display.

Arrow keys move focus between nodes of the current level, Enter zooms in or
expands, Escape zooms out or collapses. The zone, module, cluster and symbol
selection lives in the URL, so reload, back and direct links restore it.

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
| Zones | Frontend in amber, API in violet, Business logic in blue, Data in green |
| Dependencies | Directed import arrows, width scaled to import count; HTTP calls as double lines with an open chevron (`EdgeLayer`) |
| Findings | Long dashes for cycles, dash-dot for rule breaks, dots for co-change; warning markers and textual labels accompany color |
| Type | Geist for the Atlas interface, Geist Mono for code and metrics, Instrument Serif for the editorial views |

Source highlights identify a cited range or selected definition. Finding panels
show measured facts, diagnosis and a suggested fix. Zone cards, module, file and
cluster nodes and symbol blocks are native buttons. Reduced motion and color
contrast are checked in the browser suite.
