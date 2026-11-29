// Renders chosen frames to out/stills/ for review: node scripts/stills.mjs [scale] [frame ...]
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { mkdirSync, rmSync } from "node:fs";
import path from "node:path";
import { browserExecutable } from "./browser.mjs";

const root = path.resolve(import.meta.dirname, "..");
const [scaleArg, ...frameArgs] = process.argv.slice(2);
const scale = Number(scaleArg ?? 0.5);
const frames = frameArgs.length
  ? frameArgs.map(Number)
  : [100, 200, 270, 360, 470, 640, 800, 900, 1050, 1115, 1290, 1360, 1480, 1670, 1850, 1990, 2110, 2260, 2360, 2540, 2690, 2800, 2910, 3040, 3120, 3240, 3390, 3560];
const out = path.join(root, "out/stills");
mkdirSync(out, { recursive: true });

const serveUrl = await bundle({ entryPoint: path.join(root, "src/index.tsx") });
const inputProps = { silent: true };
const browser = await openBrowser("chrome", { browserExecutable: browserExecutable() });
const composition = await selectComposition({ serveUrl, id: "Launch", inputProps, puppeteerInstance: browser, browserExecutable: browserExecutable() });
for (const frame of frames) {
  const started = Date.now();
  await renderStill({
    composition, serveUrl, frame, inputProps, scale, puppeteerInstance: browser, browserExecutable: browserExecutable(), imageFormat: "jpeg", jpegQuality: 88,
    output: path.join(out, `f${String(frame).padStart(4, "0")}.jpg`),
    onBrowserLog: (l) => l.type === "error" && console.log("browser:", l.text),
  });
  console.log(`frame ${frame} in ${Date.now() - started} ms`);
}
await browser.close({ silent: true });
rmSync(serveUrl, { recursive: true, force: true });
