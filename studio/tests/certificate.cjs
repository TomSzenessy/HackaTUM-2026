/* Runs the certificate builder of studio/ui/js/certificate.js in Node and prints its cases as JSON (#95).
   test_studio.py checks the output: the SVG parses as XML, repository text stays text, levels follow their bands,
   unmeasured checks stay out of the score, and the fingerprint equals hashlib.sha256 of the canonical text.

   node studio/tests/certificate.cjs */
const fs = require("fs");
const path = require("path");
const C = require(path.join(__dirname, "..", "ui", "js", "certificate.js"));
const config = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "config.json"), "utf8"));

const meta = { name: "edge & <repo> \"q\" \u0001 \ud800", slug: "edge", url: "https://github.com/o/edge", sha: "abc123def4567890", branch: "main",
  commitDate: "2026-11-28T10:00:00+01:00", generated: "2026-11-29T08:00:00+00:00", hash: "0123456789ab", files: 120, loc: 45678, modules: 9, commits: 3400 };
/* every check gets the same score unless one is named; null leaves it unmeasured */
const criteria = (score, own = {}) => config.criteria.map((c) => {
  const s = c.key in own ? own[c.key] : score;
  return { ...c, value: s === null ? null : 100 - s, score: s };
});
const cases = {
  gold: criteria(90),
  goldButOneFails: criteria(90, { cycles: 10 }),
  silver: criteria(70),
  bronze: criteria(55),
  none: criteria(30),
  unmeasured: criteria(null),
  partly: criteria(90, { tests: null, docs: null, drift: null }),
  /* raw 49.6 prints as 50 but is "Needs work", as on the Overview, so it blocks Gold; 79.6 prints 80 and is "Could be better" */
  boundary: criteria(90, { cycles: 49.6, churn: 79.6 }),
  onlyOne: criteria(null, { tests: 95 }),
  long: criteria(90),
  hostile: criteria(85, { cognitive: null }).map((c, k) => (k === 0 ? { ...c, title: "<script>alert(1)</script> & ]]>" } : c)),
};
const out = {};
for (const [name, rows] of Object.entries(cases)) {
  const own = name === "long" ? { ...meta, name: "W".repeat(60), branch: "feature/" + "x".repeat(80) } : meta;
  const model = C.build({ meta: own, groups: config.groups, criteria: rows });
  out[name] = { level: model.level.id, overall: model.overall, measured: model.measured, total: model.total, canonical: model.canonical,
    fingerprint: model.fingerprint, again: C.build({ meta: own, groups: config.groups, criteria: rows }).fingerprint, covered: model.covered,
    statuses: Object.fromEntries(model.criteria.map((c) => [c.key, [c.score, c.status]])), svg: C.svg(model),
    groups: model.groups, criteria: model.criteria.map((c) => c.key) };
}
out.sha = { empty: C.sha256(""), abc: C.sha256("abc"), long: C.sha256("ü".repeat(200)) };
out.filename = C.filename("edge", "svg");
process.stdout.write(JSON.stringify(out));
