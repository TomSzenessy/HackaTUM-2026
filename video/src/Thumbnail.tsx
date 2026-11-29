// The video-platform thumbnail: one promise in huge type next to the codebase itself. Rendered by
// `npm run thumbnail`; it must stay readable at 320 pixels wide, and the bottom-right corner stays empty because the
// player prints the running time there.
import React, { useLayoutEffect, useRef } from "react";
import { AbsoluteFill } from "remotion";
import { D, FACTS, LAYOUT, N } from "./data";
import { C, PALETTE, SANS, loadFonts } from "./theme";

const W = 1280, H = 720;
const RING = { x: 1167, y: 467, r: 72 };

/** Where each file sits on the thumbnail: the film's module map, fitted into the right half. */
const POINTS = (() => {
  const at = LAYOUT.modules;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (let i = 0; i < N; i++) {
    x0 = Math.min(x0, at[i * 2]); x1 = Math.max(x1, at[i * 2]);
    y0 = Math.min(y0, at[i * 2 + 1]); y1 = Math.max(y1, at[i * 2 + 1]);
  }
  const k = 800 / Math.max(x1 - x0, y1 - y0);
  return Array.from({ length: N }, (_, i) => [935 + (at[i * 2] - (x0 + x1) / 2) * k, 350 + (at[i * 2 + 1] - (y0 + y1) / 2) * k]);
})();
/** The hotspots the red ring really encloses: the label states this number, not the repository total. */
const RINGED = POINTS.filter(([x, y], i) => D.hot[i] === 1 && Math.hypot(x - RING.x, y - RING.y) < RING.r - 6).length;

const Galaxy: React.FC = () => {
  const ref = useRef<HTMLCanvasElement>(null);
  useLayoutEffect(() => {
    const ctx = ref.current!.getContext("2d")!;
    const px = (i: number) => POINTS[i][0], py = (i: number) => POINTS[i][1];
    ctx.clearRect(0, 0, W, H);
    ctx.globalCompositeOperation = "lighter";
    // every import as a faint line: the tangle
    ctx.strokeStyle = "rgba(90,150,255,.024)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let e = 0; e < D.edges.length; e += 2) {
      const a = D.edges[e], b = D.edges[e + 1];
      ctx.moveTo(px(a), py(a)); ctx.lineTo(px(b), py(b));
    }
    ctx.stroke();
    for (let i = 0; i < N; i++) {
      const bad = D.hot[i] === 1;
      ctx.fillStyle = bad ? "#ff3b30" : D.mod[i] === 12 ? "#6f87b8" : PALETTE[D.mod[i]];
      if (bad) { ctx.shadowColor = "#ff3b30"; ctx.shadowBlur = 18; } else ctx.shadowBlur = 0;
      ctx.beginPath();
      ctx.arc(px(i), py(i), bad ? 5.2 : 2.7, 0, Math.PI * 2);
      ctx.fill();
    }
  }, []);
  return <canvas ref={ref} width={W} height={H} style={{ position: "absolute", inset: 0 }} />;
};

export const Thumbnail: React.FC = () => {
  loadFonts();
  const heavy: React.CSSProperties = { fontWeight: 800, letterSpacing: "-0.045em", lineHeight: 0.98, whiteSpace: "nowrap", textShadow: "0 4px 30px rgba(0,0,0,.95)" };
  return (
    <AbsoluteFill style={{ background: "#05070d", fontFamily: SANS, color: "#fff" }}>
      <Galaxy />
      <AbsoluteFill style={{ background: "linear-gradient(90deg, #05070d 0%, rgba(5,7,13,.96) 34%, rgba(5,7,13,.45) 52%, rgba(5,7,13,0) 66%)" }} />
      {/* the callout rings one dense group of hotspots (red dots) in the map above */}
      <svg width={W} height={H} style={{ position: "absolute", filter: "drop-shadow(0 6px 18px rgba(0,0,0,.8))" }}>
        <circle cx={RING.x} cy={RING.y} r={RING.r} fill="none" stroke="#ff2d20" strokeWidth={13} />
        <path d="M 1030 612 Q 1090 606 1108 538" fill="none" stroke="#ff2d20" strokeWidth={13} strokeLinecap="round" />
        <path d="M 1084 556 L 1109 532 L 1127 563" fill="none" stroke="#ff2d20" strokeWidth={13} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div style={{ position: "absolute", left: 594, top: 574, padding: "10px 24px 13px", borderRadius: 16, background: "#ff2d20", fontSize: 52, fontWeight: 800, letterSpacing: "-0.035em", whiteSpace: "nowrap", boxShadow: "0 12px 40px rgba(0,0,0,.7)" }}>
        {RINGED} hotspots here
      </div>
      <div style={{ position: "absolute", left: 62, top: 52 }}>
        <div style={{ ...heavy, fontSize: 112 }}>{FACTS.loc.toLocaleString("en-US")}</div>
        <div style={{ ...heavy, fontSize: 84, marginTop: 6 }}>lines of code.</div>
        <div style={{ ...heavy, fontSize: 84, marginTop: 30 }}>Analysed for</div>
        <div style={{ ...heavy, fontSize: 340, letterSpacing: "-0.06em", color: "#ffd60a", marginTop: -8, marginLeft: -10, textShadow: "0 0 70px rgba(255,214,10,.38)" }}>
          {Math.round(FACTS.usd * 100)}¢
        </div>
      </div>
      <div style={{ position: "absolute", right: 40, top: 34, padding: "12px 26px 14px", borderRadius: 18, background: "#fff", fontSize: 54, fontWeight: 800, letterSpacing: "-0.035em", color: C.ink, boxShadow: "0 12px 40px rgba(0,0,0,.6)" }}>
        check<span style={{ color: C.accent }}>GPT</span>
      </div>
    </AbsoluteFill>
  );
};
