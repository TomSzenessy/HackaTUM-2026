/* Accessibility check for Studio (#72), run against Studio with at least one completed analysis:
   node studio/tests/a11y.cjs <studio-url> [slug]
   1. Text contrast: every visible button, chip and muted label, light and dark, is >= 4.5:1.
   2. Every SVG mark that reacts to a click has role=button, a name, is focusable and answers Enter and Space.
   3. No page puts more than MAX_TAB_STOPS elements into the Tab order.
   4. Quick find moves with the arrow keys; both dialogs close on a click on the backdrop. */
const assert = require("node:assert/strict");
const { chromium } = require("../../web/node_modules/playwright");

const [url, slugArg] = process.argv.slice(2);
assert(url, "usage: node studio/tests/a11y.cjs <studio-url> [slug]");
const MAX_TAB_STOPS = 200;
const MIN_CONTRAST = 4.5;

/* Runs in the page: every visible text-bearing control with its resolved colours and ratio. */
function scanContrast(selector) {
  const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const rgba = (css) => {   // any CSS colour (including color-mix output) to [r, g, b, a]
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = "#000"; canvas.fillStyle = css;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, bottom) => {
    const a = top[3] + bottom[3] * (1 - top[3]);
    return [0, 1, 2].map((k) => (top[k] * top[3] + bottom[k] * bottom[3] * (1 - top[3])) / (a || 1)).concat(a);
  };
  const lum = ([r, g, b]) => [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((s, v, k) => s + v * [0.2126, 0.7152, 0.0722][k], 0);
  const backdrop = (el) => {
    let colour = [0, 0, 0, 0];
    for (let n = el; n; n = n.parentElement) {
      colour = over(colour, rgba(getComputedStyle(n).backgroundColor));
      if (colour[3] >= 0.999) return colour;
    }
    return over(colour, rgba(getComputedStyle(document.body).backgroundColor));
  };
  const opacity = (el) => { let o = 1; for (let n = el; n; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); return o; };
  const out = [];
  for (const el of document.querySelectorAll(selector)) {
    const text = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim()).map((n) => n.textContent.trim()).join(" ");
    const box = el.getBoundingClientRect();
    if (!text || !box.width || !box.height || el.closest("[hidden]") || el.disabled) continue;
    const bg = backdrop(el);
    const fg = rgba(getComputedStyle(el).color);
    fg[3] *= opacity(el);
    const flat = over(fg, bg);
    const [l1, l2] = [lum(flat), lum(bg)].sort((a, b) => b - a);
    out.push({ what: `${el.tagName.toLowerCase()}.${[...el.classList].join(".")} "${text.slice(0, 24)}"`, ratio: (l1 + 0.05) / (l2 + 0.05) });
  }
  return out;
}
const SELECTORS = ".btn, .chip, .muted, .small, .fact span, .fact small, nav.tabs a, button, th, .rank, .steps li, .legend, .empty, .code header, .code footer";

/* Pseudo-element badge: numbered steps. */
function stepBadges() {
  const li = document.querySelector(".steps li");
  if (!li) return [];
  const s = getComputedStyle(li, "::before");
  return [{ fg: s.color, bg: s.backgroundColor }];
}

(async () => {
  const browser = await chromium.launch();
  const failures = [];
  const note = (msg) => failures.push(msg);
  for (const scheme of ["light", "dark"]) {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, colorScheme: scheme });
    await page.goto(url, { waitUntil: "networkidle" });
    const slug = slugArg || (await page.evaluate(() => CG.state.index.repos[0]?.slug));
    assert(slug, "no analysed repository in data/index.json");
    const criteria = await page.evaluate(() => CG.state.index.criteria.map((c) => `c/${c.key}`));
    const routes = [...criteria, "overview", "fix", "files", "map", "similar", "history", "pipeline", "new"];
    await page.evaluate((id) => CG.setTheme?.(id), scheme);
    let worst = 99;
    for (const route of routes) {
      await page.evaluate((hash) => { location.hash = hash; }, `#/${slug}/${route}`);
      await page.waitForTimeout(600);
      for (const r of await page.evaluate(scanContrast, SELECTORS)) {
        worst = Math.min(worst, r.ratio);
        if (r.ratio < MIN_CONTRAST) note(`[${scheme}] ${route}: contrast ${r.ratio.toFixed(2)}:1 for ${r.what}`);
      }
      // Tab order stays small.
      const stops = await page.evaluate(() => [...document.querySelectorAll("a[href], button, input, select, textarea, summary, [tabindex]")]
        .filter((el) => el.tabIndex >= 0 && !el.disabled && el.getClientRects().length && !el.closest("[hidden], dialog:not([open])")).length);
      if (stops > MAX_TAB_STOPS) note(`[${scheme}] ${route}: ${stops} Tab stops (max ${MAX_TAB_STOPS})`);
      // SVG marks that react to a click.
      if (scheme === "light") {
        const svgProblems = await page.evaluate(() => {
          const problems = [];
          const marks = [...document.querySelectorAll("svg .clickable, svg [role=button]")];
          for (const el of marks) {
            if (el.getAttribute("role") !== "button") problems.push(`${el.tagName} without role=button`);
            if (!el.getAttribute("aria-label") && !el.textContent.trim()) problems.push(`${el.tagName} without a name`);
            if (!el.hasAttribute("tabindex")) problems.push(`${el.tagName} not focusable`);
          }
          return [...new Set(problems)].map((p) => `${p} (${marks.length} marks)`);
        });
        for (const p of svgProblems) note(`${route}: ${p}`);
        for (const key of ["Enter", " "]) {
          const mark = await page.$("svg .clickable, svg [role=button]");
          if (mark) {
            const hits = await mark.evaluate(async (el, k) => {
              let n = 0;
              const count = () => { n++; };
              el.addEventListener("click", count);
              el.focus();
              const focused = document.activeElement === el || el.matches(":focus");
              el.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
              el.removeEventListener("click", count);
              return focused ? n : -1;
            }, key);
            if (hits !== 1) note(`${route}: SVG mark ${hits < 0 ? "cannot take focus" : `ignores ${key === " " ? "Space" : key}`}`);
          }
          await page.evaluate((hash) => { location.hash = hash; }, `#/${slug}/${route}`);   // activation may navigate away
          await page.waitForTimeout(250);
        }
      }
    }
    // Numbered step badges.
    await page.evaluate((hash) => { location.hash = hash; }, `#/${slug}/fix`);
    await page.waitForTimeout(500);
    for (const b of await page.evaluate(stepBadges)) {
      const ratio = await page.evaluate(([fg, bg]) => {
        const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
        const lum = (css) => { c.clearRect(0, 0, 1, 1); c.fillStyle = css; c.fillRect(0, 0, 1, 1); const d = c.getImageData(0, 0, 1, 1).data;
          return [...d].slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((s, v, k) => s + v * [0.2126, 0.7152, 0.0722][k], 0); };
        const [hi, lo] = [lum(fg), lum(bg)].sort((x, y) => y - x);
        return (hi + 0.05) / (lo + 0.05);
      }, [b.fg, b.bg]);
      worst = Math.min(worst, ratio);
      if (ratio < MIN_CONTRAST) note(`[${scheme}] numbered step badge: contrast ${ratio.toFixed(2)}:1`);
    }
    console.log(`${scheme}: worst text contrast ${worst.toFixed(2)}:1 over ${routes.length} pages`);
    // Dialogs and quick find.
    if (scheme === "light") {
      await page.keyboard.press("Control+k");
      await page.waitForSelector("dialog[open] input");
      await page.keyboard.type("a");
      const before = await page.evaluate(() => document.activeElement?.tagName);
      await page.keyboard.press("ArrowDown");
      const moved = await page.evaluate(() => document.activeElement?.matches("dialog a.item") || document.querySelector("dialog a.item[aria-selected=true], dialog a.item.active") !== null);
      if (!moved) note(`quick find: ArrowDown does not move to a result (focus was on ${before})`);
      await page.mouse.click(5, 5);
      if (await page.$("dialog[open]")) note("quick find does not close on a click on the backdrop");
      await page.evaluate(() => document.querySelector("button.chip.ai")?.click());
      if (await page.$("dialog[open]")) {
        await page.mouse.click(5, 5);
        if (await page.$("dialog[open]")) note("cost dialog does not close on a click on the backdrop");
      }
    }
    await page.close();
  }
  await browser.close();
  console.log(failures.length ? failures.map((f) => `FAIL ${f}`).join("\n") : "ok   no accessibility problems");
  assert.deepEqual(failures, [], `${failures.length} accessibility problem(s)`);
})().catch((e) => { console.error(e.message); process.exit(1); });
