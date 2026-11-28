/* Runs the Export formatters of studio/ui/js/export.js in Node and prints every format for a set of cases as JSON.
   test_studio.py validates the output (JSON.parse, an XML parser, Markdown fences); this script checks copy and filenames itself.

   node studio/tests/export.cjs [report.json]   (default: an edge-case report and an empty one) */
const fs = require("fs");
const path = require("path");
const X = require(path.join(__dirname, "..", "ui", "js", "export.js"));
const config = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "config.json"), "utf8"));

/* the same 0-100 formula as CG.score in core.js */
const score = (c, value) => {
  if (value === null || value === undefined) return null;
  const good = c.limits?.good ?? c.good, watch = c.limits?.watch ?? c.watch, eps = 1e-9;
  if (c.better === "high") {
    if (value >= good) return 80 + 20 * Math.min(1, (value - good) / Math.max(eps, 100 - good));
    if (value >= watch) return 50 + (30 * (value - watch)) / Math.max(eps, good - watch);
    return (50 * Math.max(0, value)) / Math.max(eps, watch);
  }
  if (value <= good) return 100 - (20 * value) / Math.max(eps, good);
  if (value <= watch) return 80 - (30 * (value - good)) / Math.max(eps, watch - good);
  return 50 * Math.max(0, 1 - (value - watch) / Math.max(eps, 3 * watch));
};
const statusOf = (v) => (v === null ? "none" : v >= 80 ? "good" : v >= 50 ? "watch" : "improve");

function input(report) {
  const criteria = config.criteria.filter((c) => report.criteria[c.key]).map((c) => {
    const data = report.criteria[c.key], sc = score(c, data.value);
    return { ...c, ...data, score: sc, status: statusOf(sc), limits: { good: c.good, watch: c.watch } };
  });
  const by = new Map(criteria.map((c) => [c.key, c]));
  const ranked = report.findings.filter((f) => by.has(f.c)).map((f) => ({ ...f, crit: by.get(f.c), checks: [f.c], priority: f.reach + f.activity }))
    .sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id));
  return { meta: report.meta, files: report.files, modules: report.modules, groups: config.groups, criteria, ranked, top: ranked.slice(0, 15), score };
}

const nasty = "a & b < c > d \" e ' f ``` g ]]> h <script>alert(1)</script> Ünïcødé ✓ 🚀 \u0001 \ud800";
const edge = {
  meta: { name: "edge & <repo>", slug: "edge", url: "https://github.com/o/edge", sha: "abc123", branch: "main", commitDate: "2026-11-28" },
  criteria: { cycles: { value: 2 }, docs: { value: 40 } },
  files: { path: ["src/<a>&b.ts", "lib/ü.py"], mod: [0, 1] },
  modules: [{ id: "web:src", name: "src & co" }, { id: "web:lib", name: "lib" }],
  findings: [
    { id: "cycles:x", c: "cycles", title: nasty, files: [0, 1], why: nasty, steps: [nasty, "Line\nbreak"], facts: [["Label |pipe|", 2, nasty]],
      code: [{ file: "src/<a>&b.ts", from: 3, lines: ["const s = `x`;", "```", "````md", nasty], marks: [[4, 4, nasty]] }],
      after: 0, effort: "Small", reach: 0.5, activity: 0.5,
      loop: { level: "module", hops: [{ from: "web:src", to: "web:lib", n: 1, file: 0, line: 3, target: 1, code: nasty }] },
      move: { from: "web:src", to: "web:lib" }, pair: [0, 1], create: "lib/<new>.py", ai: { diagnosis: nasty, fix: nasty, draft: "/** ``` */" } },
    { id: "docs:y", c: "docs", title: "Explain lib/ü.py", files: [1], why: "No comment.", steps: [], facts: [], code: [], after: null, effort: "Small",
      reach: 0.1, activity: 0.1, lines: [10, 20], draft: { name: "f", file: 1, line: 5 } },
  ],
};
const empty = { ...edge, meta: { name: "empty", slug: "empty" }, findings: [], criteria: {} };

const cases = {};
const reports = process.argv[2] ? { real: JSON.parse(fs.readFileSync(process.argv[2], "utf8")) } : { edge, empty };
for (const [name, report] of Object.entries(reports)) {
  const inp = input(report);
  for (const [label, opts] of [["default", {}], ["lean", { code: false, ai: false, scorecard: false }], ["top15", { scope: "top15" }]]) {
    const model = X.build(inp, opts);
    cases[`${name}/${label}`] = { total: inp.ranked.length, ids: model.findings.map((f) => f.id), files: X.stats("", model).files,
      ...Object.fromEntries(Object.keys(X.FORMATS).map((f) => [f, X.render[f](model)])) };
  }
}

/* copy never throws and says when the viewer must copy by hand; filenames follow <slug>-findings-* */
(async () => {
  const checks = [
    [await X.copyText("x", undefined), false], [await X.copyText("x", {}), false],
    [await X.copyText("x", { writeText: () => Promise.reject(new Error("denied")) }), false],
    [await X.copyText("x", { writeText: () => { throw new Error("sync"); } }), false],
    [await X.copyText("x", { writeText: () => Promise.resolve() }), true],
    [X.filename("artemis", "prompt"), "artemis-findings-prompt.md"], [X.filename("artemis", "json"), "artemis-findings.json"],
    [X.filename("artemis", "xml"), "artemis-findings.xml"], [X.filename("artemis", "txt"), "artemis-findings.txt"],
  ];
  const failed = checks.filter(([got, want]) => got !== want);
  if (failed.length) { console.error("export checks failed:", JSON.stringify(failed)); process.exit(1); }
  process.stdout.write(JSON.stringify(cases));
})();
