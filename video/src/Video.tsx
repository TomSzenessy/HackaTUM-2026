import React from "react";
import { AbsoluteFill, Audio, Sequence, getInputProps, staticFile, useCurrentFrame } from "remotion";
import { Bento, Score, Trust } from "./scenes/Finale";
import { Clones, History, Meaning, Refactor, Tests } from "./scenes/Insight";
import { End, Hook, Reveal } from "./scenes/Opening";
import { Blast, Cycles, Folders, Graph, Parse, Rules } from "./scenes/Structure";
import { Stage } from "./Stage";
import { C, CUE, MONO, POP, S, SANS, loadFonts, tween } from "./theme";
import { SmallMark } from "./Wordmark";

loadFonts();

const SCENES: [keyof typeof S, React.FC][] = [
  ["hook", Hook], ["reveal", Reveal], ["parse", Parse], ["graph", Graph], ["cycles", Cycles], ["folders", Folders],
  ["blast", Blast], ["rules", Rules], ["clones", Clones], ["refactor", Refactor], ["meaning", Meaning], ["tests", Tests],
  ["history", History], ["score", Score], ["trust", Trust], ["bento", Bento], ["end", End],
];

const Backdrop: React.FC = () => {
  const f = useCurrentFrame();
  const day = tween(f, CUE.flash - 3, 14);
  return (
    <AbsoluteFill style={{ background: C.night }}>
      <AbsoluteFill style={{ opacity: day, background: `radial-gradient(ellipse 1500px 900px at 62% 38%, #ffffff 0%, ${C.bg} 62%, #eceef2 100%)` }} />
    </AbsoluteFill>
  );
};

const Flash: React.FC = () => {
  const f = useCurrentFrame();
  const t = tween(f, CUE.flash - 2, 46);
  if (f < CUE.flash - 8 || t >= 1) return null;
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      <svg width={1920} height={1080}>
        <circle cx={960} cy={500} r={30 + 1500 * t} fill="none" stroke={C.accent} strokeWidth={46 * (1 - t)} opacity={0.55 * (1 - t)} />
      </svg>
      <AbsoluteFill style={{ background: "#fff", opacity: tween(f, CUE.flash - 8, 8) * (1 - tween(f, CUE.flash, 22)) }} />
    </AbsoluteFill>
  );
};

// When each of the 15 scored checks has been shown: the counter the audience watches fill up.
const CHECKS = [
  S.cycles[0] + 30, S.folders[0] + 60, CUE.folderMorph + 130, S.blast[0] + 30, CUE.blocked, S.clones[0] + 46, S.clones[0] + 134,
  S.refactor[0] + 40, CUE.lift[0], CUE.callouts[1], CUE.callouts[0], CUE.wave + 10, CUE.wave + 200, CUE.hot, CUE.links + 20,
];

const Hud: React.FC = () => {
  const f = useCurrentFrame();
  const show = tween(f, S.cycles[0], 24) * (1 - tween(f, S.score[0] - 8, 14));
  const mark = tween(f, S.parse[0] + 10, 24) * (1 - tween(f, S.score[0] - 8, 14));
  const done = CHECKS.filter((at) => f >= at).length;
  return (
    <AbsoluteFill style={{ fontFamily: SANS }}>
      <SmallMark size={34} style={{ position: "absolute", left: 110, top: 66, opacity: mark }} />
      <div style={{ position: "absolute", left: 110, top: 1022, display: "flex", alignItems: "center", gap: 8, opacity: show }}>
        {CHECKS.map((at, i) => {
          const t = tween(f, at, 16, POP);
          return <i key={i} style={{ width: 24, height: 10, borderRadius: 9, background: f >= at ? C.accent : "#d9dce2", transform: `scaleY(${1 + 1.2 * Math.max(0, Math.sin(Math.PI * Math.min(1, t)))})` }} />;
        })}
        <span style={{ marginLeft: 14, fontFamily: MONO, fontSize: 23, fontWeight: 600, color: C.muted, whiteSpace: "nowrap" }}>{done}/15 checks</span>
      </div>
    </AbsoluteFill>
  );
};

export const Video: React.FC = () => {
  const { silent } = getInputProps() as { silent?: boolean };
  return (
    <AbsoluteFill>
      <Backdrop />
      <Stage />
      {SCENES.map(([key, Comp]) => (
        <Sequence key={key} name={key} from={S[key][0]} durationInFrames={S[key][1] - S[key][0]}>
          <Comp />
        </Sequence>
      ))}
      <Hud />
      <Flash />
      {!silent && <Audio src={staticFile("soundtrack.wav")} />}
    </AbsoluteFill>
  );
};
