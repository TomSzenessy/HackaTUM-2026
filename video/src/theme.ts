// Tokens copied from the product (studio/ui/app.css) so the film and the page read as one thing.
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/inter/latin-800.css";
import "@fontsource/jetbrains-mono/latin-400.css";
import "@fontsource/jetbrains-mono/latin-600.css";
import { continueRender, delayRender, Easing, interpolate } from "remotion";
import timeline from "./timeline.json";

export const C = {
  bg: "#f5f5f7", panel: "#ffffff", soft: "#eef0f3", ink: "#1d1d1f", muted: "#65656b", line: "#e3e3e8",
  accent: "#1a73e8", accentSoft: "#e8f0fe", accentInk: "#1558c0",
  good: "#1e8e3e", goodSoft: "#e6f4ea", watch: "#f9ab00", watchInk: "#8f5400", watchSoft: "#fef3e0",
  bad: "#d93025", badSoft: "#fce8e6", ai: "#8430ce", aiSoft: "#f3e8fd", grey: "#b8bcc4",
  night: "#000000", nightPanel: "#161618", nightInk: "#f5f5f7", nightMuted: "#98989d", nightAccent: "#4c9aff",
};
export const PALETTE = ["#4285f4", "#ea4335", "#f9ab00", "#34a853", "#ab47bc", "#00acc1", "#ff7043", "#9e9d24", "#5c6bc0", "#ec407a", "#26a69a", "#8d6e63", "#b8bcc4"];
export const SANS = "Inter, -apple-system, sans-serif";
export const MONO = "'JetBrains Mono', ui-monospace, Menlo, monospace";
export const SHADOW = "0 2px 6px rgba(0,0,0,.05), 0 24px 70px rgba(0,0,0,.10)";

/** Device pixels per film pixel: 2 when rendering 4K, so canvases are drawn sharp instead of upscaled. */
export const PIXELS = typeof window === "undefined" ? 1 : Math.max(1, window.devicePixelRatio || 1);

export const T = timeline;
export const S = timeline.scenes as unknown as Record<keyof typeof timeline.scenes, [number, number]>;
export const CUE = timeline.cues;

// Motion language: the page's "rise" curve for entrances, its springy toggle curve for pops, one in-out for travel.
export const RISE = Easing.bezier(0.2, 0.7, 0.2, 1);
export const POP = Easing.bezier(0.3, 1.5, 0.5, 1);
export const TRAVEL = Easing.bezier(0.7, 0, 0.18, 1);

export const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v));
/** 0 → 1 between `start` and `start + dur`, eased. */
export const tween = (f: number, start: number, dur: number, easing = RISE) =>
  interpolate(f, [start, start + dur], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing });
export const mix = (a: number, b: number, t: number) => a + (b - a) * t;
export const fmt = (v: number) => Math.round(v).toLocaleString("en-US");

let fontsRequested = false;
export const loadFonts = () => {
  if (fontsRequested || typeof document === "undefined") return;
  fontsRequested = true;
  const handle = delayRender("fonts");
  Promise.all([
    ...[400, 500, 600, 700, 800].map((w) => document.fonts.load(`${w} 40px Inter`)),
    ...[400, 600].map((w) => document.fonts.load(`${w} 20px "JetBrains Mono"`)),
  ]).then(() => continueRender(handle));
};
