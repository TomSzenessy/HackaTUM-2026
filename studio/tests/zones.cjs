/* Map zones (#41): first view, keyboard, at most two open zones, address/reload/back, unknown zone,
   reduced motion. Run against Studio with an analysis that has at least three zones:
   node studio/tests/zones.cjs <studio-url> [slug] */
const assert = require("node:assert/strict");
const { chromium } = require("../../web/node_modules/playwright");

const [url, slugArg] = process.argv.slice(2);
assert(url, "usage: node studio/tests/zones.cjs <studio-url> [slug]");

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  for (const reducedMotion of ["no-preference", "reduce"]) {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, reducedMotion });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(url, { waitUntil: "networkidle" });
    const slug = slugArg || (await page.evaluate(() => CG.state.index.repos[0].slug));
    const go = async (hash) => { await page.evaluate((h) => { location.hash = h; }, hash); await page.waitForTimeout(900); };
    const toggles = () => page.$$eval(".zone-toggle", (els) => els.map((b) => ({ name: b.querySelector(".wrap").textContent, open: b.getAttribute("aria-pressed") === "true" })));

    await go(`#/${slug}/map`);
    const zones = await toggles();
    assert(zones.length >= 3 && zones.length <= 4, `the map opens on 3-4 zones: ${zones.map((z) => z.name)}`);
    assert(zones.every((z) => !z.open), "no zone is open at first");
    assert.equal(await page.$eval(".segment [aria-pressed=true]", (b) => b.textContent).catch(() => ""), "Zones", "the Zones layout is chosen");

    /* keyboard: Enter opens a zone and focus moves into its module list */
    await page.focus(".zone-toggle");
    await page.keyboard.press("Enter");
    await page.waitForTimeout(700);
    const focused = await page.evaluate(() => document.activeElement?.closest(".zone-modules") !== null);
    assert(focused, "focus is inside the opened zone's modules, not on BODY");
    assert.match(await page.evaluate(() => decodeURIComponent(location.hash)), /map\/zone:/, "the address names the open zone");

    /* at most two zones open: the third replaces the oldest */
    const buttons = await page.$$(".zone-toggle");
    await buttons[1].click(); await page.waitForTimeout(600);
    await (await page.$$(".zone-toggle"))[2].click(); await page.waitForTimeout(600);
    const open = (await toggles()).filter((z) => z.open).map((z) => z.name);
    assert.equal(open.length, 2, `two zones open: ${open}`);

    /* reload and back restore the zones */
    const hash = await page.evaluate(() => location.hash);
    await page.reload({ waitUntil: "networkidle" }); await page.waitForTimeout(900);
    assert.deepEqual((await toggles()).filter((z) => z.open).map((z) => z.name), open, "reload keeps the open zones");
    await page.goBack(); await page.waitForTimeout(900);
    assert.notEqual(await page.evaluate(() => location.hash), hash, "back goes to the previous zone state");

    /* unknown zone: a notice, all zones shown */
    await go(`#/${slug}/map/${encodeURIComponent("zone:Nowhere")}`);
    const notice = await page.$eval(".note-line[role=status]", (p) => p.textContent).catch(() => null);
    assert(notice && notice.includes("Nowhere"), "an unknown zone is explained");
    assert((await toggles()).every((z) => !z.open), "and no zone is open");
    await page.close();
  }
  await browser.close();
  assert.deepEqual(errors, [], errors.join("\n"));
  console.log("ok   zones: first view, keyboard focus, two open, reload/back, unknown zone, reduced motion");
})().catch((e) => { console.error(e.message); process.exit(1); });
