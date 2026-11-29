# UI reviews

<!-- index: launch | Screenshot review history: verdicts, findings, reviewed code digests | judging UI quality or citing review evidence -->

Appended by `make ui-review` (docs/building.md). Screenshots are local in `.agent/reviews/<run>/`; look at each one, record findings, then set the verdict to pass or fix.

## Review 20261128T144809Z

<!-- review: web=06ac589fd0087935 -->

Screenshots in `.agent/reviews/20261128T144809Z/` (local); look at every one:

- web-home-default-phone-light.png
- web-home-default-phone-dark.png
- web-home-default-desktop-light.png
- web-home-default-desktop-dark.png

Findings (screenshot, region, problem, fix):

- Issue #50 Findings capture: the numeric field clipped the first digit of a four-digit commit window. Increase its width and recapture.

Bar: hierarchy, spacing rhythm, type scale, and contrast hold up next to the references; every
state looks designed; touch targets at least 44 pt; nothing clipped at phone width; light and dark
both intentional.

Verdict: fix

## Review 20261128T144841Z

<!-- review: web=4c1275b7db76395e -->

Screenshots in `.agent/reviews/20261128T144841Z/` (local); look at every one:

- web-home-default-phone-light.png
- web-home-default-phone-dark.png
- web-home-default-desktop-light.png
- web-home-default-desktop-dark.png

Findings (screenshot, region, problem, fix):

- Overview renders at both declared sizes and color preferences. The app uses its existing palette.
- Issue #50 Findings: reviewed the open panel on 1440 × 900 and 390 × 844 in Chrome. The field shows all four digits, evidence wraps, and the window changes from zero candidates at one commit to five at 1,800 commits. Verified links and the unavailable state for a legacy export.

Bar: hierarchy, spacing rhythm, type scale, and contrast hold up next to the references; every
state looks designed; touch targets at least 44 pt; nothing clipped at phone width; light and dark
both intentional.

Verdict: pass

## Review 20261128T145105Z

<!-- review: web=d02e375d3f2d2375 -->

Screenshots in `.agent/reviews/20261128T145105Z/` (local); look at every one:

- web-home-default-phone-light.png
- web-home-default-phone-dark.png
- web-home-default-desktop-light.png
- web-home-default-desktop-dark.png

Findings (screenshot, region, problem, fix):

- Overview renders at both declared sizes and color preferences with the existing palette.
- Issue #50 Findings: desktop and phone Chrome runs verified lazy loading, the complete four-digit input, five candidate files at 1,800 commits, linked evidence, and legacy bundles. The revised evidence label fits without clipping.

Bar: hierarchy, spacing rhythm, type scale, and contrast hold up next to the references; every
state looks designed; touch targets at least 44 pt; nothing clipped at phone width; light and dark
both intentional.

Verdict: pass

## Review 20261128T202954Z

<!-- review: web=2bd186df649287ab studio=c15c7e67f7458f7d -->

Screenshots in `.agent/reviews/20261128T202954Z/` (local); look at every one:

- web-home-default-phone-light.png
- web-home-default-phone-dark.png
- web-home-default-desktop-light.png
- web-home-default-desktop-dark.png
- studio-home-default-phone-light.png
- studio-home-default-phone-dark.png
- studio-home-default-desktop-light.png
- studio-home-default-desktop-dark.png

Findings (screenshot, region, problem, fix):

- Studio: reviewed the fresh offline analysis of the integrated repository at 390 px and 1440 px in both themes. The score, findings, and evidence cards remain legible. On phones, the navigation strip scrolls to reveal History.
- Legacy web: reviewed the bundled Artemis snapshot at both widths and both color preferences. The surface keeps its existing single theme. At phone width, the overview map scrolls horizontally and some module labels are shortened. The full Atlas remains reachable.
- Certificate (#95): reviewed `#/<repo>/certificate` on an offline analysis of this repository at 1366 × 900 (light and dark) and 390 × 844. The sheet keeps its paper colours in both themes, the seal clears the header rule, unmeasured checks read “Not measured · left out of the score”, overall and group scores equal the Overview's, the page does not scroll sideways on a phone, and print produces one A4-landscape PDF page. On a phone the sheet is small; the downloads carry the full size. Edge cases rendered in Chromium with no text past the page edge or under the seal (getBBox): Not certified, a 60-character name, one measured check, a 49.6 score and hostile text.
Bar: hierarchy, spacing rhythm, type scale, and contrast hold up next to the references; every
state looks designed; touch targets at least 44 pt; nothing clipped at phone width; light and dark
both intentional.

Verdict: pass
