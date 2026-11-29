// Run the Studio page's own ranking (studio/ui/js/core.js) over a report, so the film lists the same fixes in the
// same order as the product. Prints JSON: node scripts/rank.mjs <report.json>
import fs from "node:fs";
import vm from "node:vm";

const root = new URL("../../studio/", import.meta.url);
const stub = new Proxy(function () {}, { get: (_, k) => (k === Symbol.toPrimitive ? () => "" : stub), apply: () => stub, construct: () => stub });
const context = vm.createContext({ document: stub, window: stub, location: stub, localStorage: stub, matchMedia: stub, addEventListener: stub, navigator: stub, Node: class {}, console });
context.__repo = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
context.__config = JSON.parse(fs.readFileSync(new URL("config.json", root), "utf8"));
const out = vm.runInContext(
  fs.readFileSync(new URL("ui/js/core.js", root), "utf8") +
    `\n;CG.state.index = { criteria: __config.criteria, defaults: __config.params };
     JSON.stringify(CG.findings(__repo).top.slice(0, 5).map((f) => ({ title: f.title, check: f.crit.title, file: f.files[0] })))`,
  context,
);
process.stdout.write(out);
