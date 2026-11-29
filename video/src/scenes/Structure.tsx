// Reading, import graph, circles, folder boundaries, blast radius and architecture rules.
import React from "react";
import { useCurrentFrame } from "remotion";
import { D, FACTS, LAYOUT } from "../data";
import { C, CUE, MONO, PALETTE, S, mix, tween } from "../theme";
import { Card, Chip, Code, Count, Head, Pop, Rise, Scene, Stat } from "../ui";

const len = (k: keyof typeof S) => S[k][1] - S[k][0];
const local = (k: keyof typeof S, g: number) => g - S[k][0];

const LANGUAGES = ["Java", "TypeScript", "TSX", "JavaScript", "Vue", "Svelte", "Python", "Go", "Rust", "C#", "Kotlin", "Scala", "PHP", "Ruby", "C", "C++", "Swift", "Dart"];

type Node = { id: string; x: number; y: number; label: string; kind: string; parent?: string };
const TREE: Node[] = [
  { id: "c", x: 450, y: 40, label: "User", kind: "class" },
  { id: "a", x: 90, y: 160, label: "@Entity", kind: "annotation", parent: "c" },
  { id: "s", x: 325, y: 160, label: "AbstractAuditingEntity", kind: "extends", parent: "c" },
  { id: "i", x: 585, y: 160, label: "Participant", kind: "implements", parent: "c" },
  { id: "b", x: 810, y: 160, label: "body", kind: "class_body", parent: "c" },
  { id: "f", x: 480, y: 300, label: "login", kind: "field", parent: "b" },
  { id: "m", x: 650, y: 300, label: "getName()", kind: "method", parent: "b" },
  { id: "n", x: 850, y: 300, label: "displayName()", kind: "method", parent: "b" },
  { id: "x", x: 640, y: 420, label: "name.isEmpty() ? :", kind: "+1 complexity", parent: "n" },
  { id: "y", x: 850, y: 420, label: "return", kind: "statement", parent: "n" },
];

export const Parse: React.FC = () => {
  const f = useCurrentFrame();
  const scan = tween(f, 30, 190);
  return (
    <Scene dur={len("parse")}>
      <Head group="read" title={"Reads *18*\nlanguages."} method="tree-sitter syntax trees, parsed on every core" size={96} />
      <div style={{ position: "absolute", left: 110, top: 535, width: 680, display: "flex", flexWrap: "wrap", gap: 13 }}>
        {LANGUAGES.map((l, i) => (
          <Chip key={l} at={local("parse", CUE.chips) + i * 6} size={25}>
            <i style={{ width: 11, height: 11, borderRadius: 9, background: PALETTE[i % 12] }} />
            {l}
          </Chip>
        ))}
      </div>
      <Rise at={216} style={{ position: "absolute", left: 110, top: 860, fontSize: 34, fontWeight: 700 }}>
        <Count to={FACTS.methods} at={218} dur={60} /> methods <span style={{ color: C.muted, fontWeight: 500 }}>understood in Artemis alone</span>
      </Rise>
      <Rise at={8} y={50} style={{ position: "absolute", left: 880, top: 120, width: 930 }}>
        <Card>
          <div style={{ padding: "14px 26px", background: C.soft, fontFamily: MONO, fontSize: 19, fontWeight: 600 }}>account/domain/{D.code.user.file}</div>
          <div style={{ padding: "18px 0", position: "relative" }}>
            {D.code.user.lines.map((l, i) => (
              <div key={i} style={{ display: "flex", fontFamily: MONO, fontSize: 18.2, lineHeight: "38px", whiteSpace: "pre", background: scan * 6.6 > i && scan * 6.6 < i + 1.4 ? C.accentSoft : undefined }}>
                <span style={{ width: 76, flexShrink: 0, textAlign: "right", paddingRight: 24, color: C.muted }}>{64 + i}</span>
                <Code text={l} />
              </div>
            ))}
          </div>
        </Card>
      </Rise>
      <div style={{ position: "absolute", left: 880, top: 520, width: 930, height: 480 }}>
        <svg width={930} height={480} style={{ position: "absolute", overflow: "visible" }}>
          {TREE.filter((n) => n.parent).map((n, i) => {
            const p = TREE.find((q) => q.id === n.parent)!;
            const t = tween(f, 56 + i * 13, 24);
            return <path key={n.id} d={`M${p.x},${p.y + 28} C${p.x},${p.y + 80} ${n.x},${n.y - 80} ${n.x},${n.y - 28}`} fill="none" stroke={C.accent} strokeWidth={3} strokeOpacity={0.45} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - t} />;
          })}
        </svg>
        {TREE.map((n, i) => (
          <Pop key={n.id} at={48 + i * 13} style={{ position: "absolute", left: n.x, top: n.y, width: 0, height: 0 }}>
            <div style={{ position: "absolute", transform: "translate(-50%,-50%)", background: n.id === "c" ? C.accent : C.panel, color: n.id === "c" ? "#fff" : C.ink, border: `2px solid ${n.id === "x" ? C.ai : n.id === "c" ? C.accent : C.line}`, borderRadius: 16, padding: "8px 18px", textAlign: "center", whiteSpace: "nowrap", boxShadow: "0 8px 24px rgba(0,0,0,.08)" }}>
              <div style={{ fontFamily: MONO, fontSize: 20, fontWeight: 600 }}>{n.label}</div>
              <div style={{ fontSize: 18, color: n.id === "c" ? "rgba(255,255,255,.8)" : n.id === "x" ? C.ai : C.muted, fontWeight: 600 }}>{n.kind}</div>
            </div>
          </Pop>
        ))}
      </div>
    </Scene>
  );
};

const Tag: React.FC<{ at: number; x: number; y: number; children: React.ReactNode; color?: string; size?: number }> = ({ at, x, y, children, color = C.ink, size = 20 }) => (
  <div style={{ position: "absolute", left: x, top: y }}>
    <Pop at={at}>
      <div style={{ position: "absolute", transform: "translate(-50%,-50%)", whiteSpace: "nowrap", padding: "6px 15px", borderRadius: 999, background: "rgba(255,255,255,.94)", border: `1px solid ${C.line}`, boxShadow: "0 6px 20px rgba(0,0,0,.12)", fontSize: size, fontWeight: 700, color }}>
        {children}
      </div>
    </Pop>
  </div>
);

export const Graph: React.FC = () => (
  <Scene dur={len("graph")}>
    <Head group="structure" title={"Maps the\nwiring."} method="imports resolved to real files and lines" size={96} />
    <Stat at={20} style={{ position: "absolute", left: 110, top: 545 }} size={150} color={C.accent} value={<Count to={FACTS.imports} at={20} dur={100} />} label={<>imports between {FACTS.modules} modules</>} />
    {/* the two biggest modules sit side by side: the second name moves right so it does not cover the first */}
    {D.moduleLabels.slice(0, 7).map((m, i) => (
      <Tag key={m.name} at={CUE.labels - S.graph[0] + i * 14} x={m.x + (m.name.startsWith("programming") ? 34 : 0)} y={m.y} size={23}>{m.name}</Tag>
    ))}
  </Scene>
);

const Swap: React.FC<{ from: number; to: number; children: React.ReactNode }> = ({ from, to, children }) => {
  const f = useCurrentFrame();
  const out = tween(f, to - 12, 12);
  if (f < from || f >= to) return null;
  return <div style={{ opacity: 1 - out, transform: `translateY(${-14 * out}px)`, filter: out > 0.01 ? `blur(${8 * out}px)` : undefined }}>{children}</div>;
};

const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];

export const Cycles: React.FC = () => {
  const f = useCurrentFrame();
  const snips = CUE.snips.map((s) => local("cycles", s));
  const cut = snips.filter((s) => f >= s).length;
  const gone = local("cycles", CUE.gone);
  const { loops, largest, files, imports, cuts } = D.story.cycles;
  const depth = D.cycle.depth;
  const second = snips[0] - 22;
  return (
    <Scene dur={len("cycles")}>
      <Swap from={0} to={second}>
        <Head group="structure" title={"Finds the\n*loops.*"} accent={C.bad} method="Tarjan strongly connected components" size={96} />
        <Stat at={8} style={{ position: "absolute", left: 110, top: 545 }} size={170} color={C.bad} value={<Count to={loops} at={8} dur={30} />} label={<>dependency circles.<br />The largest traps <b style={{ color: C.ink }}>{largest.toLocaleString("en-US")} files</b>.</>} />
      </Swap>
      <Swap from={second} to={gone - 8}>
        <Head group="structure" title={`Cut just\n*${WORDS[cuts] ?? cuts}.*`} accent={C.watch} method={`one circle of ${files} files`} size={120} at={-6} />
        <div style={{ position: "absolute", left: 110, top: 580, display: "flex", alignItems: "baseline", gap: 22 }}>
          <span style={{ fontSize: 230, fontWeight: 800, letterSpacing: "-0.05em", color: C.watch, lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>{cut}</span>
          <span style={{ fontSize: 60, fontWeight: 700, color: C.muted }}>/ {imports} imports</span>
        </div>
      </Swap>
      <Swap from={gone - 10} to={len("cycles") + 20}>
        <Head group="structure" title={"Loop.\n*Gone.*"} accent={C.good} method={`checked: no loop left, ${depth} clean layers`} size={150} at={gone - 20} />
      </Swap>
      {Array.from({ length: depth }, (_, l) => (
        <Rise key={l} at={gone + 6 + l * 2} style={{ position: "absolute", left: 860 + (920 * l) / (depth - 1) - 40, top: 1000, width: 80, textAlign: "center", fontFamily: MONO, fontSize: 22, fontWeight: 600, color: C.muted }}>
          {l + 1}
        </Rise>
      ))}
      <Rise at={gone + 12} style={{ position: "absolute", left: 1170, top: 96, width: 300, textAlign: "center", fontSize: 28, fontWeight: 700, color: C.muted }}>
        one direction only →
      </Rise>
    </Scene>
  );
};

export const Folders: React.FC = () => {
  const f = useCurrentFrame();
  const morph = local("folders", CUE.folderMorph);
  const best = tween(f, morph + 44, 50);
  return (
    <Scene dur={len("folders")}>
      <Head group="structure" title={"Do your folders\ntell the *truth?*"} method="Newman modularity vs. Louvain clustering" />
      {[
        { label: "Your folders", value: D.story.modularity.declared, width: D.story.modularity.declared / D.story.modularity.best, color: C.accent, at: 54 },
        { label: "How the imports really cluster", value: D.story.modularity.best, width: 1, color: C.ink, at: morph + 44 },
      ].map((bar, i) => (
        <Rise key={bar.label} at={bar.at} style={{ position: "absolute", left: 110, top: 520 + i * 130, width: 640 }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 28, fontWeight: 700, marginBottom: 12 }}>
            <span>{bar.label}</span>
            <span style={{ fontVariantNumeric: "tabular-nums", color: bar.color }}>{(bar.value * tween(f, bar.at, 40)).toFixed(2)}</span>
          </div>
          <div style={{ height: 22, borderRadius: 99, background: "#e4e6eb" }}>
            <div style={{ height: 22, borderRadius: 99, background: bar.color, width: `${bar.width * 100 * (i ? best : tween(f, bar.at, 40))}%` }} />
          </div>
        </Rise>
      ))}
      <Chip at={morph + 128} size={30} color={C.watchInk} bg={C.watchSoft} style={{ position: "absolute", left: 110, top: 820 }}>
        Only {Math.round(D.story.cohesion)}% of imports stay inside their module
      </Chip>
      <div style={{ opacity: 1 - tween(f, morph - 4, 14) }}>
        <Tag at={30} x={1290} y={58} size={28}>Grouped by folder</Tag>
      </div>
      {f > morph && <Tag at={morph + 36} x={1290} y={58} size={28} color={C.accentInk}>Grouped by who really talks to whom</Tag>}
    </Scene>
  );
};

export const Blast: React.FC = () => {
  const f = useCurrentFrame();
  const { totals, share } = D.story.blast;
  const hops = CUE.hops.map((h) => local("blast", h));
  let value = 0;
  hops.forEach((at, i) => { value = mix(value, totals[i], tween(f, at, 32)); });
  const hop = hops.filter((h) => f >= h).length;
  return (
    <Scene dur={len("blast")}>
      <Head group="structure" title={"Change one file.\nSee what it *hits.*"} accent={C.bad} method="blast radius over every transitive importer" />
      <Rise at={24} style={{ position: "absolute", left: 110, top: 500 }}>
        <div style={{ fontSize: 220, fontWeight: 800, letterSpacing: "-0.055em", lineHeight: 1, color: C.bad, fontVariantNumeric: "tabular-nums" }}>{Math.round(value).toLocaleString("en-US")}</div>
        <div style={{ fontSize: 34, fontWeight: 600, marginTop: 8 }}>files depend on it <span style={{ color: C.muted, fontWeight: 500 }}>· {hop === 0 ? "direct" : `${hop === 5 ? "5+" : hop} hop${hop > 1 ? "s" : ""} away`}</span></div>
      </Rise>
      <Chip at={local("blast", CUE.hops[4]) + 34} size={30} color={C.bad} bg={C.badSoft} style={{ position: "absolute", left: 110, top: 860 }}>
        {share}% of the codebase · ranked with PageRank
      </Chip>
      <Tag at={10} x={1290} y={522} size={28} color={C.bad}><span style={{ fontFamily: MONO }}>User.java</span></Tag>
    </Scene>
  );
};

const SOURCES = ["ArchUnit", "ESLint", "Biome", "dependency-cruiser", "Nx", "import-linter", "Tach", "CMake", "Bazel", "Workspaces", "Go internal/", "Markdown docs"];

export const Rules: React.FC = () => {
  const f = useCurrentFrame();
  const hit = local("rules", CUE.blocked);
  const draw = tween(f, hit - 40, 40);
  const shake = f >= hit ? Math.sin((f - hit) * 1.4) * 14 * (1 - tween(f, hit, 26)) : 0;
  return (
    <Scene dur={len("rules")}>
      <Head group="structure" title={"Enforces\n*your own* rules."} method="read from the repo, checked on every import" />
      <div style={{ position: "absolute", left: 110, top: 500, width: 640, display: "flex", flexWrap: "wrap", gap: 12 }}>
        {SOURCES.map((s, i) => (
          <Chip key={s} at={local("rules", CUE.ruleChips) + i * 7} size={25}>{s}</Chip>
        ))}
      </div>
      <Rise at={138} style={{ position: "absolute", left: 110, top: 820, fontSize: 38, fontWeight: 700 }}>
        {D.story.rules.enforceable} enforceable rules found.
      </Rise>
      <Rise at={hit + 20} style={{ position: "absolute", left: 110, top: 878, fontSize: 38, fontWeight: 700, color: C.bad }}>
        {D.story.rules.violations} imports break them.
      </Rise>
      <svg width={1920} height={1080} style={{ position: "absolute" }}>
        <path d="M 1150 580 C 1300 395, 1520 400, 1648 540" fill="none" stroke={C.bad} strokeWidth={9} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - draw} opacity={draw > 0 ? 1 : 0} />
        {draw > 0.97 && <path d="M 1613 531 L 1650 542 L 1646 503" fill="none" stroke={C.bad} strokeWidth={9} strokeLinecap="round" strokeLinejoin="round" />}
      </svg>
      <Tag at={22} x={1050} y={905} size={28} color={C.accentInk}>core</Tag>
      <Tag at={34} x={1755} y={790} size={28} color={C.bad}>iris internals</Tag>
      <Tag at={46} x={1500} y={902} size={26} color={C.good}>✓ iris/api · the front door</Tag>
      <div style={{ position: "absolute", left: 1405 + shake, top: 440 }}>
        <Pop at={hit} dur={18}>
          <svg width={110} height={110} viewBox="0 0 110 110"><circle cx={55} cy={55} r={52} fill={C.bad} stroke="#fff" strokeWidth={6} /><path d="M36 36 L74 74 M74 36 L36 74" stroke="#fff" strokeWidth={11} strokeLinecap="round" /></svg>
        </Pop>
      </div>
      <Chip at={hit + 116} size={26} color={C.bad} bg={C.badSoft} style={{ position: "absolute", left: 880, top: 346 }}>
        Every break: the file, the line and the rule
      </Chip>
      <Rise at={hit + 48} y={44} style={{ position: "absolute", left: 880, top: 96, width: 930 }}>
        <Card>
          <div style={{ padding: "12px 26px", background: C.soft, fontFamily: MONO, fontSize: 18, fontWeight: 600, display: "flex", justifyContent: "space-between" }}>
            <span>{D.code.rest.file}</span><span style={{ color: C.bad }}>line 22</span>
          </div>
          <div style={{ padding: "10px 0" }}>
            {D.code.rest.lines.slice(1, 4).map((l, i) => {
              const n = D.code.rest.from + 1 + i;
              const bad = D.code.rest.bad.includes(n);
              return (
                <div key={n} style={{ display: "flex", fontFamily: MONO, fontSize: 19, lineHeight: "34px", whiteSpace: "pre", background: bad ? C.badSoft : undefined }}>
                  <span style={{ width: 66, textAlign: "right", paddingRight: 20, color: C.muted }}>{n}</span>
                  <Code text={l.replace("de.tum.cit.aet.artemis", "…artemis")} />
                </div>
              );
            })}
          </div>
          <div style={{ padding: "12px 26px", borderTop: `1px solid ${C.line}`, fontSize: 25, color: C.muted }}>
            <b style={{ color: C.ink }}>ArchUnit, line 10:</b> outside code may only use iris.&#123;api, domain, dto&#125;
          </div>
        </Card>
      </Rise>
    </Scene>
  );
};
