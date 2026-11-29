import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { C, MONO, POP, RISE, SANS, SHADOW, clamp, fmt, mix, tween } from "./theme";

/** Fades a scene's overlay out at its end, briefly so a hand-off never reads as an empty frame; entrances are owned
 *  by the pieces inside. */
export const Scene: React.FC<{ dur: number; exit?: number; children: React.ReactNode }> = ({ dur, exit = 9, children }) => {
  const f = useCurrentFrame();
  const out = tween(f, dur - exit, exit, RISE);
  return (
    <AbsoluteFill style={{ opacity: 1 - out, transform: `translateY(${-18 * out}px)`, filter: out > 0.01 ? `blur(${10 * out}px)` : undefined, fontFamily: SANS, color: C.ink }}>
      {children}
    </AbsoluteFill>
  );
};

/** Rise + unblur, the entrance used everywhere. */
export const Rise: React.FC<{ at: number; dur?: number; y?: number; style?: React.CSSProperties; children?: React.ReactNode }> = ({ at, dur = 28, y = 34, style, children }) => {
  const f = useCurrentFrame();
  const t = tween(f, at, dur);
  return (
    <div style={{ ...style, opacity: t * ((style?.opacity as number) ?? 1), transform: `translateY(${(1 - t) * y}px) ${style?.transform ?? ""}`, filter: t < 0.99 ? `blur(${(1 - t) * 12}px)` : undefined }}>
      {children}
    </div>
  );
};

export const Pop: React.FC<{ at: number; dur?: number; style?: React.CSSProperties; children?: React.ReactNode }> = ({ at, dur = 22, style, children }) => {
  const f = useCurrentFrame();
  const t = tween(f, at, dur, POP);
  return (
    <div style={{ ...style, opacity: clamp(tween(f, at, dur * 0.5) * ((style?.opacity as number) ?? 1)), transform: `${style?.transform ?? ""} scale(${mix(0.6, 1, t)})` }}>
      {children}
    </div>
  );
};

/** Headline set word by word. `*word*` is drawn in the accent colour. */
export const Title: React.FC<{ text: string; at: number; size?: number; color?: string; accent?: string; stagger?: number; style?: React.CSSProperties }> = ({ text, at, size = 82, color = C.ink, accent = C.accent, stagger = 5, style }) => {
  const f = useCurrentFrame();
  let word = 0;
  return (
    <div style={{ fontSize: size, fontWeight: 800, letterSpacing: "-0.038em", lineHeight: 1.04, color, fontFamily: SANS, ...style }}>
      {text.split("\n").map((line, l) => (
        <div key={l}>
          {line.split(" ").map((raw, w) => {
            const t = tween(f, at + word++ * stagger, 22);
            const hot = raw.startsWith("*");
            return (
              <span key={w} style={{ display: "inline-block", whiteSpace: "pre", opacity: t, transform: `translateY(${(1 - t) * size * 0.45}px)`, filter: t < 0.99 ? `blur(${(1 - t) * 14}px)` : undefined, color: hot ? accent : undefined }}>
                {raw.replace(/\*/g, "") + " "}
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

export const GROUPS = {
  read: { label: "Reading", color: C.accent, soft: C.accentSoft },
  structure: { label: "Structure", color: C.accentInk, soft: C.accentSoft },
  code: { label: "Code", color: C.ai, soft: C.aiSoft },
  safety: { label: "Safety net", color: C.good, soft: C.goodSoft },
  order: { label: "Order", color: C.watchInk, soft: C.watchSoft },
  history: { label: "Change history", color: C.bad, soft: C.badSoft },
};

/** The left-hand column every analysis uses: group, headline, the method behind it. */
export const Head: React.FC<{ group: keyof typeof GROUPS; title: string; method: string; at?: number; top?: number; size?: number; accent?: string }> = ({ group, title, method, at = -4, top = 150, size = 82, accent }) => {
  const g = GROUPS[group];
  return (
    <div style={{ position: "absolute", left: 110, top, width: 780 }}>
      <Rise at={at} y={16}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 12, padding: "9px 20px", borderRadius: 999, background: g.soft, color: g.color, fontSize: 22, fontWeight: 700 }}>
          <i style={{ width: 11, height: 11, borderRadius: 9, background: g.color }} />
          {g.label}
        </span>
      </Rise>
      <Title text={title} at={at + 2} stagger={3} size={size} accent={accent} style={{ marginTop: 26 }} />
      <Rise at={at + 18} y={18} style={{ marginTop: 24, fontFamily: MONO, fontSize: 27, fontWeight: 600, color: "#4a4e57", letterSpacing: "-0.02em", whiteSpace: "nowrap" }}>
        {method}
      </Rise>
    </div>
  );
};

export const Count: React.FC<{ to: number; at: number; dur?: number; from?: number; decimals?: number; suffix?: string; prefix?: string }> = ({ to, at, dur = 50, from = 0, decimals = 0, suffix = "", prefix = "" }) => {
  const f = useCurrentFrame();
  const v = mix(from, to, tween(f, at, dur));
  return <span style={{ fontVariantNumeric: "tabular-nums" }}>{prefix}{decimals ? v.toFixed(decimals) : fmt(v)}{suffix}</span>;
};

export const Stat: React.FC<{ at: number; value: React.ReactNode; label: React.ReactNode; color?: string; size?: number; style?: React.CSSProperties }> = ({ at, value, label, color = C.ink, size = 118, style }) => (
  <Rise at={at} style={style}>
    <div style={{ fontSize: size, fontWeight: 800, letterSpacing: "-0.05em", lineHeight: 1, color, fontVariantNumeric: "tabular-nums" }}>{value}</div>
    <div style={{ fontSize: 28, fontWeight: 500, color: C.muted, marginTop: 8, lineHeight: 1.35 }}>{label}</div>
  </Rise>
);

export const Chip: React.FC<{ at: number; color?: string; bg?: string; mono?: boolean; size?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ at, color = C.ink, bg = C.panel, mono, size = 24, children, style }) => (
  <Pop at={at} style={{ display: "inline-flex", alignItems: "center", gap: 10, padding: `${size * 0.42}px ${size * 0.8}px`, borderRadius: 999, background: bg, color, fontSize: size, fontWeight: 600, fontFamily: mono ? MONO : SANS, boxShadow: bg === C.panel ? "0 1px 3px rgba(0,0,0,.06), 0 8px 24px rgba(0,0,0,.07)" : "none", border: bg === C.panel ? `1px solid ${C.line}` : "none", whiteSpace: "nowrap", ...style }}>
    {children}
  </Pop>
);

export const Card: React.FC<{ style?: React.CSSProperties; children: React.ReactNode }> = ({ style, children }) => (
  <div style={{ background: C.panel, border: `1px solid ${C.line}`, borderRadius: 26, boxShadow: SHADOW, overflow: "hidden", ...style }}>{children}</div>
);

const KEYWORDS = /\b(public|private|protected|class|extends|implements|return|if|else|new|const|let|this|import|from|readonly|void|for|throw)\b/g;
const TOKEN = /('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|\/\/.*$|@\w+|\b(?:public|private|protected|class|extends|implements|return|if|else|new|const|let|this|import|from|readonly|void|for|throw)\b|\b[A-Z]\w+\b)/g;
/** A small, honest syntax colouring: strings, comments, annotations, keywords and type names. */
export const Code: React.FC<{ text: string }> = ({ text }) => (
  <>
    {text.split(TOKEN).map((part, i) => {
      if (!part) return null;
      const color = /^['"]/.test(part) ? C.good : part.startsWith("//") ? "#9aa0a6" : part.startsWith("@") ? C.ai : part.match(KEYWORDS) ? C.accentInk : /^[A-Z]/.test(part) ? "#8f5400" : undefined;
      return <span key={i} style={{ color }}>{part}</span>;
    })}
  </>
);
