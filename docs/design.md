# Visual direction and UX design

<!-- index: design | Visual direction, design tokens, and UX principles for checkgtp | Designing, modifying, or reviewing any UI surface. -->
<!-- covers: web/src/styles.css web/src/atlas.css web/src/components/** web/src/pages/** design_ideas/** -->

The checkgtp Atlas answers what a developer wants to know about a repository:
where a feature lives in the frontend and the backend, how those parts talk to
each other, where it burns, and what changed since an earlier commit.

## Atlas start view: Layers

The start view follows the owner's sketch
([Layered overview.pdf](../design_ideas/Layered%20overview.pdf)). The header holds
the repository name, one stats line and the overall health score with its delta
against the baseline (no export button). A toolbar offers `Layers | Graph`,
`Group by: Domain | Zone`, `Findings only` and a legend (data flow, selected,
the findings badge with its count for one finding and for two or more).

Layers shows one column per zone in the order Frontend, Business logic, API,
Data & infra. A column header names the zone with modules, LOC and findings;
Data & infra starts collapsed ("Click header to expand") and any header
toggles its column. Modules are compact rows: name, health dot and score, LOC, a
thin LOC bar and a findings badge (triangle plus count, amber for one, red for two
or more, so it never relies on colour alone). Group by Domain (the default)
puts modules that share a name across open zones into one row under "Shared
domains", with a straight arrow between neighbouring counterparts that have an
import or HTTP link; the rest follow per zone ("Frontend only", ...) and a "Long tail"
holds the "+N smaller" node. Without shared names (cal.com, Keycloak) and with Group
by Zone the columns are plain lists sorted by LOC.

**Edge rule against clutter:** by default the view draws only the counterpart
arrows and at most three thin arrows between column headers (the strongest zone
pairs; non-neighbours bow over the columns between). Links between domains appear
only for the selected domain and only after "Show cross-domain links on map".

A click on a row selects its domain and opens the **Selected domain** panel on the
right: a sentence generated from the edges ("Present in 2 zones. Data flows from
the frontend module into its business logic counterpart over HTTP."), one mini card
per zone (LOC, score, findings; a click opens that module), the data flow between
the counterparts with call and import counts, the number of cross-domain links
with the toggle, the first two findings (title, zone and category, "Show all n")
and "Open in dependency graph", which zooms into the module. Escape clears the
selection. On a phone (390 px) one zone is shown at a time through zone tabs, the
panel is a bottom sheet and nothing scrolls sideways.

## Atlas Graph tab

The Graph tab is the zone map. Up to four zone cards (Frontend, API, Business
logic, Data & infra) show module count, LOC and findings; aggregated arrows show the
data flow between them. Imports are single lines with a filled arrowhead and
log-scaled width; HTTP calls are double lines with an open chevron and a label such
as "HTTP · 214 calls", so the two read apart without colour. Edge labels never
overlap. The footnote says the arrows are static imports and detected HTTP calls,
not runtime traffic.

A click on a zone card expands it in place into its modules. Focus follows the
click or Enter into the expanded zone, and the zone header grows with its summary
text so modules never start under it. Other zones stay cards, and several zones can
be open at once. **Collapsed, only the arrows between zones are drawn. Open, module
arrows appear for the hovered, focused or selected module only, and cycle arrows
for the selected one.** An arrow ends at a module when its zone is open and at the
zone card otherwise; HTTP arrows follow the `source_zone` / `target_zone` of the
call. Cycle and layer-break styling appears between two modules.

Going deeper is a graphical zoom, never a list. Each level is a layer of the same
stage:

| Level | What it shows |
|---|---|
| Start | Layers, or on the Graph tab zone cards / modules inside the open zones. |
| Module | A header summary ("Called by: web:programming (214 HTTP) · course (51) · +3", "Calls: ...") whose top three entries zoom to the neighbour and "+N" expands the rest; files grouped by sub-directory into titled cluster frames; one arrow per pair of clusters, and file-to-file arrows only for the hovered, focused or selected file; file nodes sized by LOC showing name, LOC, a findings badge and a hotspot tag from score 70; a "+N more files" node for files not shipped in the bundle. With more than eight clusters only cluster nodes show first. The inspector lists health, LOC, files, finding titles and the top five key files. |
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

## Findings and Evolution

Findings is a ranked list: each row shows the rank, the category tag, the title,
the impact score and an arrow to the case file. There is no summary box, no
explanatory paragraph and no fact line under a title.

Evolution compares the current snapshot with a chosen earlier commit. A header
with two cards: "Current" (short sha, date, health; fixed) and "Compare with" (the
baseline of the bundle plus about eight quarterly commits from the local analysis
server). The baseline is shown at once from the bundle; any other commit is
analysed live (status "Analysing… 1:12", 30 s to 3 min) and cached by the server.
Without the server (static deployment) only the baseline is offered, with the
notice "Start `python -m engine.serve` to compare other commits." Once both sides
are ready a few headline numbers lead: overall health A → B with the change, new
cycles, emerging hotspots, new boundary violations and the verdict label ("—"
where the data has no number). Collapsed sections open on a click: Health scores,
Cycles, Hotspots, Boundary violations, Healthy refactors, AI assistance. The chosen
commit lives in the URL (`#/<repo>/evolution?base=<sha>`).

## Sketches

The layered overview is the owner's own sketch,
[Layered overview.pdf](../design_ideas/Layered%20overview.pdf). The
[dark sketch](../design_ideas/architecture_graph_inspector.html) inspired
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
| Zones | Frontend in amber, API in violet, Business logic in blue, Data & infra in green |
| Dependencies | Directed import arrows, width scaled to import count; HTTP calls as double lines with an open chevron (`EdgeLayer`) |
| Findings | Long dashes for cycles, dash-dot for rule breaks, dots for co-change; warning markers and textual labels accompany color |
| Type | Geist for the Atlas interface, Geist Mono for code and metrics, Instrument Serif for the editorial views |

The before-state of the overloaded start view is kept as evidence in
[`product/before/`](./product/ui-reviews.md#before-state-evidence).

Source highlights identify a cited range or selected definition. Finding panels
show measured facts, diagnosis and a suggested fix. Column headers, domain rows, zone cards, module, file and
cluster nodes and symbol blocks are native buttons. Reduced motion and color
contrast are checked in the browser suite.
