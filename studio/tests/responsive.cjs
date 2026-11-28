/* Run against Studio with at least one completed analysis. See studio/README.md. */
const assert = require("node:assert/strict");
const { mkdirSync } = require("node:fs");
const { join } = require("node:path");
const { chromium } = require("../../web/node_modules/playwright");

const [url, screenshots] = process.argv.slice(2);
assert(url && screenshots, "usage: node studio/tests/responsive.cjs <studio-url> <screenshot-dir>");
mkdirSync(screenshots, { recursive: true });

async function layout(page, width) {
  const problems = await page.evaluate((viewportWidth) => {
    const problems = [];
    if (document.documentElement.scrollWidth > viewportWidth) problems.push("page scrolls horizontally");
    for (const group of document.querySelectorAll(".bar-row, .grid2, .grid3, .split, .deps, .mapwrap")) {
      const widgets = group.matches(".mapwrap") ? group.parentElement.querySelectorAll(".overlay") : group.children;
      const boxes = [...widgets]
        .filter((child) => !child.matches("canvas, .wires"))
        .map((child) => child.getBoundingClientRect())
        .filter((box) => box.width && box.height);
      for (const [i, a] of boxes.entries()) {
        if (boxes.slice(i + 1).some((b) =>
          Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
          Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1)) {
          problems.push(`overlapping elements in ${group.className}`);
          break;
        }
      }
    }
    for (const label of document.querySelectorAll(".node b, .node small")) {
      if (getComputedStyle(label).visibility === "visible" && label.scrollWidth > label.clientWidth) {
        problems.push(`clipped dependency label: ${label.textContent}`);
      }
    }
    for (const label of document.querySelectorAll(".responsive svg text")) {
      const bounds = label.ownerSVGElement.getBoundingClientRect();
      const box = label.getBoundingClientRect();
      if (box.left < bounds.left - 1 || box.right > bounds.right + 1 ||
          box.top < bounds.top - 1 || box.bottom > bounds.bottom + 1) {
        problems.push(`clipped SVG label: ${label.textContent}`);
      }
    }
    return problems;
  }, width);
  assert.deepEqual(problems, [], `${width}px ${page.url()}: ${problems.join(", ")}`);
}

async function run() {
  const browser = await chromium.launch();
  try {
    for (const width of [375, 768, 1024, 1360]) {
      for (const colorScheme of ["light", "dark"]) {
        const mobile = width === 375;
        const page = await browser.newPage({
          viewport: { width, height: 850 }, colorScheme, hasTouch: mobile, isMobile: mobile,
          reducedMotion: "reduce",
        });
        const errors = [];
        page.on("pageerror", (err) => errors.push(err.message));
        if (process.env.STUDIO_D3_FILE) {
          await page.route("https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js",
            (route) => route.fulfill({ path: process.env.STUDIO_D3_FILE, contentType: "application/javascript" }));
        }
        await page.goto(url);
        await page.waitForFunction(() => CG.state.repo && document.querySelector("main h1"));
        const routes = await page.evaluate(() => {
          const repo = CG.state.repo;
          const longestSource = repo.files.path.reduce((best, path, i) => path.length > repo.files.path[best].length ? i : best, 0);
          return [
            ...["overview", "fix", "files", "similar", "history", "export", "pipeline"].map((route) => CG.href(route)),
            CG.href("c", "cohesion"),
            CG.fileHref(repo.out[longestSource][0]?.[0] ?? longestSource),
            CG.href("map", "file:0"),
          ];
        });
        for (const hash of routes) {
          await page.evaluate((hash) => {
            if (location.hash === hash) return;
            return new Promise((resolve) => {
              const observer = new MutationObserver(() => { observer.disconnect(); resolve(); });
              observer.observe(document.querySelector("main"), { childList: true });
              location.hash = hash;
            });
          }, hash);
          assert.equal(await page.getByText("This view could not be shown").count(), 0);
          await page.evaluate(() => document.fonts.ready.then(() => new Promise((resolve) => {
            requestAnimationFrame(() => requestAnimationFrame(resolve));
          })));
          await layout(page, width);
          if (hash.endsWith("/c/cohesion") || hash.includes("/map/")) {
            const view = hash.includes("/map/") ? "map" : "cohesion";
            await page.screenshot({ path: join(screenshots, `${view}-${width}-${colorScheme}.png`), fullPage: true });
          }
        }

        const legendButtons = page.locator(".mapframe .overlay.left button");
        assert.equal(await legendButtons.count(), await page.evaluate(() => new Set(CG.state.repo.files.mod).size));
        const legend = legendButtons.last();
        await legend.focus();
        await page.keyboard.press("Enter");
        assert.equal(await legend.getAttribute("aria-pressed"), "true");
        assert.equal(await legend.evaluate((button) => document.activeElement === button), true);
        await page.evaluate(() => {
          const module = CG.state.repo.modules.find((row) => row.loc > 0);
          const longName = "a-very-long-parent-folder-that-cannot-fit-in-the-tile/short-name";
          const chart = CG.treemap([{ ...module, name: longName }], () => 70, () => "70%");
          chart.style.width = "220px";
          document.querySelector("main").prepend(chart);
        });
        const mark = page.locator("main > .responsive g.clickable").first();
        const card = page.locator(".hovercard");
        await mark.waitFor();
        assert.equal(await mark.locator("text").count(), 0, "an oversized label must be omitted in full");
        const original = page.url();
        if (mobile) {
          await mark.tap();
          assert.equal(page.url(), original, "the first tap is for the full label");
          await card.waitFor({ state: "visible" });
        } else {
          await mark.evaluate((element) => element.scrollIntoView({ block: "center" }));
          await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
          await page.mouse.move(0, 0);
          await mark.hover();
          await card.waitFor({ state: "visible" });
          await page.mouse.move(0, 0);
          await card.waitFor({ state: "hidden" });
          // Move from the preceding control with Tab, as a keyboard user would.
          await page.locator("header .btn").focus();
          await page.keyboard.press("Tab");
          await card.waitFor({ state: "visible" });
        }
        assert.match(await card.innerText(), /a-very-long-parent-folder-that-cannot-fit-in-the-tile\/short-name/);
        assert.match(await card.innerText(), /Click to list its files/);
        if (mobile) {
          await mark.tap();
        } else {
          assert.equal(await mark.getAttribute("aria-describedby"), "graph-hovercard");
          await page.keyboard.press("Escape");
          await card.waitFor({ state: "hidden" });
          await page.keyboard.press("Enter");
        }
        await page.waitForURL(/\/files\/module/);
        assert.deepEqual(errors, []);
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
}

run().catch((error) => { console.error(error); process.exitCode = 1; });
