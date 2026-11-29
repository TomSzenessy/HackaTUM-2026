// Copied code, the refactor planner, meaning, test reach and Git history.
import React from "react";
import { useCurrentFrame } from "remotion";
import { D, FACTS, LAYOUT } from "../data";
import { C, CUE, MONO, PALETTE, S, TRAVEL, mix, tween } from "../theme";
import { Card, Chip, Code, Count, Head, Pop, Rise, Scene, Stat } from "../ui";

const len = (k: keyof typeof S) => S[k][1] - S[k][0];
const local = (k: keyof typeof S, g: number) => g - S[k][0];

export const Clones: React.FC = () => {
  const f = useCurrentFrame();
  const merge = local("clones", CUE.merge);
  const m = tween(f, merge - 10, 34, TRAVEL);
  const scan = tween(f, 44, 96);
  const spread = [[-60, 0], [40, 150], [140, 300]];
  return (
    <Scene dur={len("clones")}>
      <Head group="code" title={"Spots\n*copy-paste.*"} accent={C.ai} method="syntax-shape fingerprints of every method" size={96} />
      <Stat at={42} style={{ position: "absolute", left: 110, top: 540 }} size={140} color={C.ai} value={<Count to={D.story.copies.lines} at={42} dur={90} />} label={`duplicated lines in ${D.story.copies.groups} groups`} />
      <Chip at={132} size={30} color={C.watchInk} bg={C.watchSoft} style={{ position: "absolute", left: 110, top: 810 }}>
        + {D.story.copies.names} type names defined more than once
      </Chip>
      {[2, 1, 0].map((k) => {
        const preset = D.code.presets[k];
        const x = mix(900 + spread[k][0] + 20, 960, m), y = mix(120 + spread[k][1], 240, m);
        return (
          <Rise key={k} at={6 + k * 12} y={60} style={{ position: "absolute", left: x, top: y, width: 820, opacity: k === 0 ? 1 : 1 - 0.96 * tween(f, merge + 14, 12) }}>
            <Card style={{ borderColor: f > merge + 24 && k === 0 ? C.good : C.line, borderWidth: f > merge + 24 && k === 0 ? 4 : 1 }}>
              <div style={{ padding: "11px 22px", background: C.soft, fontFamily: MONO, fontSize: 21, fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden" }}>{preset.name}</div>
              <div style={{ padding: "8px 0", height: m > 0.5 ? 520 : 430, overflow: "hidden" }}>
                {preset.lines.slice(0, 18).map((l, i) => {
                  const same = scan * 20 > i + k * 1.2;
                  return (
                    <div key={i} style={{ display: "flex", fontFamily: MONO, fontSize: 17, lineHeight: "30px", whiteSpace: "pre", background: same ? C.aiSoft : undefined }}>
                      <span style={{ width: 54, textAlign: "right", paddingRight: 16, color: C.muted }}>{39 + i}</span>
                      <Code text={l.replace(/NotificationChannelOption\./g, "").slice(0, 71)} />
                    </div>
                  );
                })}
              </div>
            </Card>
          </Rise>
        );
      })}
      <div style={{ position: "absolute", left: 1090, top: 800 }}>
        <Pop at={merge + 22}>
          <div style={{ background: C.good, color: "#fff", borderRadius: 999, padding: "20px 38px", fontSize: 44, fontWeight: 800, boxShadow: "0 18px 50px rgba(30,142,62,.35)", whiteSpace: "nowrap" }}>
            3 copies → 1 · −{D.story.copies.saved} lines
          </div>
        </Pop>
      </div>
    </Scene>
  );
};

const LINE = 9.9;

/** A line of real code drawn as its shape: indentation and length. Readable at projector distance, unlike tiny text. */
const Bar: React.FC<{ text: string; color: string; h: number; scale?: number }> = ({ text, color, h, scale = 4.1 }) => {
  const body = text.trim();
  const indent = text.length - text.trimStart().length;
  if (!body) return null;
  return <div style={{ position: "absolute", left: indent * scale, top: h * 0.2, width: Math.min(body.length * scale, 400 - indent * scale), height: h * 0.6, borderRadius: 9, background: color }} />;
};

export const Refactor: React.FC = () => {
  const f = useCurrentFrame();
  const lifts = CUE.lift.map((l) => local("refactor", l));
  const t1 = tween(f, lifts[0], 36, TRAVEL), t2 = tween(f, lifts[1], 32, TRAVEL);
  const { before, after, blocks } = D.story.refactor;
  const score = Math.round(mix(mix(before, before - blocks[0].points, t1), after, t2));
  const ok = score <= after;
  const ring = ok ? C.good : C.bad;
  const { lines, from } = D.code.editor;
  const blockOf = (n: number) => blocks.findIndex((b) => n >= b.from && n <= b.to);
  const tint = [C.accent, C.ai];
  const calls = ["this.extracted1();", "this.extracted2(athenaResults);"];
  // rows of the original method; an extracted block collapses into the one call that replaces it
  let y = 0;
  const rows = lines.map((text, i) => {
    const n = from + i, b = blockOf(n), t = b === 0 ? t1 : b === 1 ? t2 : 0;
    const first = b >= 0 && n === blocks[b].from;
    const h = b < 0 ? LINE : first ? mix(LINE, 34, t) : LINE * (1 - t);
    const row = { n, b, t, first, y, h, text };
    y += h;
    return row;
  });
  return (
    <Scene dur={len("refactor")}>
      <Head group="code" title={"Then *plans*\nthe refactor."} accent={C.ai} method="cognitive complexity + extract-method planner" size={90} />
      <div style={{ position: "absolute", left: 110, top: 500, display: "flex", alignItems: "center", gap: 44 }}>
        <svg width={280} height={280} viewBox="0 0 280 280">
          <circle cx={140} cy={140} r={118} fill="none" stroke="#e4e6eb" strokeWidth={26} />
          <circle cx={140} cy={140} r={118} fill="none" stroke={ring} strokeWidth={26} strokeLinecap="round" strokeDasharray={741} strokeDashoffset={741 * (1 - (score / 60) * tween(f, 26, 50))} transform="rotate(-90 140 140)" />
          <text x={140} y={172} textAnchor="middle" fontSize={100} fontWeight={800} fill={C.ink} style={{ letterSpacing: "-0.05em" }}>{score}</text>
        </svg>
        <div style={{ fontSize: 36, fontWeight: 700, lineHeight: 1.35 }}>
          {ok ? <span style={{ color: C.good }}>✓ within the limit</span> : <span style={{ color: C.bad }}>too hard to read</span>}
          <div style={{ color: C.muted, fontWeight: 500, fontSize: 29 }}>difficulty score · limit 15</div>
        </div>
      </div>
      {blocks.map((b, i) => (
        <Rise key={b.from} at={lifts[i] - 40} style={{ position: "absolute", left: 110, top: 830 + i * 82, display: "flex", gap: 18, alignItems: "center", whiteSpace: "nowrap" }}>
          <span style={{ width: 48, height: 48, borderRadius: 99, background: tint[i], color: "#fff", display: "grid", placeItems: "center", fontSize: 25, fontWeight: 700 }}>{i + 1}</span>
          <div style={{ fontSize: 32, fontWeight: 700 }}>Move lines {b.from}–{b.to} out <span style={{ color: C.muted, fontWeight: 500, fontSize: 28 }}>· −{b.points} points</span></div>
        </Rise>
      ))}
      <Rise at={0} y={60} style={{ position: "absolute", left: 900, top: 64, width: 480 }}>
        <Card>
          <div style={{ padding: "14px 24px", background: C.soft, fontFamily: MONO, fontSize: 21, fontWeight: 600 }}>ngOnInit() · {D.code.editor.file.replace(".component.ts", "")}</div>
          <div style={{ position: "relative", height: Math.max(0, y) + 24 }}>
            {rows.map((r) => (
              <div key={r.n} style={{ position: "absolute", top: r.y + 12, left: 28, right: 20, height: r.h, overflow: "hidden" }}>
                {r.first && r.t > 0.4 ? (
                  <div style={{ margin: "1px 0", height: 32, borderRadius: 9, background: r.b ? C.aiSoft : C.accentSoft, color: r.b ? C.ai : C.accentInk, fontFamily: MONO, fontSize: 19, fontWeight: 600, paddingLeft: 14, lineHeight: "32px", whiteSpace: "nowrap", opacity: tween(r.t, 0.6, 0.4) }}>
                    {calls[r.b]}
                  </div>
                ) : (
                  <div style={{ position: "relative", height: LINE, opacity: r.b >= 0 ? 1 - r.t : tween(f, 10 + (r.n - from) * 0.8, 14) }}>
                    <Bar text={r.text} h={LINE} color={r.b >= 0 && f > r.b * 50 + 80 ? tint[r.b] : "#c4c9d2"} />
                  </div>
                )}
              </div>
            ))}
          </div>
        </Card>
      </Rise>
      {blocks.map((b, i) => (
        <Rise key={`needs-${b.from}`} at={local("refactor", CUE.pass) + 34 + i * 30} style={{ position: "absolute", left: 1424, top: i === 0 ? 662 : 958, fontFamily: MONO, fontSize: 25, fontWeight: 600, color: tint[i], whiteSpace: "nowrap" }}>
          needs: {b.needs}
        </Rise>
      ))}
      {blocks.map((b, i) => {
        const at = lifts[i], t = tween(f, at, 40, TRAVEL);
        if (f < at) return null;
        const x = mix(900, 1424, t), top = mix(64 + 56 + (b.from - from) * LINE, i === 0 ? 170 : 750, t);
        const body = lines.slice(b.from - from, b.to - from + 1);
        const lh = mix(LINE, i === 0 ? 7.6 : 13, t);
        const left = Math.min(...body.filter((l) => l.trim()).map((l) => l.length - l.trimStart().length));
        return (
          <div key={b.from} style={{ position: "absolute", left: x, top, width: mix(480, 420, t), transform: `rotate(${Math.sin(Math.PI * t) * (i ? -2.5 : 3)}deg) scale(${1 + 0.05 * Math.sin(Math.PI * t)})` }}>
            <Card style={{ borderColor: tint[i], borderWidth: 3 }}>
              <div style={{ padding: "12px 22px", background: i === 0 ? C.accentSoft : C.aiSoft, color: i === 0 ? C.accentInk : C.ai, fontSize: 26, fontWeight: 700, whiteSpace: "nowrap" }}>
                {/* a new method still over the limit is not presented as finished */}
                New method {i + 1} · {b.score > 15 ? `${b.score}: split next` : `scores ${b.score}`}
              </div>
              <div style={{ position: "relative", height: body.length * lh + 24 }}>
                {body.map((l, k) => (
                  <div key={k} style={{ position: "absolute", top: 12 + k * lh, left: 24, height: lh }}>
                    <Bar text={l.slice(left)} h={lh} color={tint[i]} scale={mix(4.1, 3.8, t)} />
                  </div>
                ))}
              </div>
            </Card>
          </div>
        );
      })}
    </Scene>
  );
};

export const Meaning: React.FC = () => {
  const f = useCurrentFrame();
  const calls = CUE.callouts.map((c) => local("meaning", c));
  const quiet = 1 - tween(f, calls[0] - 10, 20);
  const moved = D.misplacedFiles.slice(0, 3);
  const cards = [
    { n: D.story.meaning.misplaced, label: "files in the wrong folder", how: "neighbours and imports agree", color: C.bad },
    { n: D.story.meaning.outliers, label: "methods that don't belong", how: "unlike the rest of their class", color: C.ai },
    { n: D.story.meaning.bridges, more: D.story.meaning.bridgesCapped, label: "hidden bridges", how: `across modules, up to ${(100 * D.story.meaning.closest).toFixed(1)}% alike`, color: C.accent },
    { n: D.story.meaning.gaps, more: D.story.meaning.gapsCapped, label: "docs-to-code gaps", how: `${D.story.meaning.sections.toLocaleString("en-US")} doc sections matched`, color: C.watchInk },
  ];
  return (
    <Scene dur={len("meaning")}>
      <Head group="order" title={"Understands\n*meaning.*"} accent={C.accent} method="embeddings of files, methods and docs" size={96} />
      <div style={{ position: "absolute", left: 110, top: 495, width: 640, display: "flex", flexDirection: "column", gap: 14 }}>
        {cards.map((c, i) => (
          <Rise key={c.label} at={calls[i]} y={24}>
            <Card style={{ display: "flex", alignItems: "center", gap: 24, padding: "15px 28px" }}>
              <div style={{ width: 146, fontSize: 62, fontWeight: 800, letterSpacing: "-0.05em", color: c.color, textAlign: "right" }}><Count to={c.n} at={calls[i]} dur={36} suffix={c.more ? "+" : ""} /></div>
              <div>
                <div style={{ fontSize: 30, fontWeight: 700 }}>{c.label}</div>
                <div style={{ fontSize: 25, color: C.muted, fontWeight: 500 }}>{c.how}</div>
              </div>
            </Card>
          </Rise>
        ))}
      </div>
      {D.topics.map((t, i) => (
        <div key={t.name} style={{ position: "absolute", left: t.x, top: t.y, opacity: quiet }}>
          <Pop at={local("meaning", CUE.topics) + i * 6}>
            <div style={{ position: "absolute", transform: "translate(-50%,-50%)", whiteSpace: "nowrap", padding: "7px 16px", borderRadius: 999, background: "rgba(255,255,255,.93)", border: `2px solid ${PALETTE[t.c]}`, fontSize: 21, fontWeight: 700, boxShadow: "0 8px 24px rgba(0,0,0,.14)" }}>{t.name}</div>
          </Pop>
        </div>
      ))}
      {f >= calls[0] && f < calls[1] + 20 && moved.map((file, i) => {
        const t = tween(f, calls[0] + i * 4, 20);
        const x = LAYOUT.meaning[file * 2], y = LAYOUT.meaning[file * 2 + 1];
        const pulse = (f - calls[0] + i * 9) % 30 / 30;
        return (
          <svg key={file} width={1920} height={1080} style={{ position: "absolute", opacity: t * (1 - tween(f, calls[1], 18)) }}>
            <circle cx={x} cy={y} r={14 + 40 * pulse} fill="none" stroke={C.bad} strokeWidth={4 * (1 - pulse)} />
          </svg>
        );
      })}
      <Rise at={60} style={{ position: "absolute", left: 1300, top: 56, transform: "translateX(-50%)", fontSize: 28, fontWeight: 700, color: C.muted, whiteSpace: "nowrap" }}>
        Meaning map · {D.story.meaning.topics} topics found, none hand-labelled
      </Rise>
    </Scene>
  );
};

export const Tests: React.FC = () => {
  const f = useCurrentFrame();
  const wave = local("tests", CUE.wave);
  const t = D.story.tests;
  return (
    <Scene dur={len("tests")}>
      <Head group="safety" title={"Knows what\n*nobody tests.*"} accent={C.bad} method={`test reach traced from ${FACTS.tests.toLocaleString("en-US")} test files`} size={86} />
      <Stat at={wave + 4} style={{ position: "absolute", left: 110, top: 505 }} size={170} color={C.bad} value={<Count to={t.untested} at={wave + 4} dur={64} />} label={`of ${t.testable.toLocaleString("en-US")} code files that no test reaches`} />
      <div style={{ position: "absolute", left: 110, top: 790, display: "flex", flexDirection: "column", gap: 14, alignItems: "flex-start" }}>
        <Chip at={wave + 176} size={30} color={C.good} bg={C.goodSoft}>{t.percent}% reached by a test</Chip>
        <Chip at={wave + 198} size={30} color={C.accentInk} bg={C.accentSoft}>+ docs coverage: {t.docs}%</Chip>
      </div>
      <Rise at={wave + 80} y={-30} style={{ position: "absolute", left: 820, top: 62, width: 956 }}>
        <Card style={{ borderColor: C.bad, borderWidth: 3, padding: "20px 30px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 30, fontWeight: 700 }}>
            <span style={{ fontFamily: MONO }}>ExamResource.java</span>
            <span style={{ color: C.bad }}>{t.changes} changes · no test imports it</span>
          </div>
          <Rise at={wave + 120} style={{ marginTop: 12, fontSize: 25, color: C.muted, display: "flex", gap: 14, alignItems: "center", whiteSpace: "nowrap" }}>
            <b style={{ color: C.ink }}>Writes the test cases:</b>
            <span style={{ fontFamily: MONO, fontSize: 23, background: C.soft, borderRadius: 8, padding: "5px 12px", color: C.ink }}>{t.condition}</span>
            <span>true & false</span>
          </Rise>
        </Card>
      </Rise>
    </Scene>
  );
};

export const History: React.FC = () => {
  const f = useCurrentFrame();
  const links = local("history", CUE.links);
  const { x10, y15 } = D.scatter;
  const a = tween(f, 18, 30) * (1 - tween(f, links - 24, 16));
  const found = tween(f, local("history", CUE.hot), 24);
  const maxMonth = Math.max(...D.monthly.map((m) => m.commits));
  return (
    <Scene dur={len("history")}>
      {f < links - 10 ? (
        <div style={{ opacity: 1 - tween(f, links - 20, 10) }}>
          <Head group="history" title={"Reads the\n*history.*"} accent={C.bad} method="churn × complexity over 2,000 commits" size={96} />
          <Stat at={local("history", CUE.hot) - 6} style={{ position: "absolute", left: 110, top: 545 }} size={170} color={C.bad} value={<Count to={D.story.history.hotspots} at={local("history", CUE.hot) - 6} dur={64} />} label={<>hotspots: hard to read <i>and</i><br />changing all the time</>} />
        </div>
      ) : (
        <>
          <Head group="history" title={"Finds *invisible*\nlinks."} accent={C.ai} method="files that change together, with no import" at={links - 24} size={84} />
          <Stat at={links + 16} style={{ position: "absolute", left: 110, top: 482 }} size={130} color={C.ai} value={<Count to={D.story.history.hidden} at={links + 16} dur={54} />} label="hidden pairs nothing warns you about" />
          <Rise at={links + 96} style={{ position: "absolute", left: 110, top: 706, width: 660 }}>
            <Card style={{ padding: "22px 28px" }}>
              <div style={{ fontSize: 31, fontWeight: 700 }}>{FACTS.aiCommits} commits declare AI help</div>
              <div style={{ display: "flex", alignItems: "flex-end", gap: 10, height: 92, marginTop: 12 }}>
                {D.monthly.map((m, i) => {
                  const g = tween(f, links + 110 + i * 5, 26);
                  return (
                    <div key={m.month} style={{ flex: 1, height: `${(m.commits / maxMonth) * 100 * g}%`, background: "#c9cdd4", borderRadius: 6, display: "flex", flexDirection: "column", justifyContent: "flex-end", overflow: "hidden" }}>
                      <div style={{ height: `${Math.max(6, (m.ai_commits / m.commits) * 100 * 2.4)}%`, background: C.ai }} />
                    </div>
                  );
                })}
              </div>
              <div style={{ marginTop: 14, fontSize: 25, color: C.muted, fontWeight: 600 }}>
                {Object.entries(D.aiTools).map(([k, v]) => `${k} ${v}`).join("  ·  ")}
              </div>
            </Card>
          </Rise>
          <div style={{ position: "absolute", left: 110, top: 946, display: "flex", gap: 12 }}>
            {["Commit topics", "Before / after diff", "Time machine: any commit"].map((t, i) => (
              <Chip key={t} at={links + 176 + i * 14} size={25}>{t}</Chip>
            ))}
          </div>
        </>
      )}
      {D.story.history.top.map((h, i) => (
        <div key={h.file} style={{ position: "absolute", left: LAYOUT.scatter[h.file * 2] - 18, top: LAYOUT.scatter[h.file * 2 + 1], opacity: a }}>
          <Pop at={local("history", CUE.hot) + 44 + i * 24}>
            <div style={{ position: "absolute", transform: "translate(-100%,-50%)", whiteSpace: "nowrap", padding: "6px 15px", borderRadius: 999, background: "rgba(255,255,255,.95)", border: `2px solid ${C.bad}`, boxShadow: "0 6px 20px rgba(0,0,0,.12)", fontFamily: MONO, fontSize: 21, fontWeight: 600 }}>{h.name}</div>
          </Pop>
        </div>
      ))}
      <svg width={1920} height={1080} style={{ position: "absolute", opacity: a }}>
        <rect x={x10} y={170} width={1810 - x10} height={y15 - 170} rx={18} fill={C.bad} fillOpacity={0.07} stroke={C.bad} strokeOpacity={0.4} strokeWidth={2} strokeDasharray="10 8" />
        <path d="M 835 170 L 835 975 L 1810 975" fill="none" stroke={C.muted} strokeWidth={2.5} />
        <text x={1810} y={1018} textAnchor="end" fontSize={24} fontWeight={600} fill={C.muted}>changes in Git →</text>
        <text x={810} y={170} fontSize={24} fontWeight={600} fill={C.muted} transform="rotate(-90 810 170)" textAnchor="end">difficulty →</text>
        <text x={1785} y={215} textAnchor="end" fontSize={34} fontWeight={800} fill={C.bad} opacity={found}>where bugs appear</text>
      </svg>
    </Scene>
  );
};
