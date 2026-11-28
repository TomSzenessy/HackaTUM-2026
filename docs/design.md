# Visual direction and UX design

<!-- index: design | Visual direction, design tokens, and UX principles for checkGPT | Designing, modifying, or reviewing any UI surface. -->
<!-- covers: web/src/styles.css web/src/components/** web/src/pages/** -->

## Aesthetic direction

**Swiss editorial technical archive.** checkGPT reads like a technical journal,
not a SaaS dashboard: warm paper, ink, one vermilion signal colour, an
instrument-serif display face, and Geist / Geist Mono for data. Flat panels,
hairline rules, no gradients, no glow, no card soup. The full four-round
designer/critic loop that produced this direction (originally named "Strata")
lives in [`web/DESIGN.md`](../web/DESIGN.md).

Non-negotiables:

1. Understand the system in 60 seconds (verdict headline, health instrument, layered plate).
2. Finding → map → exact source with zero friction (case file puts the cited line next to the claim).
3. Progressive disclosure: deterministic facts first, judge diagnosis second, fix third.

## Design tokens

Defined once as CSS custom properties at the top of `web/src/styles.css`.

| Role | Value | Usage |
|---|---|---|
| Paper | `#F2EFE7` · raised `#F8F5EE` · deep `#E4DED1` | Page, panels, plates |
| Ink | `#141510` · muted `#5F5B51` · faint `#656058` (AA 4.5:1 on every paper surface; accent text uses `--accent-deep`) | Text hierarchy |
| Signal | vermilion `#E6532D` | Cycles, layer breaks, critical severity |
| Healthy | moss `#335D46` | Improvements, healthy scores |
| Hidden coupling | cobalt `#4267C7` | Git co-change edges |
| Caution | amber `#A97319` | High severity, warnings |
| Type | Instrument Serif (display), Geist Sans (interface), Geist Mono (evidence) | |

Corners 2–4 px; hover is quiet; numbers are tabular.

## Architecture map

Four horizontal bands, top to bottom: surface (frontend) → interface
(controller) → domain (service) → data (repository). Normal imports recede;
cycles are vermilion dashes, layer breaks solid vermilion, co-change cobalt
dots. The engine caps the plate at 28 modules and folds the rest into one
"+N smaller" node per band so the plate stays legible on 300k+ LOC systems.

## Accessibility

Nodes and findings are keyboard focusable, the map honours
`prefers-reduced-motion`, and text tokens target WCAG AA contrast on paper.
