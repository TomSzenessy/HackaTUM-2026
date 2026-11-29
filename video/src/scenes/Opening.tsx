import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { FACTS } from "../data";
import { C, CUE, MONO, S, SANS, tween } from "../theme";
import { Count, Rise, Scene, Title } from "../ui";
import { Wordmark } from "../Wordmark";

const Scrim: React.FC<{ opacity: number; w?: number; h?: number }> = ({ opacity, w = 640, h = 330 }) => (
  <AbsoluteFill style={{ opacity, background: `radial-gradient(ellipse ${w}px ${h}px at 960px 540px, rgba(0,0,0,.94) 0%, rgba(0,0,0,.86) 48%, rgba(0,0,0,0) 100%)` }} />
);

export const Hook: React.FC = () => {
  const f = useCurrentFrame();
  const first = tween(f, 20, 30) * (1 - tween(f, CUE.tangle - 8, 18));
  const second = tween(f, CUE.tangle + 12, 26) * (1 - tween(f, CUE.question - 12, 16));
  const third = tween(f, CUE.question - 4, 22);
  return (
    <Scene dur={S.hook[1] - S.hook[0]} exit={14}>
      <Scrim opacity={Math.max(first, second, third)} w={third > 0.5 ? 900 : 640} />
      <div style={{ position: "absolute", top: 54, left: 70, fontFamily: MONO, fontSize: 24, color: C.nightMuted, opacity: tween(f, 40, 30) }}>
        ls1intum/Artemis · a real open-source codebase
      </div>
      <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", color: C.nightInk }}>
        {f < CUE.tangle + 14 && (
          <div style={{ textAlign: "center", opacity: first, filter: `blur(${(1 - first) * 14}px)` }}>
            <div style={{ fontSize: 210, fontWeight: 800, letterSpacing: "-0.055em", lineHeight: 1 }}>
              <Count to={FACTS.loc} at={14} dur={120} />
            </div>
            <div style={{ fontSize: 46, fontWeight: 600, marginTop: 12 }}>lines of code.</div>
            <Rise at={74} style={{ fontSize: 34, color: C.nightMuted, marginTop: 18 }}>
              <Count to={FACTS.files} at={14} dur={120} /> files. Every dot is one of them.
            </Rise>
          </div>
        )}
        {f >= CUE.tangle && f < CUE.question + 6 && (
          <div style={{ position: "absolute", textAlign: "center", opacity: second, transform: `scale(${0.94 + 0.06 * second})` }}>
            <div style={{ fontSize: 210, fontWeight: 800, letterSpacing: "-0.055em", lineHeight: 1, color: C.nightAccent }}>
              <Count to={FACTS.imports} at={CUE.tangle + 8} dur={64} />
            </div>
            <div style={{ fontSize: 46, fontWeight: 600, marginTop: 12 }}>connections between them.</div>
          </div>
        )}
        {f >= CUE.question - 6 && (
          <Title text={"Where would you\neven *start?*"} at={CUE.question - 2} size={128} color={C.nightInk} accent={C.nightAccent} stagger={3} style={{ position: "absolute", textAlign: "center" }} />
        )}
      </div>
    </Scene>
  );
};

export const Reveal: React.FC = () => {
  const f = useCurrentFrame();
  const local = (g: number) => g - S.reveal[0];
  const word = tween(f, local(CUE.wordmark), 26);
  return (
    <Scene dur={S.reveal[1] - S.reveal[0]} exit={10}>
      <Wordmark opacity={word} />
      <div style={{ position: "absolute", top: 656, width: "100%", textAlign: "center", fontFamily: SANS }}>
        <Title text="See the architecture. *Fix* *what* *matters.*" at={local(CUE.wordmark) + 14} size={66} stagger={5} />
        <Rise at={local(CUE.wordmark) + 66} style={{ marginTop: 30, fontSize: 32, fontWeight: 500, color: C.muted }}>
          Paste one GitHub link. Get the whole picture.
        </Rise>
      </div>
    </Scene>
  );
};

export const End: React.FC = () => {
  const f = useCurrentFrame();
  const local = (g: number) => g - S.end[0];
  const word = tween(f, local(CUE.final), 22);
  return (
    <AbsoluteFill style={{ fontFamily: SANS, color: C.ink }}>
      <Wordmark opacity={word} dy={-70} />
      <div style={{ position: "absolute", top: 592, width: "100%", textAlign: "center" }}>
        <Title text="See the architecture. *Fix* *what* *matters.*" at={local(CUE.final) + 8} size={64} stagger={3} />
        <Rise at={local(CUE.final) + 36} style={{ marginTop: 52, display: "flex", justifyContent: "center" }}>
          <span style={{ padding: "16px 34px", borderRadius: 999, background: C.ink, color: "#fff", fontSize: 28, fontWeight: 600 }}>HackaTUM 2026 · CHECK24 “Visualise and judge a codebase”</span>
        </Rise>
      </div>
      <Rise at={local(CUE.final) + 48} style={{ position: "absolute", bottom: 46, width: "100%", textAlign: "center", fontFamily: MONO, fontSize: 22, color: C.muted }}>
        Every number: one real run on ls1intum/Artemis @ {FACTS.sha}
      </Rise>
    </AbsoluteFill>
  );
};
