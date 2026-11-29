// Renders the film: node scripts/render.mjs [--draft] [--only=0,3]
// The film is 2560×1440 at 60 fps with 48 kHz audio: a size video platforms encode at high quality.
// The picture is rendered in ten-second parts and joined without re-encoding, then the soundtrack is added, so a fix
// to one scene re-renders only its part (--only). Needs ffmpeg on the PATH.
import { bundle } from "@remotion/bundler";
import { openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { browserExecutable } from "./browser.mjs";

const root = path.resolve(import.meta.dirname, "..");
const draft = process.argv.includes("--draft");
const only = process.argv.find((a) => a.startsWith("--only="))?.slice(7).split(",").map(Number);
const name = draft ? "draft" : "checkgpt-launch";
const parts = path.join(root, "out/parts", name);
const output = path.join(root, "out", `${name}.mp4`);
mkdirSync(parts, { recursive: true });

const serveUrl = await bundle({ entryPoint: path.join(root, "src/index.tsx"), publicDir: path.join(root, "public") });
const executable = browserExecutable();
const browser = await openBrowser("chrome", { browserExecutable: executable });
const inputProps = { silent: true };
const composition = await selectComposition({ serveUrl, id: "Launch", inputProps, puppeteerInstance: browser, browserExecutable: executable });
const PART = 600;
const count = Math.ceil(composition.durationInFrames / PART);
const file = (i) => path.join(parts, `${i}.mp4`);
const started = Date.now();
for (let i = 0; i < count; i++) {
  if (only ? !only.includes(i) && existsSync(file(i)) : false) continue;
  await renderMedia({
    composition, serveUrl, inputProps, codec: "h264", outputLocation: file(i), puppeteerInstance: browser, browserExecutable: executable,
    frameRange: [i * PART, Math.min(composition.durationInFrames, (i + 1) * PART) - 1], muted: true,
    scale: draft ? 0.5 : 4 / 3, imageFormat: "jpeg", jpegQuality: draft ? 80 : 95, crf: draft ? 24 : 18, pixelFormat: "yuv420p",
    concurrency: Number(process.env.CONCURRENCY ?? 4), x264Preset: draft ? "veryfast" : "medium", colorSpace: "bt709",
    onBrowserLog: (l) => l.type === "error" && console.log("browser:", l.text),
  });
  console.log(`part ${i + 1}/${count} after ${Math.round((Date.now() - started) / 1000)} s`);
}
await browser.close({ silent: true });
rmSync(serveUrl, { recursive: true, force: true });

const list = path.join(parts, "list.txt");
writeFileSync(list, Array.from({ length: count }, (_, i) => `file '${i}.mp4'`).join("\n"));
execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list, "-i", path.join(root, "public/soundtrack.wav"),
  "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-t", String(composition.durationInFrames / composition.fps),
  "-movflags", "+faststart", output], { stdio: "inherit" });
console.log(`wrote ${output}`);
