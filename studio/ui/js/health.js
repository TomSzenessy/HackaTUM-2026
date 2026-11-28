/* Overview scorecard, one page per check, and the ranked list of actions. */
(() => {
  const groupRows = (criteria) => CG.state.index.groups.map((g) => ({ ...g, rows: criteria.filter((c) => c.group === g.id) })).filter((g) => g.rows.length);
  const subject = (f) => (f.files.length ? base(CG.state.repo.files.path[f.files[0]]) : "");
  /* What this single action does to the number of its check. */
  const effectOf = (f) => {
    const c = f.crit;
    if (f.after === null || f.after === undefined || c.value === null || fmt(f.after) === fmt(c.value)) return null;
    return { from: c.value, to: f.after, before: Math.round(c.score), later: Math.round(CG.score(c, f.after)) };
  };

  const priorityBars = (f) => h("div", { class: "stack tight" },
    [["How far the check is from its target", 1 - (f.crit.score ?? 100) / 100, "var(--bad)"], ["How many files are affected", f.reach, "var(--accent)"], ["How often these files change", f.activity, "var(--ai)"]]
      .map(([label, v, color]) => h("div", { class: "groupline wide-label" }, h("span", { class: "muted" }, label), CG.meter(v * 100, color), h("span", { class: "num" }, Math.round(v * 100)))));

  const moveDiagram = (f) => h("div", { class: "row", style: "gap:16px" },
    h("span", { class: "chip" }, `now in ${CG.moduleById(f.move.from)}`),
    s("svg", { width: 90, height: 24 }, s("path", { class: "flowline", d: "M4,12 L72,12", "stroke-width": 3, style: "stroke:var(--accent)" }), s("path", { d: "M86,12 L72,5 L72,19 Z", style: "fill:var(--accent)" })),
    h("span", { class: "chip blue" }, `move to ${CG.moduleById(f.move.to)}`));

  const pairDiagram = (f) => {
    const [a, b] = f.pair;
    return h("div", { class: "row", style: "justify-content:center;gap:14px" }, CG.fileChip(a),
      h("div", { class: "stack tight", style: "align-items:center" }, s("svg", { width: 150, height: 34 }, s("path", { class: "flowline", d: "M4,12 C60,-4 90,-4 146,12", fill: "none", "stroke-width": 2.5, style: "stroke:var(--watch-fill)" }), s("path", { d: "M4,24 L146,24", "stroke-width": 2, "stroke-dasharray": "2 6", style: "stroke:var(--none)" })),
        h("span", { class: "small muted" }, "change together · no import")), CG.fileChip(b));
  };

  const copyButton = (text) => h("button", { class: "btn ghost sm", onclick: (e) => {
    const button = e.currentTarget, fail = () => { button.textContent = "Select the text to copy it"; };
    if (!navigator.clipboard) return fail();
    navigator.clipboard.writeText(text).then(() => { button.textContent = "Copied"; }, fail);
  } }, "Copy");

  CG.findingDetail = (f) => {
    const repo = CG.state.repo, paths = repo.files.path;
    const cutIds = f.id.startsWith("cycles:") ? f.id.slice(7).split(">") : [];
    const effect = effectOf(f);
    const draft = f.draft && f.ai?.draft;
    return h("article", { class: "card stack loose" },
      h("div", { class: "row between" },
        h("div", { class: "row" }, CG.hover(h("a", { class: "chip " + f.crit.status, href: CG.href("c", f.c) }, f.crit.title), () => ({ title: f.crit.title, text: [f.crit.meaning, f.crit.impact], hint: "Click to learn about this check" })), CG.effortChip(f.effort)),
        h("div", { class: "row" }, f.pair ? h("a", { class: "btn ghost sm", href: CG.compareHref(f.pair[0], f.pair[1]) }, "Compare the two files") : null,
          h("a", { class: "btn ghost sm", href: CG.href("map", "finding:" + f.id) }, "Show on map"), f.files.length ? h("a", { class: "btn sm", href: CG.fileHref(f.files[0]) }, `Open ${subject(f)}`) : null)),
      h("div", { class: "stack tight" }, h("h2", { class: "big" }, f.title), h("p", {}, f.why)),
      CG.facts(f.facts),
      f.loop ? CG.loopStory(f.loop.hops, f.loop.level, cutIds[0], cutIds[1]) : null,
      f.move ? moveDiagram(f) : null,
      f.pair && f.c === "hidden" ? pairDiagram(f) : null,
      h("div", { class: "stack" }, h("h3", { class: "section" }, "What to do"), h("ol", { class: "steps" }, f.steps.map((t) => h("li", {}, h("span", {}, t)))),
        f.create ? h("p", {}, "New file: ", h("code", {}, f.create)) : null),
      effect ? h("div", { class: "effect" }, h("b", {}, "After this change"), h("span", {}, `${measure(effect.to, f.crit.unit)}, ${effect.to < effect.from ? "down" : "up"} from ${fmt(effect.from)}`),
        effect.later !== effect.before ? h("span", { class: "chip good" }, `score ${effect.before} → ${effect.later}`) : null) : null,
      draft ? h("div", { class: "aibox stack" }, h("div", { class: "row between" }, h("span", { class: "tag" }, "Suggested comment · written by AI"), copyButton(f.ai.draft)),
        h("pre", { class: "draft" }, f.ai.draft), h("p", { class: "small muted" }, `Check that it is true, then paste it above line ${f.draft.line} of ${base(paths[f.draft.file])}.`)) : null,
      f.ai?.diagnosis ? h("div", { class: "aibox stack" }, h("div", { class: "row between" }, h("span", { class: "tag" }, "Second opinion · AI"), h("span", { class: "small muted" }, `${repo.meta.llm} read the code below. Check before acting.`)),
        h("p", {}, f.ai.diagnosis), h("p", {}, h("b", {}, "Suggested change: "), f.ai.fix)) : null,
      f.code.length ? h("div", { class: "stack" }, h("div", {}, h("h3", { class: "section" }, "Where in the code"), h("p", { class: "how" }, "The shaded lines are the ones this action is about.")),
        h("div", { class: f.pair && f.code.length === 2 ? "grid2" : "stack" }, f.code.map((c) => CG.code(c, { height: 340 })))) : null,
      f.commits?.length ? h("div", { class: "stack" }, h("h3", { class: "section" }, f.c === "hidden" ? "Commits that changed both files" : "Latest commits to this file"),
        h("div", { class: "list" }, f.commits.map(([date, message]) => h("div", { class: "item commit" }, h("span", { class: "small muted num" }, date), h("span", {}, message))))) : null,
      f.files.length > 1 ? h("div", { class: "stack" }, h("h3", { class: "section" }, `${f.files.length} files involved`), h("div", { class: "row" }, f.files.slice(0, 24).map(CG.fileChip), f.files.length > 24 ? h("span", { class: "small muted" }, `and ${f.files.length - 24} more`) : null)) : null,
      h("details", {}, h("summary", {}, "Why this action ranks here"), h("div", { style: "margin-top:10px" }, priorityBars(f))));
  };

  const actionRow = (f, k, current) => h("button", { class: "item action", "aria-current": String(current), onclick: () => CG.go("fix", f.id) },
    h("span", { class: "rank", style: `background:color-mix(in srgb, ${statusColor(f.crit.status)} 24%, transparent)` }, k + 1),
    h("span", { class: "stack tight" }, h("span", { class: "strong" }, f.title), h("span", { class: "small muted clamp" }, f.why)),
    h("span", { class: "meta" }, h("span", { class: "chip" }, f.crit.title), f.effort ? h("span", { class: "small muted" }, `${f.effort} change`) : null));
  CG.actionRow = actionRow;

  CG.views.overview = () => {
    const repo = CG.state.repo, m = repo.meta;
    const criteria = CG.criteria(repo), score = CG.weighted(criteria), groups = groupRows(criteria);
    const { top } = CG.findings(repo);
    const measured = criteria.filter((c) => c.score !== null), need = measured.filter((c) => c.status !== "good").sort((a, b) => a.score - b.score);
    return h("div", { class: "view" },
      h("section", { class: "card hero" },
        h("div", { class: "stack tight", style: "align-items:center" }, CG.ring(score, 148, 13), h("span", { class: "small muted" }, "out of 100")),
        h("div", { class: "stack" },
          h("h1", {}, need.length ? `${m.name}: ${need.length} of ${measured.length} measured checks need attention` : `${m.name}: all ${measured.length} measured checks are good`),
          h("p", { class: "muted" }, need.length ? `Weakest: ${need.slice(0, 3).map((c) => c.title.toLowerCase()).join(", ")}. Start with the actions below: each one names the file to change and how.` : "Nothing urgent to change."),
          h("div", { class: "row" }, [plural(m.files, "source file"), `${short(m.loc)} lines`, plural(m.modules, "module"), m.commits ? `${short(m.commits)} commits analysed` : null].filter(Boolean).map((t) => h("span", { class: "chip" }, t)),
            m.url ? h("a", { class: "chip blue", href: `${m.url}/tree/${m.sha}`, target: "_blank", rel: "noopener" }, "GitHub ↗") : null),
          m.notes.map((note) => h("p", { class: "note-line" }, note))),
        h("div", { class: "stack" }, h("h3", {}, "Score by area"), groups.map((g) => {
          const v = CG.weighted(g.rows);
          return CG.hover(h("div", { class: "groupline" }, h("span", {}, g.title), CG.meter(v ?? 0, statusColor(statusOf(v))), h("b", { class: "num" }, v ?? "–")),
            () => ({ title: g.title, sub: g.note, rows: g.rows.map((c) => [c.title, c.score === null ? "not measured" : `${Math.round(c.score)} of 100`]) }));
        }))),
      CG.panel("Fix these first", "The most useful changes, best first. Click one to see exactly what to do.",
        h("div", { class: "list" }, top.slice(0, 5).map((f, k) => actionRow(f, k, false)), top.length ? null : CG.empty("Every check is within its target.")),
        top.length ? h("a", { class: "btn", href: CG.href("fix"), style: "align-self:flex-start" }, "See all actions →") : null),
      h("div", {}, h("h2", {}, `All ${criteria.length} checks`), h("p", { class: "how" }, "Each check scores 0 to 100: from 80 it is good, from 50 it could be better, below 50 it needs work. Click one to learn what it means.")),
      groups.map((g) => h("section", { class: "stack" },
        h("div", { class: "row" }, h("h3", { class: "section" }, g.title), h("span", { class: "muted small" }, g.note)),
        h("div", { class: "grid3" }, g.rows.map((c) => h("button", { class: "card crit", onclick: () => CG.go("c", c.key) },
          CG.ring(c.score, 58, 6),
          h("span", { class: "stack tight" }, h("h3", {}, c.title), h("span", { class: "small" }, c.question),
            h("span", { class: "small muted" }, h("b", { class: "status-" + c.status }, STATUS[c.status]), " · ", c.why))))))),
      h("p", { class: "small muted" }, `Analysed ${m.sha ? "commit " + m.sha.slice(0, 8) : "the folder"}${m.commitDate ? " of " + m.commitDate : ""} in ${m.seconds} s. Scores come from fixed formulas on the code and its history, so the same commit gives the same numbers (run ${m.hash}).`));
  };

  /* ---------- the picture that belongs to each kind of check ---------- */
  const visuals = {
    modules(c, repo) {
      const rows = repo.modules.filter((m) => m.files >= 3);
      return [
        c.key === "modularity" && c.stats ? CG.panel("Your folders compared with the best grouping", "Longer bar = more imports stay inside a group. The gap between the two bars is what moving files could gain. Click a bar to see that grouping on the map.",
          CG.bars([["Your folders", c.stats.declared, plural(c.stats.modules, "module"), "layout:module"], ["Best grouping the imports suggest", c.stats.best, plural(c.stats.communities, "group"), "layout:community"]]
            .map(([label, q, sub, view]) => { const share = Math.round((100 * q) / Math.max(c.stats.best, 0.01)); return { label, sub, share, value: `${clamp(share, 0, 999)}%`, onclick: () => CG.go("map", view) }; }))) : null,
        rows.length ? CG.panel("Which modules keep to themselves", "Each box is a module; bigger boxes hold more lines. Green: most of its imports stay inside. Red: it mostly uses other modules. Click a box to see its files.",
          CG.treemap(rows, (m) => m.cohesion, (m) => (m.cohesion === null ? "no imports" : `${fmt(m.cohesion)}% stay inside`)),
          CG.legend([["var(--good)", "uses mostly its own files"], ["var(--bad)", "uses mostly other modules"], ["var(--cx)", "imports nothing"]])) : null,
      ];
    },
    reach(c, repo) {
      const f = repo.files, n = f.path.length;
      const ids = f.path.map((_, i) => i).filter((i) => f.dep[i] > 0).sort((a, b) => f.dep[b] - f.dep[a] || f.rank[b] - f.rank[a]).slice(0, 15);
      return ids.length ? CG.panel("The files most others depend on", "The bar shows how many of all files could be affected when this file changes, through direct or indirect imports.",
        CG.bars(ids.map((i) => ({ label: base(f.path[i]), sub: CG.moduleName(i), share: (100 * f.dep[i]) / n, value: `${fmt(f.dep[i])} of ${fmt(n)} files`, color: "var(--bad)", onclick: () => CG.openFile(i), card: () => CG.fileCard(i) })))) : null;
    },
    loops(c, repo) {
      if (!repo.loops.length) return h("div", { class: "card" }, CG.empty("No circle was found."));
      const level = (loop) => (repo.byPath.has(loop[0].from) ? "file" : "module");
      const stage = h("div");
      const label = (loop) => loop.map((x) => (level(loop) === "file" ? base(x.from) : CG.moduleById(x.from))).join(" → ");
      const show = (k) => stage.replaceChildren(CG.loopStory(repo.loops[k], level(repo.loops[k])));
      show(0);
      const big = repo.modules.filter((m) => m.cycle === 1);
      return [CG.panel("See a circle", big.length > 2 ? `${big.length} modules are tangled together: from each of them you can follow imports to every other one and back. These are the smallest circles inside that tangle; break them one import at a time.` : "Follow the arrows and you end up where you started.",
        repo.loops.length > 1 ? h("div", { class: "row" }, repo.loops.map((loop, k) => CG.hover(h("button", { class: "chip", "aria-pressed": String(k === 0), onclick: (e) => { [...e.currentTarget.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); show(k); } }, `Circle ${k + 1} · ${loop.length} ${level(loop)}s`), () => ({ title: `Circle ${k + 1}`, text: [label(loop)] })))) : null, stage),
      big.length > 2 ? CG.panel(`All ${big.length} modules in the tangle`, "Click one to list its files.", h("div", { class: "row" }, big.map((m) => CG.hover(h("a", { class: "chip", href: CG.href("files", "module:" + m.id) }, h("span", { class: "dot", style: "background:var(--bad)" }), m.name), () => CG.moduleCard(m)))), h("a", { href: CG.href("map", "loops") }, "See them on the map →")) : null];
    },
    rules(c, repo) {
      const declared = c.stats?.rules || [];
      const stated = declared.filter((r) => r.declared);
      const sources = [...new Set(stated.map((r) => r.file).filter(Boolean))];
      const where = CG.panel("Where the rules come from",
        stated.length ? `${plural(stated.length, "rule was", "rules were")} read from the repository itself${sources.length ? " (" + sources.slice(0, 4).join(", ") + (sources.length > 4 ? ", …" : "") + ")" : ""}.${declared.length > stated.length ? " The others are common layering conventions." : ""}`
          : declared.length ? "This repository states no rules of its own, so only common layering conventions are checked. Writing rules down (for example as architecture tests) makes this check much sharper."
            : "No rules were found in architecture tests, module files or documents, and the folders follow no known layering, so this check is not scored. Add an architecture test (ArchUnit for Java, import lint rules for TypeScript) or a layered folder structure to get one.",
        declared.length ? h("div", { class: "list" }, declared.map((r) => h("div", { class: "item" }, h("span", { class: "dot", style: `background:${r.violations ? "var(--bad)" : "var(--good)"}` }), h("span", { class: "stack tight" }, h("span", {}, r.message || r.name), h("span", { class: "small muted" }, `${r.declared ? "stated by the repository" : "common convention"}${r.file ? " in " + r.file : ""}`)), h("span", { class: "small num" }, r.violations ? plural(r.violations, "broken import") : "kept")))) : null,
        c.suggest?.length ? [h("h3", { class: "section" }, "Rules you could write down today"), h("ul", { class: "plain" }, c.suggest.map((t) => h("li", {}, t)))] : null);
      if (!repo.flows.length) return where;
      const proof = h("div", { class: "stack" });
      const show = (flow) => { proof.replaceChildren(); CG.add(proof, [h("div", {}, h("h3", { class: "section" }, `${flow.from} should not use ${flow.to}`), h("p", { class: "how" }, `${flow.message} · ${flow.declared ? "stated by the repository" : "common convention"} · ${plural(flow.n, "import")}`)),
        h("div", { class: "list" }, flow.examples.map(([a, line, b]) => h("a", { class: "item", href: CG.codeHref(repo.files.path[a], line) }, CG.moduleDot(a), h("span", { class: "ellipsis" }, `${base(repo.files.path[a])} line ${line} imports ${base(repo.files.path[b])}`), h("span", { class: "small muted" }, "read →"))))]); };
      show(repo.flows[0]);
      return [CG.panel("Imports that break a rule", "A ribbon goes from the part that imports to the part it should not use; thicker means more imports. Click a ribbon to list them.", CG.flowDiagram(repo.flows.slice(0, 14), show), CG.legend([["var(--bad)", "rule stated by the repository"], ["var(--watch-fill)", "common convention"]]), proof), where];
    },
    histogram(c) {
      if (!c.stats?.histogram) return null;
      const methods = c.key === "cognitive";
      return CG.panel(methods ? "How hard the methods are" : "How long the files are", methods ? `Each column counts the methods in one range of difficulty. Red columns are above the limit of ${c.stats.limit}.` : `Each column counts the files in one range of length. Red columns are above the limit of ${c.stats.limit} lines.`,
        CG.histogram(c.stats.histogram, c.stats.limit, methods ? "methods" : "files", methods ? "difficulty score" : "lines in the file"));
    },
    treemap(c, repo) {
      const tests = c.key === "tests", key = tests ? "tested" : "docs";
      return CG.panel(tests ? "Where tests reach" : "Where the code explains itself", `Each box is a module; bigger boxes hold more lines. Greener means more of its files ${tests ? "are used by a test" : "say what they are for"}. Click a box to see its files.`,
        CG.treemap(repo.modules.filter((m) => m.loc > 0), (m) => m[key], (m) => (m[key] === null || m[key] === undefined ? "nothing to check" : `${fmt(m[key])}% ${tests ? "tested" : "explained"}`)),
        CG.legend([["var(--good)", tests ? "tested" : "explained"], ["var(--bad)", tests ? "no test" : "unexplained"], ["var(--cx)", "nothing to check"]]));
    },
    scatter(c, repo) {
      const ids = repo.files.path.map((_, i) => i).filter((i) => repo.files.churn[i] > 0);
      return ids.length ? CG.panel("Hard to read and often changed", `Each dot is a file that changed ${repo.window.phrase}. Dots in the shaded corner are complicated and busy at once: bugs are most likely there.`, CG.riskChart(ids)) : null;
    },
    list() { return null; },
  };

  CG.views.c = (key) => {
    const repo = CG.state.repo, rows = CG.criteria(repo);
    const c = rows.find((x) => x.key === key) || rows[0];
    const items = CG.findings(repo).all.filter((f) => f.checks.includes(c.key));
    const limit = (which, label) => {
      const input = h("input", { type: "number", min: 0, step: "any", value: c.limits[which] });
      input.addEventListener("change", () => {
        const v = Number(input.value);
        if (!Number.isFinite(v) || v < 0) return;
        const all = store.get("limits", {});
        all[c.key] = { ...c.limits, [which]: v };
        store.set("limits", all);
        CG.render();
      });
      return h("label", { class: "field", style: "width:150px" }, label, input);
    };
    const at = rows.findIndex((x) => x.key === c.key), high = c.better === "high";
    const explain = (title, text) => h("div", { class: "card stack tight" }, h("h3", {}, title), h("p", { class: "small" }, text));
    return h("div", { class: "view" },
      h("div", { class: "stack" }, h("a", { href: CG.href("overview") }, "← All checks"),
        h("nav", { class: "critnav", "aria-label": "Checks" }, rows.map((x) => h("a", { class: "chip", href: CG.href("c", x.key), "aria-label": `${x.title}: ${STATUS[x.status]}`, "aria-current": x.key === c.key ? "page" : null },
          h("span", { class: "dot", style: `background:${statusColor(x.status)}` }), x.title)))),
      h("section", { class: "card hero two" }, h("div", { class: "stack tight", style: "align-items:center" }, CG.ring(c.score, 120, 11), h("span", { class: "small muted" }, c.score === null ? "not scored" : "out of 100")),
        h("div", { class: "stack" }, h("div", { class: "row" }, h("span", { class: "chip" }, c.title), CG.statusChip(c.status)), h("h1", {}, c.question),
          h("p", { class: "lead" }, c.why),
          c.value === null ? null : h("p", { class: "muted" }, `Measured: ${measure(c.value, c.unit)}. Good is ${high ? "at least" : "at most"} ${fmt(c.limits.good)}.`))),
      h("div", { class: "grid3" }, explain("What this checks", c.meaning), explain("Why it matters", c.impact), explain("What you can do", c.action)),
      visuals[c.view]?.(c, repo),
      CG.panel(items.length ? `${plural(items.length, "action")}, most urgent first` : "No action needed here", items.length ? "Click one to see the steps and the code." : c.score === null ? "Nothing can be suggested while the check is not measured." : "Nothing concrete was found to change.",
        items.length ? h("div", { class: "list" }, items.map((f, k) => actionRow(f, k, false))) : null),
      h("details", { class: "card" }, h("summary", {}, h("b", {}, "How the score is calculated")), h("div", { class: "stack", style: "margin-top:12px" }, h("p", {}, c.rule),
        h("p", { class: "small muted" }, `Technical name: ${c.term}. A value at the “good” target scores 80, at the “acceptable” target 50. Changing the targets only affects your own view.`),
        c.value === null ? null : h("div", { class: "row", style: "align-items:flex-end" }, limit("good", high ? "Good from" : "Good up to"), limit("watch", high ? "Acceptable from" : "Acceptable up to"),
          h("button", { class: "btn ghost sm", onclick: () => { const all = store.get("limits", {}); delete all[c.key]; store.set("limits", all); CG.render(); } }, "Reset")))),
      at >= 0 && rows[at + 1] ? h("a", { class: "btn ghost", style: "align-self:flex-end", href: CG.href("c", rows[at + 1].key) }, `Next check: ${rows[at + 1].title} →`) : null);
  };

  CG.views.fix = (id) => {
    const repo = CG.state.repo;
    const { all, top } = CG.findings(repo);
    let filter = id && !all.some((f) => f.id === id) ? id : store.get("fixFilter", "top");
    const pool = () => (filter === "top" ? top.slice(0, 15) : filter === "all" ? all : all.filter((f) => f.crit.group === filter || f.checks.includes(filter)));
    const chosen = all.find((f) => f.id === id);
    if (chosen && !pool().includes(chosen)) filter = chosen.c;
    const list = h("div", { class: "list" }), detail = h("div", { class: "stack", id: "detail" });
    const draw = () => {
      const rows = pool();
      const current = rows.find((f) => f.id === id) || rows[0];
      list.replaceChildren(...rows.map((f, k) => actionRow(f, k, f === current)));
      detail.replaceChildren(current ? CG.findingDetail(current) : CG.empty("Nothing to fix here."));
    };
    const bar = h("div", { class: "row", role: "group", "aria-label": "Show" }, [["top", "Most important"], ["all", `All ${all.length}`], ...CG.state.index.groups.map((g) => [g.id, g.title])].map(([key, text]) =>
      h("button", { class: "chip", "aria-pressed": String(key === filter), onclick: (e) => { filter = key; store.set("fixFilter", key); id = undefined; [...e.currentTarget.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, text)));
    draw();
    const root = h("div", { class: "view" }, CG.intro("What to fix", "Pick an action in the list. Next to it: why it matters, the steps, and the exact lines of code."), bar,
      h("div", { class: "split" }, h("div", { class: "card scroll", style: "padding:8px" }, list), detail));
    root.onMount = () => {
      list.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
      if (id && matchMedia("(max-width: 1040px)").matches) detail.scrollIntoView({ block: "start" });
    };
    return root;
  };
})();
