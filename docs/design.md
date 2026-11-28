# Visual direction and UX design

> The primary UI is now checkGPT Studio (`studio/`, #62); the legacy `web/` UI
> this document's tokens were written for is deprecated until its removal on 2026-12-31.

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

The Findings index opens commit topics in a disclosure. The numeric history
window updates evidence immediately and keeps the same evidence visible while
the user edits an incomplete value. Each candidate shows topic evidence and
direct imports so a reviewer can judge the file's role in context.

## Design tokens

Defined once as CSS custom properties in the `:root` block at the top of
`web/src/styles.css`; this table lists the colour and type tokens with their
real values. The contrast guard is `web/src/lib/contrast.test.ts`.

| Role | Token | Value | Usage |
|---|---|---|---|
| Paper | `--paper` · `--paper-raised` · `--paper-soft` · `--paper-deep` | `#F2EFE7` · `#F8F5EE` · `#ECE7DC` · `#E4DED1` | Page, raised panels, plates, deep wells |
| Ink | `--ink` · `--ink-soft` | `#141510` · `#292A23` | Primary text and dark-on-light emphasis |
| Muted text | `--muted` · `--muted-2` · `--faint` | `#5F5B51` · `#625E55` · `#656058` | Secondary text (AA 4.5:1 on every paper surface) |
| Lines | `--line` · `--line-strong` | `rgba(20,21,16,0.13)` · `rgba(20,21,16,0.26)` | Hairline rules |
| Signal | `--accent` · `--accent-deep` · `--accent-soft` · `--accent-wash` | `#E6532D` · `#AC381A` · `#F1D9CE` · `#F7E8E0` | Cycles, layer breaks, critical severity; accent-coloured text uses `--accent-deep` |
| Healthy | `--moss` · `--moss-light` · `--moss-soft` | `#335D46` · `#9FBF9A` · `#DCE7D8` | Improvements, healthy scores |
| Hidden coupling | `--blue` · `--blue-soft` | `#3B5DB3` · `#DBE2F4` | Git co-change edges |
| Caution | `--amber` (`--aurum` is defined but no rule uses it) | `#825913` (`#D8B26B`) | High severity and warnings |
| Dark panels | `--rail` · `--rail-soft` · `--code-bg` · `--code-bg-2` · `--cream` | `#151610` · `#20211A` · `#171812` · `#11120D` · `#F4F0E7` | Navigation rail, code viewer, text on dark |
| Type | `--font-serif` · `--font-sans` · `--font-mono` | Instrument Serif · Geist Sans · Geist Mono | Display, interface, evidence |
| Geometry | `--radius` · `--rail-w` · `--topbar-h` · `--page-x` · `--ease` · `--ease-in-out` | `3px` · `76px` · `64px` · `40px` · cubic-bezier curves | Corners, rail and top bar sizes, page gutter (responsive overrides in media queries), motion |

Corners are 3 px (`--radius`) with 2–4 px allowed on small controls; hover is quiet;
numbers are tabular.

## Architecture map

Four horizontal bands, top to bottom: surface (frontend) → interface
(controller) → domain (service) → data (repository). Normal imports recede;
cycles are vermilion dashes, layer breaks solid vermilion, co-change cobalt
dots. The engine caps the plate at 28 modules and folds the rest into one
"+N smaller" node per band so the plate stays legible on 300k+ LOC systems.

## Semantic radar

The Overview's "01B / Semantic bottleneck radar" stays inside the archive
language: one raised paper panel, a numbered eyebrow, an Instrument Serif
heading with its second clause in italic `--accent-deep`, and a moss badge for
backend, dimensions, and indexed file/doc counts. Concept pills are native
buttons with `aria-pressed`; twin rows pair two file buttons around an `↔`
separator; weak doc matches use the amber caution pill. In the File X-Ray,
similar-file rows are buttons when the peer is in the shipped graph and plain
text otherwise, so every visible affordance is real. The `⌘K` Files group keeps
the same restraint: basename as label, path and blast radius as description,
hotspot score as the right-aligned hint.

## Accessibility

Nodes and findings are keyboard focusable, the map honours
`prefers-reduced-motion`, and text tokens target WCAG AA contrast on paper.
