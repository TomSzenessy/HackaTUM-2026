/* Runtime smoke test for Studio views (#71): every route, including malformed ones, must render
   without uncaught errors, without the error card and without a literal "null" text node.
   Run against Studio with at least one completed analysis:
   node studio/tests/runtime.cjs <studio-url> [slug] */
const assert = require("node:assert/strict");
const { chromium } = require("../../web/node_modules/playwright");

const [url, slugArg] = process.argv.slice(2);
assert(url, "usage: node studio/tests/runtime.cjs <studio-url> [slug]");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(url, { waitUntil: "networkidle" });
  const slug = slugArg || (await page.evaluate(() => CG.state.index.repos[0]?.slug));
  assert(slug, "no analysed repository in data/index.json");
  const meaning = await page.evaluate(() => (CG.state.repo?.files.x || []).some((x) => x !== null));
  const criteria = await page.evaluate(() => CG.state.index.criteria.map((c) => `c/${c.key}`));
  const routes = [
    ...criteria,
    "overview", "fix", "files", "map", "similar", "history", "export",
    "map/file:abc", "map/file:999999", "map/file:-1", "map/finding:nope", "map/layout:nonsense",
    ...(meaning ? [] : ["map/layout:meaning"]),
    "code/does%2Fnot%2Fexist.py", "code/engine%2F__init__.py:L0-5", "code/engine%2F__init__.py:L-3-2",
    "nosuchview", "fix/not-a-finding", "pipeline", "new",
  ];
  const failures = [];
  for (const route of routes) {
    errors.length = 0;
    await page.evaluate((hash) => { location.hash = hash; }, `#/${slug}/${route}`);
    await page.waitForTimeout(700);
    const result = await page.evaluate(() => {
      const main = document.querySelector("main");
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let nulls = 0;
      for (let n = walker.nextNode(); n; n = walker.nextNode()) if (n.textContent.trim() === "null") nulls++;
      return { broken: /This view could not be shown/.test(main.textContent), nulls };
    });
    const problems = [...errors.map((e) => `uncaught: ${e}`)];
    if (result.broken) problems.push("error card shown");
    if (result.nulls) problems.push(`${result.nulls} literal "null" text node(s)`);
    if (problems.length) failures.push(`${route}: ${problems.join("; ")}`);
    console.log(`${problems.length ? "FAIL" : "ok  "} ${route}`);
  }
  await browser.close();
  assert.deepEqual(failures, [], "\n" + failures.join("\n"));
})().catch((e) => { console.error(e.message); process.exit(1); });
