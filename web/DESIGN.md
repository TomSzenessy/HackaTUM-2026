# checkGPT — four-round design loop

(Originally designed as "Strata"; the product is now named checkGPT.)

**Aesthetic direction:** Swiss editorial technical archive. Warm paper, ink, a single vermilion
signal accent, instrument-serif display type, fine monospaced telemetry, hairline rules,
generous negative space, flat surfaces, no gradients or glow.

**The non-negotiables**

1. Understand the system in 60 seconds.
2. Finding → graph → exact source with zero friction.
3. Radical data-ink: progressive disclosure, not a cockpit of competing panels.

---

## Round 1 — the obvious answer, attacked

**Designer.** A three-pane IDE-style shell: module tree on the left, force-directed graph in the
centre, health and findings in a right inspector. Persistent repo switcher, score cards above
the graph, tabs for Findings and Diff.

**Critic score:** Clarity 7.0 · Minimalism 5.5 · Traceability 6.0 · Wow 6.0.

**Five flaws**

1. Three fixed regions are a truce between features, not a hierarchy. The graph gets whatever
   pixels are left and still turns into hair.
2. The score cards, health cards, findings table and repository controls all shout at the same
   volume. Nothing lands in the first three seconds.
3. Finding → graph → code requires chasing panels. The selected code scrolls out of sync with the
   graph and the context disappears.
4. A force graph is unreadable at 20+ modules; the "wow" dies as soon as the demo data is more
   complex than the hero screenshot.
5. It is the layout every architecture tool ships.

---

## Round 2 — one editorial surface

**Designer.** Remove the three-pane shell. Make Overview an editorial page: oversized serif
verdict, a small black health instrument, a calm four-dimension ledger, then one dominant
architecture plate and one dark findings rail. Everything else is a separate, deliberate chapter
opened from the rail. Case files become a print-like two-column dossier: claim and facts on the
left, evidence trace and source on the right.

**Critic score:** Clarity 8.2 · Minimalism 7.6 · Traceability 8.7 · Wow 8.1.

**Attacks**

1. The layered graph is still organised in columns even though the domain has five modules and
   the other layers have one. The centre becomes a tall knot and the canvas is mostly empty.
2. Microtype is treated as a texture rather than information. At a normal 1440 px viewport,
   several labels are too small to survive a tired reviewer.
3. The findings rail and the map fight for attention on the first screen.
4. The evidence module still feels like a generic node-link sketch; the affected files float
   unrelated to their owning module.

---

## Round 3 — strata, not spaghetti

**Designer.** Turn the hierarchy on its side. The map becomes four horizontal geological bands:
surface → interface → domain → data. Five domain modules share one row; single modules occupy a
wide central stratum. Edges leave through distributed ports instead of one knot per card. Normal
imports recede to a whisper; cycles are vermilion dashes; layer breaks are solid vermilion; git
co-change is cobalt dots. The plate reads with one downward gesture and leaves gutters for the
long layer-break route.

The case trace is regrouped by owning module. An affected file is listed *inside* its parent
module, so two files cannot look like two unrelated systems. Cross-module arcs run above the
groups and carry the coupling's type and weight. An internal cycle is a badge, not more hair.

**Critic score:** Clarity 9.3 · Minimalism 9.0 · Traceability 9.5 · Wow 9.2.

**Stress tests**

- 20+ modules: interior layers wrap to a second row only when needed; single-module strata stay
  centred. Edge ports distribute by the other endpoint's position, never by edge id.
- Long file paths: basenames are primary; full paths live in the dossier and code header with
  ellipsis + title fallbacks. The code viewer reveals the cited range automatically.
- Side-by-side diff: the evolution ledger is a two-column editorial spread, stacks at tablet,
  hides empty groups, and uses committed counts rather than invented chart values.
- Long finding titles: serif display type wraps at word boundaries; the impact card is a fixed
  counterweight, not a stretched card.
- Reduced motion: all data entrances become static; no perpetual motion.
- Mobile: the bottom rail replaces the side rail, summaries stack, the map and trace become
  horizontally explorable rather than illegible.

**Remaining issues:** the evidence map still wasted vertical space for single-module findings;
the pass at accessibility left some 6–7 px labels in decorative positions; the verdict hierarchy
needed one more contrast step.

---

## Round 4 — final convergence

**Designer.** Lock the winning system:

1. **One idea per screen.** Overview = 60-second orientation. Atlas = spatial system. Findings =
   editorial index. Case = evidence. Evolution = change.
2. **Three loud elements only:** the serif headline, the ink instrument, the ink findings rail.
   Every other surface is paper and hairlines.
3. **The map is a geological plate, not a graph widget.** Bands, a common downward flow, quiet
   imports, loud exceptions. Hover isolates; click opens a dossier; Esc clears.
4. **Evidence is fused.** A case contains diagnosis, facts, prescription, affected surface, grouped
   trace and cited source in one scroll. The code is dark so the eye lands on the highlighted
   evidence lines.
5. **Progressive honesty.** Determinism hash, spend, runtime and no-sampling statement live in a
   quiet run receipt. Nothing is hidden, but nothing is allowed to compete.
6. **Type is information.** The final pass raised the smallest semantic labels, increased map
   node health values, darkened faint data labels and rebalanced the first fold at 1440×900 so
   the plate and its findings rail close cleanly on screen.

**Final internal design review**
Clarity **9.7** · Minimalism **9.6** · Traceability **9.8** · Wow-factor **9.5** — **9.65 / 10**.

---

## Final UX specification

**Grid & shell.** 76 px ink rail; 64 px translucent paper topbar; 40 px page gutters; 1540 px
maximum content; 12-column mental model. Content enters with a 7 px fade-up. Panels are flat
paper with a 1 px hairline and 3 px radius. The technical plate carries a fine dot matrix and
corner registration marks.

**Overview.** Two-column hero: 8-column editorial statement, 4-column ink health instrument with
oversized Instrument Serif score, delta, 0–100 ruler and verification line. Full-width four-cell
vitals ledger. Below: 9-column strata map + 3.5-column ink findings rail. Then a one-line snapshot
teaser and a quiet provenance strip.

**Type.** Instrument Serif for the verdict, module dossiers and finding titles. Geist Sans for
reading copy and control labels. Geist Mono for categories, telemetry, line numbers and all
numeric evidence. Display 64–72 px / 0.91; section headings 27–42 px; case title 52 px; body
13.5–14.5 px; eyebrows 9.5 px mono caps; semantic map labels never below 8 px.

**Colour.** Paper `#F2EFE7`, raised `#F8F5EE`, ink `#141510`, muted `#716D62`, signal `#E6532D`,
moss `#335D46`, cobalt `#4267C7`, amber `#A97319`. Colour is reserved for judgement: severity,
health, and structural exceptions. No decorative colour.

**Key states.**

- Overview default: map at rest, anomalies visible, top four findings in the ink rail.
- Map hover/focus: unrelated modules recede, connected lines reveal, live readout updates.
- Map selected: selected card inverts to ink, connected edges stay lit, Esc clears.
- Atlas module: right dossier with health, four metrics, ArchUnit seal and key files.
- File lens: ranked file dossiers with hotspot/metre, auto-selected file dossier.
- Case: evidence code auto-scrolls to the first cited line; selected range gets a vermilion wash
  and a left rule; tabs show every evidence file.
- Evolution: classification is a stamp, change is two columns, empty groups collapse.
- Command palette: 674 px paper sheet, blurred page behind, full keyboard loop.

**Ready-to-paste Google Stitch / frontend prompt**

> Design a desktop web app called Strata, an architecture-intelligence review tool for senior
> engineers. Use a Swiss-editorial technical archive aesthetic: warm paper #F2EFE7, near-black
> #141510, one vermilion signal #E6532D, Instrument Serif display type, Geist Sans interface type,
> Geist Mono telemetry. No gradients, no glassmorphism, no generic dashboard cards.
>
> Shell: a 76 px ink vertical rail with a custom three-strata logo mark and four quiet nav items
> (Overview, Atlas, Findings, Evolution), a 64 px paper topbar with a repository switcher, a
> deterministic run receipt and a ⌘K search. Page gutters 40 px, max-width 1540 px, hairline
> rules, 3 px radii.
>
> Overview: an 8/4 hero. Left: mono kicker, a 68 px two-line serif verdict, one 14 px lede. Right:
> a black health instrument showing 82.4, +6.8 delta, a 0–100 ruler, snapshot and verified state.
> Below, a four-column score ledger: Coupling 78.2, Cohesion 84.1, Modularity 88.6, Stability
> 79.0, each with a delta and a hairline gauge. Main row: a 9-column "system map" plate and a
> 3.5-column ink "Findings" rail. The map is four horizontal strata — Surface, Interface, Domain,
> Data — with module cards distributed in each band and thin import lines. Cycles are dashed
> vermilion, layer breaks solid vermilion, hidden git co-change cobalt dotted. Cards show module
> name, health dot + number, LOC, files and 1 px health meter; critical modules get a 2 px
> vermilion cap. Ink rail lists four ranked findings with rank, category, severity, serif title and
> impact. End with a snapshot-diff strip.
>
> Atlas: same system, full plate with a right inspector. Selecting a module reveals its dossier;
> selecting Files unfolds a lens of ranked file dossiers. Case file: oversized serif title,
> two-line model reading with a grounded badge, a paper impact card, deterministic facts, a dark
> prescription card, affected surface list, a grouped evidence trace with arcs between module
> groups, and a dark full-source viewer with the cited lines washed vermilion. Findings: index
> with a giant serif headline, severity strip, and ten full-width ledger rows. Evolution: serif
> verdict headline, dark classification card, score movement rail, and two-column "Tension added /
> Tension released" ledger.
>
> Motion: 200 ms ease, no perpetual animation, quiet entrance of data meters, keyboard focus and
> reduced-motion support. Responsive: rail becomes a bottom dock below 820 px; maps scroll within
> their own frame; no horizontal page overflow.
