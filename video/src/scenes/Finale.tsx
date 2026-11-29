// The score, the ranked fixes, what the AI is allowed to do, and the wall of everything.
import React from "react";
import { useCurrentFrame } from "remotion";
import { D, FACTS } from "../data";
import { C, CUE, MONO, S, SANS, TRAVEL, mix, tween } from "../theme";
import { Card, Chip, Count, Pop, Rise, Scene, Title } from "../ui";

const len = (k: keyof typeof S) => S[k][1] - S[k][0];
const local = (k: keyof typeof S, g: number) => g - S[k][0];
const tone = (s: number) => (s >= 80 ? C.good : s >= 50 ? C.watch : C.bad);

export const Score: React.FC = () => {
  const f = useCurrentFrame();
  const start = local("score", CUE.scoreRing), hit = local("score", CUE.scoreHit), ranks = local("score", CUE.ranks[0]);
  const v = FACTS.score * tween(f, start, hit - start);
  const leave = tween(f, ranks - 44, 22);
  const bump = f >= hit ? 1 + 0.12 * Math.sin(Math.PI * Math.min(1, (f - hit) / 22)) : 1;
  return (
    <Scene dur={len("score")}>
      <div style={{ opacity: 1 - leave, transform: `scale(${1 - 0.06 * leave})`, position: "absolute", inset: 0 }}>
        <Rise at={8} style={{ position: "absolute", top: 46, width: "100%", textAlign: "center", fontSize: 42, fontWeight: 700, color: C.muted }}>
          All 15 checks, weighed into
        </Rise>
        <div style={{ position: "absolute", left: 960, top: 500, transform: `translate(-50%,-50%) scale(${bump})`, textAlign: "center", opacity: tween(f, start - 14, 20) }}>
          <div style={{ fontSize: 230, fontWeight: 800, letterSpacing: "-0.06em", lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>{Math.round(v)}</div>
          <div style={{ fontSize: 28, fontWeight: 700, color: C.muted }}>out of 100</div>
        </div>
        {D.criteria.map((c, i) => {
          const left = i < 8;
          const row = left ? i : i - 8;
          const t = tween(f, 16 + i * 8, 34);
          const x = left ? 110 : 1370, y = (left ? 160 : 202) + row * 92;
          return (
            <div key={c.key} style={{ position: "absolute", left: mix(left ? -460 : 1960, x, t), top: y, width: 440, opacity: t }}>
              <Card style={{ display: "flex", alignItems: "center", gap: 18, padding: "11px 20px 11px 12px", borderRadius: 99 }}>
                <svg width={52} height={52} viewBox="0 0 52 52">
                  <circle cx={26} cy={26} r={21} fill="none" stroke="#e9ebef" strokeWidth={7} />
                  <circle cx={26} cy={26} r={21} fill="none" stroke={tone(c.score)} strokeWidth={7} strokeLinecap="round" strokeDasharray={132} strokeDashoffset={132 * (1 - (c.score / 100) * tween(f, 38 + i * 8, 34))} transform="rotate(-90 26 26)" />
                </svg>
                <span style={{ flex: 1, fontSize: 25, fontWeight: 700, whiteSpace: "nowrap" }}>{c.title}</span>
                <span style={{ fontSize: 25, fontWeight: 700, color: C.muted, fontVariantNumeric: "tabular-nums" }}>{c.score}</span>
              </Card>
            </div>
          );
        })}
        <Rise at={hit - 60} style={{ position: "absolute", top: 908, width: "100%", textAlign: "center" }}>
          <div style={{ fontSize: 60, fontWeight: 800, letterSpacing: "-0.03em" }}>Same commit. <span style={{ color: C.accent }}>Same score.</span></div>
          <div style={{ fontFamily: MONO, fontSize: 28, fontWeight: 600, color: C.muted, marginTop: 8 }}>fixed formulas · no language model sets a score</div>
        </Rise>
      </div>
      {f >= ranks - 36 && (
        <>
          <Title text={"Then ranks\nwhat to *fix*\n*first.*"} at={ranks - 32} size={92} style={{ position: "absolute", left: 110, top: 250 }} stagger={4} />
          <Rise at={ranks + 60} style={{ position: "absolute", left: 110, top: 610, fontFamily: MONO, fontSize: 28, color: C.muted, lineHeight: 1.7 }}>
            severity × reach × activity<br />each with file, line and steps
          </Rise>
          <div style={{ position: "absolute", left: 700, top: 170, width: 1130, display: "flex", flexDirection: "column", gap: 18 }}>
            {D.story.fixes.map((fix, i) => (
              <Rise key={fix.title} at={local("score", CUE.ranks[i]) - 8} y={50}>
                <Card style={{ display: "flex", alignItems: "center", gap: 26, padding: "26px 32px" }}>
                  <span style={{ width: 58, height: 58, borderRadius: 99, background: C.badSoft, color: C.bad, display: "grid", placeItems: "center", fontFamily: MONO, fontWeight: 600, fontSize: 28 }}>{i + 1}</span>
                  <div>
                    <div style={{ fontSize: 28, fontWeight: 700, whiteSpace: "nowrap" }}>{fix.title}</div>
                    <div style={{ fontSize: 25, color: C.muted, marginTop: 4 }}>{fix.check} · {fix.file}</div>
                  </div>
                </Card>
              </Rise>
            ))}
          </div>
        </>
      )}
    </Scene>
  );
};

export const Trust: React.FC = () => {
  const f = useCurrentFrame();
  const t = local("trust", CUE.tokens);
  const big = local("trust", CUE.ratio);
  const ratio = Math.floor(FACTS.sourceTokens / FACTS.llmTokens);
  return (
    <Scene dur={len("trust")}>
      <Title text="The LLM explains. It *never* *scores.*" at={0} size={92} stagger={4} style={{ position: "absolute", top: 96, width: "100%", textAlign: "center" }} />
      {[
        { label: "Asking an LLM to read the repo", tokens: FACTS.sourceTokens, w: 1, color: C.grey, y: 330 },
        { label: "checkGPT: only the top findings", tokens: FACTS.llmTokens, w: FACTS.llmTokens / FACTS.sourceTokens, color: C.accent, y: 490 },
      ].map((row, i) => (
        <Rise key={row.label} at={t - 12 + i * 52} style={{ position: "absolute", left: 200, top: row.y, width: 1520 }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 32, fontWeight: 700, marginBottom: 16 }}>
            <span>{row.label}</span>
            <span style={{ fontVariantNumeric: "tabular-nums", color: i ? C.accent : C.muted }}><Count to={row.tokens} at={t - 12 + i * 52} dur={46} /> tokens</span>
          </div>
          <div style={{ height: 42, borderRadius: 99, background: "#e4e6eb" }}>
            <div style={{ height: 42, borderRadius: 99, background: row.color, width: Math.max(14, 1520 * row.w * tween(f, t - 12 + i * 52, 46)) }} />
          </div>
        </Rise>
      ))}
      <div style={{ position: "absolute", top: 640, width: "100%", display: "flex", justifyContent: "center" }}>
        <Pop at={big}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 28 }}>
            <span style={{ fontSize: 180, fontWeight: 800, letterSpacing: "-0.055em", color: C.accent, lineHeight: 1 }}>{ratio}×</span>
            <span style={{ fontSize: 48, fontWeight: 700 }}>fewer LLM tokens</span>
          </div>
        </Pop>
      </div>
      <Rise at={big + 24} style={{ position: "absolute", top: 842, width: "100%", textAlign: "center", fontSize: 29, fontWeight: 600, color: "#4a4e57" }}>
        Language-model tokens only. The {(FACTS.embedTokens / 1e6).toFixed(1)}M embedding tokens are counted in the cost below.
      </Rise>
      <div style={{ position: "absolute", top: 912, width: "100%", display: "flex", justifyContent: "center", gap: 20 }}>
        {[`Whole run ≈ ${Math.round(FACTS.usd * 100)}¢ of API`, "Never executes your code", "Hands the fixes to your coding agent"].map((c, i) => (
          <Chip key={c} at={local("trust", CUE.trustChips[i])} size={32}>{c}</Chip>
        ))}
      </div>
    </Scene>
  );
};

// ---------------------------------------------------------------- the wall
const P = (d: string, c: string, f: number, w = 5) => <path d={d} fill="none" stroke={c} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - f} />;
const dot = (x: number, y: number, c: string, r = 7) => <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill={c} />;
type Icon = (t: number, f: number) => React.ReactNode;

const TILES: [string, string, Icon][] = [
  ["Cycle cutting", C.bad, (t, f) => <>{P("M50 14 A36 36 0 1 1 20 30", C.bad, t)}{P("M14 14 L34 44", C.watch, t, 7)}{dot(50 + 36 * Math.cos(f / 14), 50 + 36 * Math.sin(f / 14), C.bad)}</>],
  ["Modularity", C.accent, (t) => <>{[[30, 30], [20, 48], [42, 46]].map(([x, y]) => dot(x * t + 50 * (1 - t), y * t + 50 * (1 - t), C.accent))}{[[72, 62], [60, 80], [82, 82]].map(([x, y]) => dot(x * t + 50 * (1 - t), y * t + 50 * (1 - t), C.watch))}</>],
  ["Blast radius", C.bad, (_, f) => <>{dot(50, 50, C.bad, 9)}{[0, 1, 2].map((i) => { const p = ((f + i * 20) % 60) / 60; return <circle key={i} cx={50} cy={50} r={10 + 36 * p} fill="none" stroke={C.bad} strokeWidth={4} opacity={1 - p} />; })}</>],
  ["PageRank", C.accent, (t) => <>{P("M22 26 L50 50 M80 22 L50 50 M24 80 L50 50 M80 76 L50 50", C.grey, t, 4)}{dot(50, 50, C.accent, 8 + 10 * t)}{[[22, 26], [80, 22], [24, 80], [80, 76]].map(([x, y]) => dot(x, y, C.accent, 6))}</>],
  ["Architecture rules", C.good, (t) => <>{P("M50 10 L84 24 L80 62 Q70 82 50 92 Q30 82 20 62 L16 24 Z", C.good, t)}{P("M34 50 L46 62 L68 36", C.good, t, 7)}</>],
  ["Clone detection", C.ai, (t) => <><rect x={14 + 12 * t} y={16 + 12 * t} width={48} height={56} rx={8} fill="none" stroke={C.ai} strokeWidth={5} /><rect x={38 - 12 * t} y={30 - 2 * t} width={48} height={56} rx={8} fill={C.aiSoft} stroke={C.ai} strokeWidth={5} /></>],
  ["Cognitive score", C.ai, (t) => <>{[0, 14, 28, 42, 14].map((x, i) => <rect key={i} x={14 + x} y={14 + i * 16} width={Math.max(4, 44 * t)} height={9} rx={4} fill={i === 3 ? C.bad : C.ai} />)}</>],
  ["Refactor plans", C.accent, (t) => <><rect x={14} y={18} width={42} height={64} rx={8} fill="none" stroke={C.grey} strokeWidth={5} /><rect x={30 + 30 * t} y={38} width={28} height={24} rx={6} fill={C.accent} /></>],
  ["File split plans", C.accent, (t) => <><rect x={24 - 10 * t} y={14} width={52} height={32} rx={8} fill={C.accent} /><rect x={24 + 10 * t} y={50 + 6 * t} width={52} height={32} rx={8} fill={C.watch} /></>],
  ["Method outliers", C.ai, (t) => <>{[[34, 44], [48, 34], [46, 56], [32, 62], [58, 48]].map(([x, y]) => dot(x, y, C.grey, 7))}{dot(50 + 34 * t, 50 - 28 * t, C.ai, 9)}</>],
  ["Misplaced files", C.bad, (t) => <><circle cx={30} cy={50} r={24} fill="none" stroke={C.grey} strokeWidth={5} /><circle cx={74} cy={50} r={20} fill="none" stroke={C.accent} strokeWidth={5} />{dot(30 + 44 * t, 50 - 24 * Math.sin(Math.PI * t), C.bad, 9)}</>],
  ["Meaning map", C.accent, (t) => <>{Array.from({ length: 22 }, (_, i) => { const a = i * 2.4, r = 8 + i * 1.7; return dot(50 + r * Math.cos(a) * t, 50 + r * Math.sin(a) * t, ["#4285f4", "#ea4335", "#f9ab00", "#34a853"][i % 4], 5); })}</>],
  ["Hidden bridges", C.accent, (t) => <>{dot(18, 66, C.accent, 10)}{dot(82, 66, C.accent, 10)}{P("M18 66 Q50 6 82 66", C.accent, t)}</>],
  ["Doc gaps", C.watch, (t) => <>{P("M26 12 L62 12 L78 28 L78 88 L26 88 Z", C.watch, t)}{P("M38 44 L66 44 M38 60 L56 60", C.watch, t)}</>],
  ["Test reach", C.good, (t) => <>{Array.from({ length: 16 }, (_, i) => <rect key={i} x={16 + (i % 4) * 18} y={16 + Math.floor(i / 4) * 18} width={13} height={13} rx={3} fill={i === 14 ? C.bad : i / 16 < t ? C.good : "#e1e3e8"} />)}</>],
  ["Test cases", C.good, (t) => <>{[24, 50, 76].map((y, i) => <g key={y}>{P(`M16 ${y} L24 ${y + 8} L38 ${y - 8}`, C.good, Math.min(1, t * 3 - i * 0.6) < 0 ? 0 : Math.min(1, t * 3 - i * 0.6))}<rect x={50} y={y - 4} width={34} height={8} rx={4} fill={C.grey} /></g>)}</>],
  ["Hotspots", C.bad, (t) => <>{[[24, 74], [36, 62], [30, 50], [52, 70], [62, 56]].map(([x, y]) => dot(x, y, C.grey, 6))}{dot(74, 26, C.bad, 14 * t)}{P("M14 12 L14 86 L90 86", C.muted, t, 4)}</>],
  ["Hidden coupling", C.ai, (_, f) => <>{dot(20, 30, C.ai, 10)}{dot(80, 72, C.ai, 10)}<path d="M20 30 L80 72" stroke={C.ai} strokeWidth={5} strokeDasharray="8 8" strokeDashoffset={-f / 1.5} /></>],
  ["Commit topics", C.accent, (t) => <>{[[20, 60, C.accent], [44, 40, C.watch], [68, 68, C.good]].map(([x, h, c], i) => <rect key={i} x={x as number} y={88 - (h as number) * t} width={14} height={(h as number) * t} rx={5} fill={c as string} />)}</>],
  ["AI-commit evidence", C.ai, (t) => <>{P("M50 10 L58 40 L90 50 L58 60 L50 90 L42 60 L10 50 L42 40 Z", C.ai, t)}</>],
  ["Time machine", C.accent, (_, f) => <><circle cx={50} cy={50} r={36} fill="none" stroke={C.accent} strokeWidth={5} /><path d={`M50 50 L${50 + 24 * Math.sin(-f / 10)} ${50 - 24 * Math.cos(-f / 10)} M50 50 L66 56`} stroke={C.accent} strokeWidth={6} strokeLinecap="round" /></>],
  ["Duplicate names", C.watch, (t) => <><text x={50} y={44} textAnchor="middle" fontFamily={MONO} fontSize={26} fontWeight={600} fill={C.ink}>User</text><text x={50 + 8 * (1 - t)} y={74} textAnchor="middle" fontFamily={MONO} fontSize={26} fontWeight={600} fill={C.watch}>User</text></>],
  ["AI explanations", C.ai, (t) => <>{P("M16 20 L84 20 L84 66 L52 66 L34 84 L34 66 L16 66 Z", C.ai, t)}{[36, 50, 64].map((x) => dot(x, 43, C.ai, 5))}</>],
  ["Agent export", C.accent, (t) => <>{P("M50 62 L50 14 M32 30 L50 12 L68 30", C.accent, t, 7)}{P("M20 54 L20 86 L80 86 L80 54", C.accent, t, 7)}</>],
];

export const Bento: React.FC = () => {
  const f = useCurrentFrame();
  const collapse = tween(f, local("bento", CUE.collapse), 24, TRAVEL);
  const tiles = local("bento", CUE.tiles);
  const COLS = 6, W = 284, H = 188, G = 16, X = 960 - (COLS * W + (COLS - 1) * G) / 2, Y = 540 - (5 * H + 4 * G) / 2;
  const cells: [number, number][] = [];
  for (let r = 0; r < 5; r++) for (let c = 0; c < COLS; c++) if (!(r >= 1 && r <= 3 && (c === 2 || c === 3))) cells.push([c, r]);
  const zoom = mix(1.07, 0.985, tween(f, 0, 360));
  return (
    <Scene dur={len("bento")} exit={4}>
      <div style={{ position: "absolute", inset: 0, transform: `scale(${zoom})` }}>
        {TILES.map(([name, color, icon], i) => {
          const [c, r] = cells[i];
          const x = X + c * (W + G), y = Y + r * (H + G);
          const far = Math.hypot(x + W / 2 - 960, (y + H / 2 - 540) * 1.6);
          const t = tween(f, tiles + 14 + far / 9, 26);
          const cx = mix(x, 960 - W / 2, collapse), cy = mix(y, 470 - H / 2, collapse);
          return (
            <div key={name} style={{ position: "absolute", left: cx, top: cy, width: W, height: H, opacity: t * (1 - tween(collapse, 0.55, 0.45)), transform: `scale(${mix(0.7, 1, t) * (1 - 0.8 * collapse)})` }}>
              <Card style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, borderRadius: 24 }}>
                <svg width={98} height={98} viewBox="0 0 100 100" style={{ overflow: "visible" }}>{icon(tween(f, tiles + 22 + far / 9, 54), f + i * 7)}</svg>
                <div style={{ fontSize: 23, fontWeight: 700, color: C.ink, whiteSpace: "nowrap" }}><i style={{ display: "inline-block", width: 10, height: 10, borderRadius: 9, background: color, marginRight: 10, verticalAlign: "middle" }} />{name}</div>
              </Card>
            </div>
          );
        })}
        <div style={{ position: "absolute", left: X + 2 * (W + G), top: Y + (H + G), width: 2 * W + G, height: 3 * H + 2 * G, opacity: 1 - collapse, transform: `scale(${1 - 0.6 * collapse})` }}>
          <Pop at={tiles + 2} style={{ width: "100%", height: "100%" }}>
            <div style={{ width: "100%", height: "100%", borderRadius: 30, background: C.ink, color: "#fff", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", fontFamily: SANS, boxShadow: "0 40px 100px rgba(0,0,0,.35)" }}>
              <div style={{ fontSize: 96, fontWeight: 800, letterSpacing: "-0.045em", lineHeight: 1.06, textAlign: "center" }}>All from<br />one <span style={{ color: C.nightAccent }}>link.</span></div>
              <div style={{ fontSize: 26, color: C.nightMuted, fontWeight: 600, marginTop: 30 }}>15 scored checks · 18 languages</div>
            </div>
          </Pop>
        </div>
      </div>
    </Scene>
  );
};
