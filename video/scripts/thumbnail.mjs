// Writes the 1280×720 thumbnail to out/thumbnail.png: node scripts/thumbnail.mjs
import { bundle } from "@remotion/bundler";
import { openBrowser, renderStill, selectComposition } from "@remotion/renderer";
import { mkdirSync, rmSync } from "node:fs";
import path from "node:path";
import { browserExecutable } from "./browser.mjs";

const root = path.resolve(import.meta.dirname, "..");
mkdirSync(path.join(root, "out"), { recursive: true });
const serveUrl = await bundle({ entryPoint: path.join(root, "src/index.tsx") });
const executable = browserExecutable();
const browser = await openBrowser("chrome", { browserExecutable: executable });
const composition = await selectComposition({ serveUrl, id: "Thumbnail", puppeteerInstance: browser, browserExecutable: executable });
const output = path.join(root, "out/thumbnail.png");
await renderStill({ composition, serveUrl, output, imageFormat: "png", puppeteerInstance: browser, browserExecutable: executable });
await browser.close({ silent: true });
rmSync(serveUrl, { recursive: true, force: true });
console.log(`wrote ${output}`);
