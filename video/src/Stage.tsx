// One persistent field of 6,883 dots, one per analysed file. Every scene rearranges the same dots, so the whole film
// is a single continuous object. Drawn on a canvas from the frame number only (deterministic).
import React, { useLayoutEffect, useMemo, useRef, useState } from "react";
import { AbsoluteFill, continueRender, delayRender, useCurrentFrame } from "remotion";
import { D, LAYOUT, N } from "./data";
import { C, CUE, PALETTE, PIXELS, RISE, S, TRAVEL, clamp, tween } from "./theme";

type RGB = [number, number, number];
type Look = [number, number, number, number, number]; // r, g, b, alpha, radius

const rgb = (hex: string): RGB => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
const PAL = PALETTE.map(rgb);
const NIGHT_PAL: RGB[] = ["#4c9aff", "#ff6961", "#ffb340", "#4cd964", "#c58af9", "#35d0e0", "#ff8a65", "#cddc39", "#8c9eff", "#ff6fae", "#4fd8c6", "#bfa094", "#8a8f99"].map(rgb);
const INK = rgb(C.ink), BLUE = rgb(C.accent), GOOD = rgb(C.good), BAD = rgb(C.bad), WATCH = rgb(C.watch), AI = rgb(C.ai), GREY = rgb("#c3c7cf");

// stable per-dot noise in [0,1)
const NOISE = Array.from({ length: N }, (_, i) => ((Math.sin(i * 127.1 + 31.7) * 43758.5453) % 1 + 1) % 1);
const SPIRAL = LAYOUT.spiral;
const FROM_CENTRE = Array.from({ length: N }, (_, i) => Math.hypot(SPIRAL[i * 2] - 960, SPIRAL[i * 2 + 1] - 540) / 460);
const IN_RING = new Set<number>(D.cycle.nodes);
const MISPLACED = new Set<number>(D.misplacedFiles);

type Key = {
  at: number; layout: string; dur: number; spread: number; arc: number;
  look: (i: number, f: number) => Look;
};

const dim = (alpha: number) => (i: number): Look => [...PAL[D.mod[i]], alpha * (D.mod[i] === 12 ? 0.7 : 1), 2.1] as Look;

const KEYS: Key[] = [
  { at: 0, layout: "spiral", dur: 1, spread: 0, arc: 0, look: (i) => [...(NOISE[i] > 0.86 ? NIGHT_PAL[D.mod[i]] : [200, 214, 240] as RGB), 0.82, 2.0] as Look },
  { at: CUE.tangle, layout: "tangle", dur: 80, spread: 30, arc: 0.16, look: (i) => [...NIGHT_PAL[D.mod[i]], 0.85, 2.0] },
  { at: CUE.implode, layout: "core", dur: 40, spread: 8, arc: 0.5, look: (i) => [...(D.mod[i] === 12 ? [140, 180, 255] as RGB : NIGHT_PAL[D.mod[i]]), 0.9, 1.8] as Look },
  {
    at: CUE.flash, layout: "word", dur: 56, spread: 16, arc: 0.22,
    look: (i, f) => {
      const gone = tween(f, CUE.wordmark + 6, 26);
      return [...(LAYOUT.wordBlue[i] ? BLUE : INK), 1 - gone, 3.0] as Look;
    },
  },
  { at: S.parse[0] - 20, layout: "spiral", dur: 50, spread: 18, arc: 0.2, look: dim(0.24) },
  {
    at: S.graph[0] - 6, layout: "modules", dur: 54, spread: 22, arc: 0.18,
    look: (i) => [...PAL[D.mod[i]], 0.95, 2.35],
  },
  {
    at: S.cycles[0] + 4, layout: "modules", dur: 40, spread: 24, arc: 0,
    look: (i, f) => {
      const t = tween(f, S.cycles[0] + 4 + NOISE[i] * 24, 20);
      return D.inCycle[i] ? [...BAD, 0.35 + 0.6 * t, 2.2 + 0.5 * t] : [...GREY, 0.75 - 0.4 * t, 2.1];
    },
  },
  {
    at: S.cycles[0] + 66, layout: "ring", dur: 48, spread: 16, arc: 0.28,
    look: (i) => (IN_RING.has(i) ? [...BAD, 1, 11] : [...GREY, 0.07, 2]),
  },
  {
    at: CUE.dag, layout: "dag", dur: 42, spread: 14, arc: 0.2,
    look: (i, f) => {
      if (!IN_RING.has(i)) return [...GREY, 0.04, 2];
      const t = tween(f, CUE.gone - 14 + NOISE[i] * 16, 18);
      return [BAD[0] + (GOOD[0] - BAD[0]) * t, BAD[1] + (GOOD[1] - BAD[1]) * t, BAD[2] + (GOOD[2] - BAD[2]) * t, 1, 11];
    },
  },
  { at: S.folders[0] - 4, layout: "modules", dur: 46, spread: 16, arc: 0.2, look: (i) => [...PAL[D.mod[i]], 0.95, 2.35] },
  { at: CUE.folderMorph, layout: "communities", dur: 62, spread: 22, arc: 0.3, look: (i) => [...PAL[D.mod[i]], 0.95, 2.35] },
  {
    at: S.blast[0] - 2, layout: "blast", dur: 42, spread: 12, arc: 0.14,
    look: (i, f) => {
      const h = D.hop[i];
      if (i === D.user) return [...BAD, 1, 15];
      if (h < 0) return [...GREY, 0.22, 1.9];
      const at = CUE.hops[Math.min(h, 5) - 1] + NOISE[i] * 14;
      const t = tween(f, at, 12);
      const flash = t * (1 - tween(f, at + 12, 22));
      const col: RGB = h === 1 ? BAD : h === 2 ? [239, 100, 40] : h === 3 ? [244, 140, 20] : WATCH;
      return [GREY[0] + (col[0] - GREY[0]) * t, GREY[1] + (col[1] - GREY[1]) * t, GREY[2] + (col[2] - GREY[2]) * t, 0.4 + 0.6 * t, 2.2 + 2.6 * flash + 0.35 * t];
    },
  },
  {
    at: S.rules[0] - 6, layout: "rules", dur: 46, spread: 14, arc: 0.16,
    look: (i, f) => {
      const m = D.ruleModules[i];
      if (!m) return [...GREY, 0.05, 2];
      if (m === 1) return [...BLUE, 0.9, 3.6];
      const hit = tween(f, CUE.blocked, 10) * (1 - tween(f, CUE.blocked + 14, 40));
      return [234 - 40 * hit, 67 + 10 * hit, 53, 0.9, 3.6 + 1.6 * hit];
    },
  },
  { at: S.clones[0] - 8, layout: "modules", dur: 44, spread: 10, arc: 0.1, look: dim(0.14) },
  { at: CUE.morph - 14, layout: "meaning", dur: 72, spread: 34, arc: 0.34, look: (i, f) => {
    const flag = MISPLACED.has(i) ? tween(f, CUE.callouts[0], 16) * (1 - tween(f, CUE.callouts[1] + 20, 20)) : 0;
    return [...(flag > 0.5 ? BAD : PAL[D.topic[i]]), 0.85 + 0.15 * flag, 2.8 + 7 * flag];
  } },
  {
    at: S.tests[0] - 8, layout: "tests", dur: 44, spread: 16, arc: 0.14,
    look: (i, f) => {
      const k = D.tested[i];
      if (!k) return [...GREY, 0.06, 2];
      const x = LAYOUT.tests[i * 2], y = LAYOUT.tests[i * 2 + 1];
      const at = CUE.wave + ((x - 820) * 0.75 + (y - 300) * 0.35) / 22;
      const t = tween(f, at, 12);
      const target = k === 2 ? GOOD : BAD;
      const pulse = k === 1 ? 0.9 * Math.max(0, Math.sin((f - CUE.wave) / 6)) * tween(f, CUE.wave + 50, 20) : 0;
      return [GREY[0] + (target[0] - GREY[0]) * t, GREY[1] + (target[1] - GREY[1]) * t, GREY[2] + (target[2] - GREY[2]) * t, 0.95, 3.5 + pulse];
    },
  },
  {
    at: S.history[0] - 6, layout: "scatter", dur: 48, spread: 18, arc: 0.18,
    look: (i, f) => {
      const t = tween(f, CUE.hot + NOISE[i] * 20, 16);
      return D.hot[i] ? [...BAD, 0.7 + 0.3 * t, 2.8 + 2.4 * t] : [150, 158, 172, 0.62 - 0.16 * t, 2.7];
    },
  },
  { at: CUE.links - 12, layout: "modules", dur: 44, spread: 14, arc: 0.16, look: (i) => [...GREY, 0.55, 2.2] },
  {
    at: S.score[0] + 24, layout: "score", dur: 80, spread: 26, arc: 0.42,
    look: (i, f) => {
      const sweep = tween(f, CUE.scoreRing, CUE.scoreHit - CUE.scoreRing);
      const lit = D.scoreFrac[i] <= (D.facts.score / 100) * sweep;
      const settle = tween(f, CUE.ranks[0] - 40, 30);
      return lit ? [...WATCH, 1 - settle, 3.0] : [...GREY, 0.45 * (1 - settle), 2.6];
    },
  },
  { at: S.trust[0] - 10, layout: "spiral", dur: 46, spread: 16, arc: 0.2, look: dim(0.17) },
  { at: S.bento[0] - 4, layout: "tangle", dur: 40, spread: 10, arc: 0.1, look: dim(0.2) },
  {
    at: CUE.collapse, layout: "wordHigh", dur: 52, spread: 14, arc: 0.3,
    look: (i, f) => {
      const gone = tween(f, CUE.final, 24);
      return [...(LAYOUT.wordBlue[i] ? BLUE : INK), 1 - gone, 3.0] as Look;
    },
  },
];

// ---------------------------------------------------------------- layouts computed in the browser
const buildWord = () => {
  const canvas = document.createElement("canvas");
  canvas.width = 1920; canvas.height = 1080;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  ctx.font = "800 300px Inter";
  (ctx as unknown as { letterSpacing: string }).letterSpacing = "-9px";
  ctx.textBaseline = "alphabetic";
  const whole = ctx.measureText("checkGPT").width;
  const left = 960 - whole / 2;
  const split = left + ctx.measureText("check").width;
  ctx.fillStyle = "#000";
  ctx.fillText("checkGPT", left, 560);
  const px = ctx.getImageData(0, 0, 1920, 1080).data;
  let step = 8, points: [number, number][] = [];
  // finest grid that still gives each point at least one dot
  for (step = 9; step > 2.5; step -= 0.15) {
    const found: [number, number][] = [];
    for (let y = 200; y < 700; y += step)
      for (let x = left - 10; x < left + whole + 10; x += step)
        if (px[(Math.round(y) * 1920 + Math.round(x)) * 4 + 3] > 140) found.push([x, y]);
    if (found.length > N) break;
    points = found;
  }
  points.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const order = Array.from({ length: N }, (_, i) => i).sort((a, b) => SPIRAL[a * 2] - SPIRAL[b * 2]);
  const word = new Array<number>(N * 2), high = new Array<number>(N * 2), blue = new Array<number>(N);
  order.forEach((dot, k) => {
    const [x, y] = points[Math.floor((k * points.length) / N)];
    const jx = (NOISE[dot] - 0.5) * 2.2, jy = (NOISE[(dot * 7) % N] - 0.5) * 2.2;
    word[dot * 2] = x + jx; word[dot * 2 + 1] = y + jy;
    high[dot * 2] = x + jx; high[dot * 2 + 1] = y + jy - 70;
    blue[dot] = x >= split ? 1 : 0;
  });
  LAYOUT.word = word;
  LAYOUT.wordHigh = high;
  LAYOUT.wordBlue = blue;
  LAYOUT.core = Array.from({ length: N * 2 }, (_, k) => {
    const i = k >> 1, a = NOISE[i] * Math.PI * 2, r = 4 + 38 * NOISE[(i * 13) % N];
    return k % 2 === 0 ? 960 + r * Math.cos(a) : 500 + r * Math.sin(a);
  });
};

// ---------------------------------------------------------------- per-frame positions
const stateAt = (f: number) => {
  let k = 0;
  while (k + 1 < KEYS.length && KEYS[k + 1].at <= f) k++;
  return k;
};

const compute = (f: number, pos: Float32Array, looks: Float32Array) => {
  const k = stateAt(f);
  const key = KEYS[k], prev = KEYS[Math.max(0, k - 1)];
  const to = LAYOUT[key.layout], from = LAYOUT[prev.layout];
  for (let i = 0; i < N; i++) {
    const delay = NOISE[(i * 31) % N] * key.spread;
    const t = k === 0 ? 1 : TRAVEL(clamp((f - key.at - delay) / key.dur));
    const ax = from[i * 2], ay = from[i * 2 + 1], bx = to[i * 2], by = to[i * 2 + 1];
    // travel on a shallow arc: perpendicular offset that vanishes at both ends
    const bend = key.arc * Math.sin(Math.PI * t) * (0.4 + 0.6 * NOISE[i]);
    const x = ax + (bx - ax) * t - (by - ay) * bend;
    const y = ay + (by - ay) * t + (bx - ax) * bend;
    const breathe = 0.9;
    pos[i * 2] = x + breathe * Math.sin(f / 37 + i);
    pos[i * 2 + 1] = y + breathe * Math.cos(f / 41 + i * 1.7);
    const b = key.look(i, f);
    if (t < 1) {
      const a = prev.look(i, f);
      for (let c = 0; c < 5; c++) looks[i * 5 + c] = a[c] + (b[c] - a[c]) * t;
    } else for (let c = 0; c < 5; c++) looks[i * 5 + c] = b[c];
  }
};

const easeEdges = (f: number, from: number, to: number) => tween(f, from, to - from, RISE);

const drawEdges = (ctx: CanvasRenderingContext2D, f: number, pos: Float32Array) => {
  const E = D.edges;
  const total = E.length / 2;
  const stroke = (count: number, batches: number, style: string, offset = 0) => {
    ctx.strokeStyle = style;
    for (let b = 0; b < batches; b++) {
      ctx.beginPath();
      for (let e = b; e < count; e += batches) {
        const j = (e * 7919 + offset) % total;
        const s = E[j * 2], t = E[j * 2 + 1];
        ctx.moveTo(pos[s * 2], pos[s * 2 + 1]);
        ctx.lineTo(pos[t * 2], pos[t * 2 + 1]);
      }
      ctx.stroke();
    }
  };
  ctx.lineWidth = 0.8;
  // the hairball in the dark
  if (f > CUE.tangle && f < CUE.flash) {
    const grow = easeEdges(f, CUE.tangle + 8, CUE.implode - 10);
    ctx.globalCompositeOperation = "lighter";
    stroke(Math.floor(9000 * grow), 40, `rgba(76,140,255,${0.075 * (1 - tween(f, CUE.implode + 22, 18))})`);
    ctx.globalCompositeOperation = "source-over";
  }
  // every import, wired between module bubbles
  if (f >= S.graph[0] + 24 && f < S.cycles[0] + 50) {
    const grow = easeEdges(f, S.graph[0] + 30, S.graph[0] + 200);
    const fade = 1 - tween(f, S.cycles[0] + 2, 40);
    stroke(Math.floor(9000 * grow), 40, `rgba(26,115,232,${0.062 * fade})`);
    // bright pulse travelling the newest edges
    stroke(Math.floor(320 * (1 - grow) + 40), 3, `rgba(26,115,232,${0.6 * fade})`, Math.floor(grow * 4000 + f / 3) * 53);
  }
};

const drawRing = (ctx: CanvasRenderingContext2D, f: number, pos: Float32Array) => {
  const start = S.cycles[0] + 142;
  if (f < start || f >= S.folders[0] + 24) return;
  const out = 1 - tween(f, S.folders[0] - 10, 26);
  const nodes = D.cycle.nodes;
  const cuts = new Set(D.cycle.cuts.map(([a, b]) => `${a}-${b}`));
  const after = tween(f, CUE.gone - 14, 24);
  const draw = (a: number, b: number, progress: number) => {
    const s = nodes[a], t = nodes[b];
    const x1 = pos[s * 2], y1 = pos[s * 2 + 1], x2 = pos[t * 2], y2 = pos[t * 2 + 1];
    // bow toward the middle so chords read as a woven knot
    const bow = 0.26 * (1 - tween(f, CUE.dag, 42, TRAVEL));
    const mx = (x1 + x2) / 2 + (1290 - (x1 + x2) / 2) * bow, my = (y1 + y2) / 2 + (560 - (y1 + y2) / 2) * bow;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    const steps = 22;
    for (let k = 1; k <= steps * progress; k++) {
      const u = k / steps;
      ctx.lineTo((1 - u) * (1 - u) * x1 + 2 * (1 - u) * u * mx + u * u * x2, (1 - u) * (1 - u) * y1 + 2 * (1 - u) * u * my + u * u * y2);
    }
    ctx.stroke();
  };
  D.cycle.edges.forEach(([a, b], e) => {
    if (cuts.has(`${a}-${b}`)) return;
    const progress = tween(f, start + (e / D.cycle.edges.length) * 26, 18);
    if (progress <= 0) return;
    const r = Math.round(217 + (30 - 217) * after), g = Math.round(48 + (142 - 48) * after), bl = Math.round(37 + (62 - 37) * after);
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = `rgba(${r},${g},${bl},${(0.3 + 0.1 * after) * out})`;
    draw(a, b, progress);
  });
  D.cycle.cuts.forEach(([a, b], c) => {
    const progress = tween(f, start + 14 + c * 2, 18);
    const arm = tween(f, start + 28, 16);
    const snip = CUE.snips[c];
    const s = nodes[a], t = nodes[b];
    const x1 = pos[s * 2], y1 = pos[s * 2 + 1], x2 = pos[t * 2], y2 = pos[t * 2 + 1];
    if (f < snip) {
      ctx.lineWidth = 1.5 + 4.5 * arm;
      ctx.strokeStyle = arm > 0.02 ? `rgba(249,171,0,${(0.35 + 0.65 * arm) * out})` : `rgba(217,48,37,${0.3 * out})`;
      ctx.setLineDash(arm > 0.5 ? [16, 10] : []);
      ctx.lineDashOffset = -f * 0.8;
      draw(a, b, progress);
      ctx.setLineDash([]);
      return;
    }
    // severed: the two halves recoil from the middle, with a spark
    const p = tween(f, snip, 26);
    const mx = (x1 + x2) / 2 + (1290 - (x1 + x2) / 2) * 0.13, my = (y1 + y2) / 2 + (560 - (y1 + y2) / 2) * 0.13;
    const alive = (1 - p) * out;
    ctx.lineWidth = 6 * alive + 0.5;
    ctx.strokeStyle = `rgba(249,171,0,${alive})`;
    for (const [px, py] of [[x1, y1], [x2, y2]]) {
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.lineTo(px + (mx - px) * (1 - p * 0.9), py + (my - py) * (1 - p * 0.9));
      ctx.stroke();
    }
    const burst = tween(f, snip, 34);
    if (burst < 1) {
      ctx.strokeStyle = `rgba(249,171,0,${(1 - burst) * out})`;
      ctx.lineWidth = 4 * (1 - burst);
      ctx.beginPath(); ctx.arc(mx, my, 8 + 80 * burst, 0, Math.PI * 2); ctx.stroke();
      for (let r = 0; r < 10; r++) {
        const ang = (r / 10) * Math.PI * 2 + c;
        ctx.beginPath();
        ctx.moveTo(mx + Math.cos(ang) * (14 + 60 * burst), my + Math.sin(ang) * (14 + 60 * burst));
        ctx.lineTo(mx + Math.cos(ang) * (30 + 96 * burst), my + Math.sin(ang) * (30 + 96 * burst));
        ctx.stroke();
      }
    }
  });
};

const drawCochange = (ctx: CanvasRenderingContext2D, f: number, pos: Float32Array) => {
  if (f < CUE.links + 14 || f >= S.score[0] + 40) return;
  const out = 1 - tween(f, S.score[0] - 6, 34);
  ctx.setLineDash([9, 9]);
  ctx.lineDashOffset = -f;
  D.cochange.forEach(([a, b], k) => {
    const p = tween(f, CUE.links + 24 + k * 1.6, 34);
    if (p <= 0) return;
    const x1 = pos[a * 2], y1 = pos[a * 2 + 1], x2 = pos[b * 2], y2 = pos[b * 2 + 1];
    const d = Math.hypot(x2 - x1, y2 - y1);
    if (d < 60) return;
    const cx = (x1 + x2) / 2 - (y2 - y1) * 0.22, cy = (y1 + y2) / 2 + (x2 - x1) * 0.22;
    ctx.strokeStyle = `rgba(132,48,206,${0.65 * out})`;
    ctx.lineWidth = 2.2;
    ctx.beginPath(); ctx.moveTo(x1, y1);
    for (let s = 1; s <= 20 * p; s++) {
      const u = s / 20;
      ctx.lineTo((1 - u) * (1 - u) * x1 + 2 * (1 - u) * u * cx + u * u * x2, (1 - u) * (1 - u) * y1 + 2 * (1 - u) * u * cy + u * u * y2);
    }
    ctx.stroke();
    ctx.fillStyle = `rgba(${AI[0]},${AI[1]},${AI[2]},${out * p})`;
    for (const [px, py] of [[x1, y1], [x2, y2]]) { ctx.beginPath(); ctx.arc(px, py, 4.5, 0, Math.PI * 2); ctx.fill(); }
  });
  ctx.setLineDash([]);
};

export const Stage: React.FC = () => {
  const f = useCurrentFrame();
  const ref = useRef<HTMLCanvasElement>(null);
  const buffers = useMemo(() => ({ pos: new Float32Array(N * 2), looks: new Float32Array(N * 5) }), []);
  const [ready, setReady] = useState(false);
  const [handle] = useState(() => delayRender("wordmark layout"));
  const released = useRef(false);

  useLayoutEffect(() => {
    document.fonts.load("800 300px Inter").then(() => {
      buildWord();
      setReady(true);
    });
  }, []);

  useLayoutEffect(() => {
    if (!ready) return;
    const ctx = ref.current!.getContext("2d")!;
    const { pos, looks } = buffers;
    ctx.setTransform(PIXELS, 0, 0, PIXELS, 0, 0);
    ctx.clearRect(0, 0, 1920, 1080);
    // a slow push-in inside every scene keeps still moments alive
    const scene = Object.values(S).find(([a, b]) => f >= a && f < b) ?? S.end;
    const push = 1 + 0.018 * ((f - scene[0]) / (scene[1] - scene[0]));
    const steady = (f >= S.reveal[0] && f < S.parse[0]) || f >= S.bento[0];
    ctx.save();
    if (!steady) { ctx.translate(960, 540); ctx.scale(push, push); ctx.translate(-960, -540); }
    compute(f, pos, looks);
    // the bloom: dots are born from the centre outwards
    const born = f < CUE.tangle ? tween(f, CUE.bloom, 112) * 1.04 : 2;
    drawEdges(ctx, f, pos);
    drawCochange(ctx, f, pos);
    drawRing(ctx, f, pos);
    const night = f < CUE.flash;
    if (night) ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < N; i++) {
      let alpha = looks[i * 5 + 3], radius = looks[i * 5 + 4];
      if (born < 2) {
        const age = clamp((born - FROM_CENTRE[i]) * 14);
        if (age <= 0) continue;
        radius *= 1 + 1.8 * (1 - age);
        alpha *= age;
      }
      if (alpha < 0.012) continue;
      ctx.fillStyle = `rgba(${looks[i * 5] | 0},${looks[i * 5 + 1] | 0},${looks[i * 5 + 2] | 0},${alpha})`;
      ctx.beginPath();
      ctx.arc(pos[i * 2], pos[i * 2 + 1], radius, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalCompositeOperation = "source-over";
    ctx.restore();
    if (!released.current) { released.current = true; continueRender(handle); }
  }, [f, ready, buffers, handle]);

  return (
    <AbsoluteFill>
      <canvas ref={ref} width={1920 * PIXELS} height={1080 * PIXELS} style={{ width: 1920, height: 1080 }} />
    </AbsoluteFill>
  );
};
