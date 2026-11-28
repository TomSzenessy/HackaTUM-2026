/* Code navigation (#37): breadcrumb, symbol deep links, browser back, unknown symbols.
   Run against Studio with at least one completed analysis:
   node studio/tests/navigation.cjs <studio-url> [slug] */
const assert = require("node:assert/strict");
const { chromium } = require("../../web/node_modules/playwright");

const [url, slugArg] = process.argv.slice(2);
assert(url, "usage: node studio/tests/navigation.cjs <studio-url> [slug]");

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(url, { waitUntil: "networkidle" });
  const slug = slugArg || (await page.evaluate(() => CG.state.index.repos[0].slug));
  /* a file with at least two symbols whose text this copy can show */
  const target = await page.evaluate(async (s) => {
    const repo = await CG.loadRepo(s), detail = await CG.loadDetail(s);
    for (const [i, list] of detail.symbols.entries()) {
      if (!list || list.length < 2 || (await CG.fileText(repo.files.path[i])) === null) continue;
      return { path: repo.files.path[i], symbols: list.map((x) => x[0]) };
    }
    return {};
  }, slug);
  assert(target.path, "no file with two symbols in this analysis");
  const open = async (hash) => { await page.evaluate((h) => { location.hash = h; }, hash); await page.waitForTimeout(700); };
  const state = () => page.evaluate(() => ({
    crumbs: [...document.querySelectorAll("nav.crumbs > a, nav.crumbs > span:not(.sep)")].map((x) => x.textContent),
    current: document.querySelector("nav.crumbs [aria-current]")?.textContent,
    heading: document.querySelector("h1.path")?.textContent,
    selected: document.querySelector("a.item.jump[aria-current]")?.textContent || null,
    focus: document.querySelectorAll(".k-focus").length,
    notice: document.querySelector(".note-line[role=status]")?.textContent || null,
  }));
  const enc = (path, symbol) => `#/${slug}/code/${encodeURIComponent(symbol ? `${path}:@${symbol}` : path)}`;

  await open(enc(target.path));
  let s = await state();
  assert.equal(s.current, target.path.split("/").pop(), "breadcrumb ends at the file");
  assert(s.crumbs.length >= 3, `breadcrumb has repo, module and file: ${s.crumbs}`);

  const [first, second] = target.symbols;
  await page.click(`a.item.jump[href$="${encodeURIComponent(`${target.path}:@${second}`)}"]`);
  await page.waitForTimeout(700);
  s = await state();
  assert.equal(s.current, second, "breadcrumb ends at the chosen symbol");
  assert(s.selected?.startsWith(second), "the chosen symbol is marked in the list");
  assert(s.focus > 0, "the symbol's lines are highlighted");

  await open(enc(target.path, first));
  assert.equal((await state()).current, first, "a direct link opens the symbol");
  await page.goBack(); await page.waitForTimeout(700);
  assert.equal((await state()).current, second, "browser back returns to the previous symbol");

  await open(enc(target.path, "noSuchSymbol"));
  s = await state();
  assert(s.notice && s.notice.includes("noSuchSymbol"), "an unknown symbol is explained");
  assert.equal(s.current, target.path.split("/").pop(), "and the whole file is shown");

  assert.deepEqual(errors, [], errors.join("\n"));
  await browser.close();
  console.log(`ok   navigation on ${target.path} (${second}, ${first})`);
})().catch((e) => { console.error(e.message); process.exit(1); });
