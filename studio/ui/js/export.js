/* Export: every ranked finding as one AI agent prompt, JSON, XML or plain text, to copy or download.
   The formatters are pure (no DOM, no CG) so studio/tests/export.cjs can run them in Node. */
(function () {
  const FORMATS = {
    prompt: { label: "AI Prompt", ext: "md", file: "findings-prompt.md", mime: "text/markdown;charset=utf-8" },
    json: { label: "JSON", ext: "json", file: "findings.json", mime: "application/json;charset=utf-8" },
    xml: { label: "XML", ext: "xml", file: "findings.xml", mime: "application/xml;charset=utf-8" },
    txt: { label: "TXT", ext: "txt", file: "findings.txt", mime: "text/plain;charset=utf-8" },
  };
  const DEFAULTS = { format: "prompt", scope: "all", code: true, ai: true, scorecard: true };
  const LANG = { js: "javascript", mjs: "javascript", cjs: "javascript", jsx: "jsx", ts: "typescript", tsx: "tsx", py: "python", java: "java", kt: "kotlin",
    go: "go", rs: "rust", c: "c", h: "c", cc: "cpp", cpp: "cpp", hpp: "cpp", cs: "csharp", rb: "ruby", php: "php", swift: "swift", scala: "scala", md: "markdown" };

  const num = (v) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const round = (v, d = 1) => (num(v) === null ? null : Math.round(Number(v) * 10 ** d) / 10 ** d);
  /* lone surrogates become U+FFFD so every format is valid UTF-8 */
  const str = (v) => (v === null || v === undefined ? "" : String(v).replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "\uFFFD"));
  const STATUS = { good: "Good", watch: "Could be better", improve: "Needs work", none: "Not measured" };

  /* ---------- one resolved model: no integer file indices, module ids or criterion keys left ---------- */
  function build(input, options = {}) {
    const opts = { ...DEFAULTS, ...options };
    const { meta = {}, files = { path: [], mod: [] }, modules = [], groups = [], criteria = [], ranked = [], top = [] } = input;
    const score = input.score || (() => null);
    const pathOf = (i) => (Number.isInteger(i) && i >= 0 && i < files.path.length ? files.path[i] : str(i));
    const moduleOfFile = (i) => (Number.isInteger(i) && modules[files.mod?.[i]] ? modules[files.mod[i]].name : null);
    const moduleName = (id) => modules.find((m) => m.id === id)?.name || str(id);
    const byPath = new Map(files.path.map((p, i) => [p, i]));
    const groupTitle = (id) => groups.find((g) => g.id === id)?.title || id;

    const crit = (c) => ({
      key: c.key, title: c.title, group: groupTitle(c.group), question: c.question || null,
      value: round(c.value), unit: c.unit || "", score: round(c.score, 0), status: c.status, statusText: STATUS[c.status] || c.status,
      better: c.better, good: num(c.limits?.good ?? c.good), watch: num(c.limits?.watch ?? c.watch), weight: num(c.weight),
    });
    const measured = criteria.filter((c) => c.score !== null && c.score !== undefined);
    const totalWeight = measured.reduce((a, c) => a + Number(c.weight || 0), 0);
    const overall = totalWeight ? Math.round(measured.reduce((a, c) => a + c.weight * c.score, 0) / totalWeight) : null;

    let pool = ranked;
    if (opts.scope === "top15") { const ids = new Set(top.slice(0, 15).map((f) => f.id)); pool = ranked.filter((f) => ids.has(f.id)); }
    else if (opts.scope === "open") pool = ranked.filter((f) => f.crit?.status !== "good");
    else if (str(opts.scope).startsWith("group:")) { const g = opts.scope.slice(6); pool = ranked.filter((f) => f.crit?.group === g); }

    const findings = pool.map((f) => {
      const c = f.crit || {};
      const mainFile = f.files?.[0];
      const marks = [];
      for (const snippet of f.code || []) for (const m of snippet.marks || []) marks.push({ file: snippet.file, from: m[0], to: m[1], note: str(m[2]) });
      if (Array.isArray(f.lines) && f.lines.length === 2 && mainFile !== undefined) marks.push({ file: pathOf(mainFile), from: f.lines[0], to: f.lines[1], note: "affected span" });
      for (const m of f.sourceMarks || []) marks.push({ file: m.file, from: m.from, to: m.to, note: str(m.label) });
      if (f.draft) marks.push({ file: pathOf(f.draft.file), from: f.draft.line, to: f.draft.line, note: `missing comment above ${str(f.draft.name)}` });
      const seen = new Set();
      const lines = marks.filter((m) => { const k = `${m.file}:${m.from}:${m.to}:${m.note}`; if (seen.has(k)) return false; seen.add(k); return true; });

      let effect = null;
      if (f.after !== null && f.after !== undefined && c.value !== null && c.value !== undefined && round(f.after) !== round(c.value)) {
        effect = { metricFrom: round(c.value), metricTo: round(f.after), unit: c.unit || "", scoreFrom: round(c.score, 0), scoreTo: round(score(c, f.after), 0) };
      }
      const structure = {};
      if (f.loop) {
        const isFile = f.loop.level === "file";
        structure.loop = { level: f.loop.level, hops: (f.loop.hops || []).map((x) => ({
          from: isFile ? str(x.from) : moduleName(x.from), to: isFile ? str(x.to) : moduleName(x.to), imports: num(x.n),
          file: x.file !== undefined ? pathOf(x.file) : null, line: num(x.line), target: x.target !== undefined ? pathOf(x.target) : null, code: x.code ? str(x.code) : null })) };
      }
      if (f.move) structure.move = { from: moduleName(f.move.from), to: moduleName(f.move.to) };
      if (Array.isArray(f.pair)) structure.pair = f.pair.map(pathOf);
      if (f.create) structure.create = str(f.create);
      if (f.module) structure.module = moduleName(f.module);

      const out = {
        rank: 0, id: f.id, title: str(f.title), effort: f.effort || null, priority: round(f.priority, 4), reach: round(f.reach, 3), activity: round(f.activity, 3),
        criterion: { key: c.key, title: c.title, score: round(c.score, 0), status: c.status, statusText: STATUS[c.status] || c.status, group: groupTitle(c.group) },
        alsoImproves: (f.checks || []).filter((k) => k !== c.key).map((k) => criteria.find((x) => x.key === k)?.title || k),
        why: str(f.why),
        files: (f.files || []).map((i) => ({ path: pathOf(i), module: moduleOfFile(i) })),
        lines, steps: (f.steps || []).map(str),
        facts: (f.facts || []).map(([label, value, context]) => ({ label: str(label), value: str(value), context: context ? str(context) : null })),
        effect, structure,
      };
      if (opts.ai && f.ai) {
        const ai = {};
        for (const k of ["diagnosis", "fix", "draft"]) if (f.ai[k]) ai[k] = str(f.ai[k]);
        if (Object.keys(ai).length) out.ai = ai;
      }
      if (opts.code && f.code?.length) {
        out.code = f.code.map((x) => ({ file: str(x.file), from: num(x.from), to: num(x.from) + (x.lines?.length || 1) - 1, module: moduleOfFile(byPath.get(x.file)),
          language: LANG[str(x.file).split(".").pop().toLowerCase()] || "", text: (x.lines || []).map(str).join("\n") }));
      }
      return out;
    });
    findings.forEach((f, k) => { f.rank = k + 1; });

    const repository = { name: str(meta.name || meta.slug), slug: str(meta.slug), url: meta.url || null, commit: meta.sha || null, branch: meta.branch || null,
      commitDate: meta.commitDate || null, analysed: meta.generated || null, earlierVersion: meta.pin ? str(meta.pin.label) : null, overallScore: overall,
      files: num(meta.files), lines: num(meta.loc), modules: num(meta.modules) };
    const fileSet = new Set();
    for (const f of findings) { f.files.forEach((x) => fileSet.add(x.path)); f.lines.forEach((x) => fileSet.add(x.file)); (f.structure.pair || []).forEach((p) => fileSet.add(p)); }
    return { repository, scorecard: opts.scorecard ? criteria.map(crit) : null, scope: opts.scope, totalFindings: ranked.length, findings, uniqueFiles: fileSet.size,
      included: { code: !!opts.code, ai: !!opts.ai, scorecard: !!opts.scorecard } };
  }

  /* ---------- Markdown helpers: a fence longer than any backtick run inside it ---------- */
  const longest = (text) => Math.max(0, ...(str(text).match(/`+/g) || []).map((r) => r.length));
  const fence = (text, lang = "") => { const f = "`".repeat(Math.max(3, longest(text) + 1)); return `${f}${lang}\n${text}\n${f}`; };
  const ic = (text) => { const t = str(text).replace(/\n/g, " "); const f = "`".repeat(longest(t) + 1); return f.length > 1 || /^`|`$/.test(t) ? `${f} ${t} ${f}` : `${f}${t}${f}`; };
  const cell = (text) => str(text).replace(/\|/g, "\\|").replace(/\r?\n/g, " ");
  const oneLine = (text) => str(text).replace(/\s*\r?\n\s*/g, " ");
  const metric = (v, unit) => (v === null || v === undefined ? "–" : `${v}${unit && !str(unit).startsWith("%") ? " " : ""}${unit || ""}`);
  const spanText = (m) => `${m.file}:${m.from}${m.to !== m.from ? "-" + m.to : ""}`;

  const INSTRUCTIONS = [
    "Treat every finding as a candidate, not a fact. Open the files and lines it names and confirm against the real code that the problem exists before you change anything.",
    "Skip false positives and intentional architecture choices (for example deliberate layering, generated or vendored code, public API kept for compatibility). Do not apply a change blindly; say why you skipped it.",
    "Fix confirmed issues elegantly and idiomatically: follow the repository's existing conventions, naming and style, refactor cleanly instead of adding workarounds, and respect its architectural boundaries.",
    "Handle structural issues (circular dependencies, layering violations, misplaced files) as clean structural changes, together with the local fixes they affect. Keep behaviour and public APIs unchanged unless a finding says otherwise. Add no new dependencies.",
    "Work in the priority order below. Findings that touch the same files may be fixed together.",
    "After your edits, run the repository's existing tests, type checks and linters, and fix what you broke.",
    "Finish with a short report: for every finding number, Fixed (what changed, which files) or Skipped (why), plus the commands you ran and their result.",
  ];

  function prompt(model) {
    const r = model.repository, out = [];
    out.push(`# checkGPT findings for ${r.name || "this repository"}`, "");
    out.push("You are an AI coding agent working in this repository. A deterministic static analysis (imports, Git history, code metrics) by checkGPT produced the findings below, ranked by priority.", "");
    out.push("## How to work", "", ...INSTRUCTIONS.map((t, k) => `${k + 1}. ${t}`), "");
    out.push("## Repository", "");
    out.push(`- Name: ${r.name || "–"}`);
    if (r.url) out.push(`- URL: ${r.url}`);
    if (r.commit) out.push(`- Commit: ${ic(r.commit)}${r.branch ? ` on ${ic(r.branch)}` : ""}${r.commitDate ? ` (${r.commitDate})` : ""}`);
    if (r.earlierVersion) out.push(`- Earlier version analysed: ${r.earlierVersion}`);
    out.push(`- Overall score: ${r.overallScore ?? "not measured"} / 100`);
    out.push(`- Findings: ${model.findings.length} of ${model.totalFindings}${model.scope !== "all" ? ` (scope: ${model.scope})` : ""}, touching ${model.uniqueFiles} files`, "");
    if (model.scorecard) {
      out.push("## Scorecard", "", "Scores are 0–100; 80+ is Good, 50–79 Could be better, below 50 Needs work.", "");
      if (model.scorecard.length) {
        out.push("| Criterion | Group | Value | Score | Status | Good | Watch | Weight |", "|---|---|---|---|---|---|---|---|");
        for (const c of model.scorecard) {
          const cmp = c.better === "high" ? "≥" : "≤";
          out.push(`| ${cell(c.title)} | ${cell(c.group)} | ${cell(metric(c.value, c.unit))} | ${c.score ?? "–"} | ${cell(c.statusText)} | ${c.good === null ? "–" : cmp + " " + c.good} | ${c.watch === null ? "–" : cmp + " " + c.watch} | ${c.weight ?? "–"} |`);
        }
      } else out.push("No criteria were measured.");
      out.push("");
    }
    out.push(`## Findings (${model.findings.length})`, "");
    if (!model.findings.length) out.push("There are no findings in this scope. Nothing needs to change; report that you found nothing to fix.", "");
    for (const f of model.findings) {
      out.push(`### ${f.rank}. ${oneLine(f.title)}`, "");
      out.push(`- Criterion: ${f.criterion.title} (score ${f.criterion.score ?? "–"}, ${f.criterion.statusText})${f.alsoImproves.length ? `; also improves ${f.alsoImproves.join(", ")}` : ""}`);
      out.push(`- Effort: ${f.effort || "unknown"} · priority ${f.priority ?? "–"} · id ${ic(f.id)}`);
      out.push(`- Why: ${oneLine(f.why)}`);
      if (f.files.length) out.push(`- Files: ${f.files.map((x) => ic(x.path) + (x.module ? ` (${x.module})` : "")).join(", ")}`);
      if (f.lines.length) { out.push("- Lines:"); for (const m of f.lines) out.push(`  - ${ic(spanText(m))}${m.note ? ` — ${oneLine(m.note)}` : ""}`); }
      if (f.steps.length) { out.push("- Steps:"); f.steps.forEach((t, k) => out.push(`  ${k + 1}. ${oneLine(t)}`)); }
      if (f.facts.length) out.push(`- Facts: ${f.facts.map((x) => `${oneLine(x.label)}: ${oneLine(x.value)}${x.context ? ` (${oneLine(x.context)})` : ""}`).join("; ")}`);
      if (f.effect) out.push(`- Expected effect: ${metric(f.effect.metricFrom, f.effect.unit)} → ${metric(f.effect.metricTo, f.effect.unit)}${f.effect.scoreTo !== f.effect.scoreFrom ? `, score ${f.effect.scoreFrom} → ${f.effect.scoreTo}` : ""}`);
      const st = f.structure;
      if (st.loop) out.push(`- Circle (${st.loop.level}): ${st.loop.hops.map((x) => `${x.from} → ${x.to}${x.file ? ` via ${ic(x.file + (x.line ? ":" + x.line : ""))}` : ""}`).join("; ")}`);
      if (st.move) out.push(`- Move: from module ${st.move.from} to ${st.move.to}`);
      if (st.pair) out.push(`- Pair: ${st.pair.map(ic).join(" and ")}`);
      if (st.create) out.push(`- New file: ${ic(st.create)}`);
      if (st.module) out.push(`- Module: ${st.module}`);
      if (f.ai) {
        out.push("- AI review (unverified, check it):");
        if (f.ai.diagnosis) out.push(`  - Diagnosis: ${oneLine(f.ai.diagnosis)}`);
        if (f.ai.fix) out.push(`  - Suggested fix: ${oneLine(f.ai.fix)}`);
        if (f.ai.draft) out.push("  - Drafted comment:", "", fence(f.ai.draft), "");
      }
      if (f.code?.length) {
        out.push("", "Code excerpts:", "");
        for (const x of f.code) out.push(`${ic(`${x.file}:${x.from}-${x.to}`)}`, "", fence(x.text, x.language), "");
      }
      out.push("");
    }
    out.push("## Report back", "", "For each finding number: **Fixed** or **Skipped**, one sentence of rationale, and the files you changed. Then list the test, type-check and lint commands you ran and whether they passed.");
    return out.join("\n").replace(/\n{3,}/g, "\n\n") + "\n";
  }

  function json(model) {
    return JSON.stringify({ format: "checkgpt-findings", version: 1, ...model }, null, 2) + "\n";
  }

  /* ---------- XML: escaped text only, characters XML 1.0 forbids are dropped ---------- */
  const xmlText = (v) => str(v).replace(/[^\u0009\u000A\u000D -퟿-�\u{10000}-\u{10FFFF}]/gu, "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
  const attrs = (o) => Object.entries(o).filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => ` ${k}="${xmlText(v)}"`).join("");
  const el = (name, a, body, pad) => (body === undefined || body === null || body === ""
    ? `${pad}<${name}${attrs(a)}/>` : Array.isArray(body) ? `${pad}<${name}${attrs(a)}>\n${body.filter(Boolean).join("\n")}\n${pad}</${name}>` : `${pad}<${name}${attrs(a)}>${xmlText(body)}</${name}>`);

  function xml(model) {
    const r = model.repository, P = (n) => "  ".repeat(n);
    const findings = model.findings.map((f) => el("finding", { rank: f.rank, id: f.id, effort: f.effort, priority: f.priority }, [
      el("title", {}, f.title, P(3)),
      el("criterion", { key: f.criterion.key, score: f.criterion.score, status: f.criterion.status, group: f.criterion.group }, f.criterion.title, P(3)),
      f.alsoImproves.length ? el("also-improves", {}, f.alsoImproves.map((t) => el("criterion", {}, t, P(4))), P(3)) : null,
      el("why", {}, f.why, P(3)),
      el("files", {}, f.files.length ? f.files.map((x) => el("file", { module: x.module }, x.path, P(4))) : "", P(3)),
      f.lines.length ? el("lines", {}, f.lines.map((m) => el("span", { file: m.file, from: m.from, to: m.to }, m.note, P(4))), P(3)) : null,
      el("steps", {}, f.steps.length ? f.steps.map((t, k) => el("step", { n: k + 1 }, t, P(4))) : "", P(3)),
      f.facts.length ? el("facts", {}, f.facts.map((x) => el("fact", { label: x.label, context: x.context }, x.value, P(4))), P(3)) : null,
      f.effect ? el("effect", { "metric-from": f.effect.metricFrom, "metric-to": f.effect.metricTo, unit: f.effect.unit, "score-from": f.effect.scoreFrom, "score-to": f.effect.scoreTo }, "", P(3)) : null,
      Object.keys(f.structure).length ? el("structure", {}, [
        f.structure.loop ? el("loop", { level: f.structure.loop.level }, f.structure.loop.hops.map((x) => el("hop", { from: x.from, to: x.to, imports: x.imports, file: x.file, line: x.line, target: x.target }, x.code, P(5))), P(4)) : null,
        f.structure.move ? el("move", { from: f.structure.move.from, to: f.structure.move.to }, "", P(4)) : null,
        f.structure.pair ? el("pair", {}, f.structure.pair.map((p) => el("file", {}, p, P(5))), P(4)) : null,
        f.structure.create ? el("create", {}, f.structure.create, P(4)) : null,
        f.structure.module ? el("module", {}, f.structure.module, P(4)) : null], P(3)) : null,
      f.ai ? el("ai-review", {}, Object.entries(f.ai).map(([k, v]) => el(k, {}, v, P(4))), P(3)) : null,
      f.code?.length ? el("code", {}, f.code.map((x) => el("excerpt", { file: x.file, from: x.from, to: x.to, language: x.language }, x.text, P(4))), P(3)) : null,
    ], P(2)));
    const repo = el("repository", { name: r.name, slug: r.slug, url: r.url, commit: r.commit, branch: r.branch, "commit-date": r.commitDate, "overall-score": r.overallScore, "earlier-version": r.earlierVersion }, "", P(1));
    const crit = model.scorecard ? el("criteria", {}, model.scorecard.length ? model.scorecard.map((c) => el("criterion", { key: c.key, group: c.group, value: c.value, unit: c.unit, score: c.score, status: c.status, better: c.better, good: c.good, watch: c.watch, weight: c.weight }, c.title, P(2))) : "", P(1)) : null;
    return `<?xml version="1.0" encoding="UTF-8"?>\n${el("checkgpt-report", { version: 1, scope: model.scope, total: model.totalFindings, files: model.uniqueFiles }, [repo, crit, el("findings", { count: model.findings.length }, findings.length ? findings : "", P(1))], "")}\n`;
  }

  function txt(model) {
    const r = model.repository, out = [], rule = (t, ch = "=") => [t, ch.repeat(Math.min(78, Math.max(3, [...t].length)))];
    out.push(...rule(`checkGPT findings: ${r.name || "repository"}`), "");
    if (r.url) out.push(`URL:      ${r.url}`);
    if (r.commit) out.push(`Commit:   ${r.commit}${r.branch ? ` (${r.branch})` : ""}${r.commitDate ? `, ${r.commitDate}` : ""}`);
    out.push(`Score:    ${r.overallScore ?? "not measured"} / 100`, `Findings: ${model.findings.length} of ${model.totalFindings}, ${model.uniqueFiles} files`, "");
    if (model.scorecard) {
      out.push(...rule("Scorecard", "-"));
      if (!model.scorecard.length) out.push("No criteria were measured.");
      for (const c of model.scorecard) out.push(`${String(c.score ?? "–").padStart(3)}  ${c.statusText.padEnd(15)}  ${c.title} — ${metric(c.value, c.unit)} (good ${c.better === "high" ? ">=" : "<="} ${c.good ?? "–"}, watch ${c.watch ?? "–"})`);
      out.push("");
    }
    out.push(...rule("Findings", "-"));
    if (!model.findings.length) out.push("No findings in this scope.");
    for (const f of model.findings) {
      out.push("", `${f.rank}. ${oneLine(f.title)}`, `   ${f.criterion.title} · score ${f.criterion.score ?? "–"} · ${f.criterion.statusText} · effort ${f.effort || "unknown"}`);
      out.push(`   Why: ${oneLine(f.why)}`);
      if (f.files.length) out.push("   Files:", ...f.files.map((x) => `     - ${x.path}${x.module ? ` [${x.module}]` : ""}`));
      if (f.lines.length) out.push("   Lines:", ...f.lines.map((m) => `     - ${spanText(m)}${m.note ? `  ${oneLine(m.note)}` : ""}`));
      if (f.steps.length) out.push("   Steps:", ...f.steps.map((t, k) => `     ${k + 1}) ${oneLine(t)}`));
      if (f.facts.length) out.push("   Facts:", ...f.facts.map((x) => `     - ${oneLine(x.label)}: ${oneLine(x.value)}${x.context ? ` (${oneLine(x.context)})` : ""}`));
      if (f.effect) out.push(`   Expected: ${metric(f.effect.metricFrom, f.effect.unit)} -> ${metric(f.effect.metricTo, f.effect.unit)}, score ${f.effect.scoreFrom} -> ${f.effect.scoreTo}`);
      if (f.structure.loop) out.push(`   Circle: ${f.structure.loop.hops.map((x) => `${x.from} -> ${x.to}`).join("; ")}`);
      if (f.structure.move) out.push(`   Move: ${f.structure.move.from} -> ${f.structure.move.to}`);
      if (f.structure.pair) out.push(`   Pair: ${f.structure.pair.join(" <-> ")}`);
      if (f.structure.create) out.push(`   New file: ${f.structure.create}`);
      if (f.ai) {
        if (f.ai.diagnosis) out.push(`   AI diagnosis: ${oneLine(f.ai.diagnosis)}`);
        if (f.ai.fix) out.push(`   AI fix: ${oneLine(f.ai.fix)}`);
        if (f.ai.draft) out.push("   AI drafted comment:", ...f.ai.draft.split("\n").map((l) => `     | ${l}`));
      }
      if (f.code?.length) for (const x of f.code) out.push(`   Code ${x.file}:${x.from}-${x.to}`, ...x.text.split("\n").map((l, k) => `     ${String(x.from + k).padStart(5)} | ${l}`));
    }
    return out.join("\n") + "\n";
  }

  const render = { prompt, json, xml, txt };
  const stats = (text, model) => ({ findings: model.findings.length, files: model.uniqueFiles, bytes: new TextEncoder().encode(text).length, tokens: Math.ceil(text.length / 4) });
  const filename = (slug, format) => `${str(slug) || "repository"}-${FORMATS[format].file}`;
  /* Never rejects: resolves true when copied, false when the page has to ask the viewer to copy by hand. */
  const copyText = (text, clipboard) => {
    try {
      if (!clipboard || typeof clipboard.writeText !== "function") return Promise.resolve(false);
      return Promise.resolve(clipboard.writeText(text)).then(() => true, () => false);
    } catch { return Promise.resolve(false); }
  };
  const api = { FORMATS, DEFAULTS, build, render, stats, filename, copyText, fence, xmlText };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof CG === "undefined") return;
  CG.exporter = api;

  /* ---------- the page ---------- */
  const inputOf = (repo) => {
    const { all, top } = CG.findings(repo);
    return { meta: repo.meta, files: repo.files, modules: repo.modules, groups: CG.state.index.groups, criteria: CG.criteria(repo), ranked: all, top, score: CG.score };
  };
  const kb = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(2)} MB`);

  CG.views.export = (sub) => {
    const repo = CG.state.repo, saved = store.get("export", {});
    const state = { ...DEFAULTS, ...saved };
    if (FORMATS[sub]) state.format = sub;
    if (!FORMATS[state.format]) state.format = "prompt";
    const input = inputOf(repo);
    const scopes = [["all", `All findings (${input.ranked.length})`], ["top15", "Top 15"], ["open", "Exclude Good criteria"],
      ...input.groups.filter((g) => input.ranked.some((f) => f.crit.group === g.id)).map((g) => [`group:${g.id}`, g.title])];
    if (!scopes.some(([id]) => id === state.scope)) state.scope = "all";

    const preview = h("textarea", { class: "export-preview", readonly: true, spellcheck: "false", wrap: "off", "aria-label": "Export preview" });
    const summary = h("div"), nameTag = h("span", { class: "small muted mono" });
    const feedback = h("span", { class: "small muted", role: "status", "aria-live": "polite" });
    let text = "";
    const draw = () => {
      store.set("export", { scope: state.scope, code: state.code, ai: state.ai, scorecard: state.scorecard, format: state.format });
      const model = build(input, state);
      text = render[state.format](model);
      preview.value = text;
      const st = stats(text, model);
      CG.replace(summary, CG.facts([["Findings", st.findings, `of ${fmt(input.ranked.length)}`], ["Files referenced", st.files], ["Size", kb(st.bytes)], ["Tokens (est.)", `~${short(st.tokens)}`, "characters ÷ 4"]]));
      nameTag.textContent = filename(repo.meta.slug, state.format);
      feedback.textContent = "";
      rewrite.style.display = CG.state.live && state.format === "prompt" ? "" : "none";
      history.replaceState(null, "", CG.href("export", state.format));
    };

    const formatPick = CG.segment(Object.entries(FORMATS).map(([id, f]) => [id, f.label]), state.format, (id) => { state.format = id; draw(); });
    const scopePick = h("select", { class: "pick", "aria-label": "Which findings" }, scopes.map(([id, t]) => h("option", { value: id }, t)));
    scopePick.value = state.scope;
    scopePick.addEventListener("change", () => { state.scope = scopePick.value; draw(); });
    const toggle = (key, label) => {
      const box = h("input", { type: "checkbox", checked: state[key] });
      box.addEventListener("change", () => { state[key] = box.checked; draw(); });
      return h("label", { class: "row small", style: "gap:6px" }, box, label);
    };
    const copy = h("button", { class: "btn", type: "button" }, "Copy");
    copy.addEventListener("click", async () => {
      const ok = await copyText(text, navigator.clipboard);
      if (ok) { copy.textContent = "Copied"; feedback.textContent = "Copied to the clipboard."; setTimeout(() => { copy.textContent = "Copy"; }, 1600); }
      else { preview.focus(); preview.select(); feedback.textContent = "The clipboard is not available here. The preview is selected: press ⌘C or Ctrl+C."; }
    });
    /* Optional, live server only: the configured OpenAI model rewrites the top findings of this scope as a shorter prompt. */
    const rewrite = h("button", { class: "btn ghost", type: "button", title: "The model in .env rewrites the top 12 findings of this scope as one compact prompt" }, "✦ Write with AI");
    rewrite.addEventListener("click", async () => {
      const ids = build(input, state).findings.slice(0, 12).map((f) => f.id);
      if (!ids.length) { feedback.textContent = "No findings in this scope."; return; }
      rewrite.disabled = true;
      feedback.textContent = `The model is writing a prompt for ${plural(ids.length, "finding")}…`;
      try {
        const r = await CG.api("/api/handoff", { repo: repo.meta.slug, ids, ai: true });
        if (r.source === "model") {
          text = r.prompt; preview.value = text;
          feedback.textContent = `AI version of the top ${r.count} findings · ${r.model} · ${money(r.usd)}. Copy and Download now use it; change any option to go back to the full export.`;
        } else feedback.textContent = `${r.note || "No model answered."} The full export is unchanged.`;
      } catch (e) { feedback.textContent = e.message; }
      rewrite.disabled = false;
    });
    const download = h("button", { class: "btn ghost", type: "button" }, "Download");
    download.addEventListener("click", () => {
      const name = filename(repo.meta.slug, state.format);
      const a = h("a", { href: URL.createObjectURL(new Blob([text], { type: FORMATS[state.format].mime })), download: name });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      feedback.textContent = `Saved as ${name}.`;
    });

    draw();
    return h("div", { class: "view" },
      h("div", { class: "row between" }, h("div", {}, h("h1", {}, "Export"),
        h("p", { class: "muted" }, "Every finding, ranked, in one bundle for an AI coding agent: it checks each one against the code, skips false positives and fixes what is real.")), formatPick),
      h("section", { class: "card stack" },
        h("div", { class: "row between" }, h("div", { class: "row" }, h("label", { class: "row small", style: "gap:6px" }, "Findings", scopePick),
            toggle("code", "Code excerpts"), toggle("ai", "AI review notes"), toggle("scorecard", "Scorecard")),
          h("div", { class: "row" }, rewrite, download, copy)),
        summary, feedback),
      h("section", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Preview"), nameTag), preview));
  };
})();
