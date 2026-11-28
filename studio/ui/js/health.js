/* Overview scorecard, one page per criterion, and the ranked list of actions. */
(() => {
  const groupRows = (criteria) => CG.state.index.groups.map((g) => ({ ...g, rows: criteria.filter((c) => c.group === g.id) })).filter((g) => g.rows.length);
  const valueText = (c) => (c.value === null ? null : ` · ${measure(c.value, c.unit)}`);
  /* What this single action does to the number of its check. */
  const effectOf = (f) => {
    const c = f.crit;
    if (f.after === null || f.after === undefined || c.value === null || fmt(f.after) === fmt(c.value)) return null;
    return { from: c.value, to: f.after, before: Math.round(c.score), later: Math.round(CG.score(c, f.after)) };
  };
  const copyButton = (text) => h("button", { class: "btn ghost sm", onclick: (e) => {
    const button = e.currentTarget, fail = () => { button.textContent = "Select the text to copy it"; };
    if (!navigator.clipboard) return fail();
    navigator.clipboard.writeText(text).then(() => { button.textContent = "Copied"; }, fail);
  } }, "Copy");

  const priorityBars = (f) => h("div", { class: "stack", style: "gap:5px;max-width:360px" },
    [["Gap to target", 1 - (f.crit.score ?? 100) / 100, "var(--bad)"], ["Reach: who is affected", f.reach, "var(--accent)"], ["Activity: how often it changes", f.activity, "var(--ai)"]]
      .map(([label, v, color]) => h("div", { class: "groupline", style: "grid-template-columns:170px 1fr 34px" }, h("span", { class: "muted" }, label), CG.meter(v * 100, color), h("span", { class: "num" }, Math.round(v * 100)))));

  const moveDiagram = (f) => h("div", { class: "row", style: "gap:16px" },
    h("span", { class: "chip" }, CG.moduleById(f.move.from)),
    s("svg", { width: 130, height: 24 }, s("path", { class: "flowline", d: "M4,12 L112,12", "stroke-width": 3, style: "stroke:var(--accent)" }), s("path", { d: "M126,12 L112,5 L112,19 Z", style: "fill:var(--accent)" })),
    h("span", { class: "chip blue" }, CG.moduleById(f.move.to)));

  const pairDiagram = (f) => {
    const [a, b] = f.pair;
    return h("div", { class: "row", style: "justify-content:center;gap:14px" }, CG.fileChip(a),
      h("div", { class: "stack", style: "align-items:center;gap:0" }, s("svg", { width: 150, height: 40 }, s("path", { class: "flowline", d: "M4,14 C60,-4 90,-4 146,14", fill: "none", "stroke-width": 2.5, style: "stroke:var(--watch-fill)" }), s("path", { d: "M4,28 L146,28", "stroke-width": 2, "stroke-dasharray": "2 6", style: "stroke:var(--none)" })),
        h("span", { class: "small muted" }, "change together · no import")), CG.fileChip(b));
  };

  CG.findingDetail = (f) => {
    const repo = CG.state.repo, paths = repo.files.path;
    const cutIds = f.id.startsWith("cycles:") ? f.id.slice(7).split(">") : [];
    const effect = effectOf(f), draft = f.draft && f.ai?.draft;
    return h("article", { class: "card stack", style: "gap:16px" },
      h("div", { class: "row between" }, h("div", { class: "row" },
          CG.hover(h("a", { class: "chip", href: CG.href("c", f.c) }, f.crit.title), () => ({ title: f.crit.title, text: [f.crit.meaning, f.crit.impact], hint: "Click to learn about this check" })),
          CG.statusChip(f.crit.status), CG.effortChip(f.effort)),
        h("div", { class: "row" }, f.pair ? h("a", { class: "btn ghost sm", href: CG.compareHref(f.pair[0], f.pair[1]) }, "Compare") : null,
          h("a", { class: "btn ghost sm", href: CG.href("map", "finding:" + f.id) }, "Show on map"), f.files.length ? h("a", { class: "btn sm", href: CG.fileHref(f.files[0]) }, "Inspect file") : null)),
      h("h1", { style: "font-size:21px;overflow-wrap:anywhere" }, f.title),
      h("p", {}, f.why),
      CG.facts(f.facts),
      f.loop ? CG.loopStory(f.loop.hops, f.loop.level, cutIds[0], cutIds[1]) : null,
      f.move ? moveDiagram(f) : null,
      f.pair && f.c === "hidden" ? pairDiagram(f) : null,
      h("div", { class: "stack" }, h("h2", {}, "What to do"), h("ol", { class: "steps" }, f.steps.map((t) => h("li", {}, h("span", {}, t)))),
        f.create ? h("p", { class: "small" }, "New file: ", h("code", {}, f.create)) : null),
      effect ? h("div", { class: "effect" }, h("b", {}, "Result"), h("span", {}, `${fmt(effect.from)} → ${measure(effect.to, f.crit.unit)}`),
        effect.later !== effect.before ? h("span", { class: "chip good" }, `score ${effect.before} → ${effect.later}`) : null) : null,
      draft ? h("div", { class: "aibox stack" }, h("div", { class: "row between" }, h("span", { class: "tag" }, "Suggested comment · AI"), copyButton(f.ai.draft)),
        h("pre", { class: "draft" }, f.ai.draft), h("span", { class: "small muted" }, `Check it, then paste above line ${f.draft.line} of ${base(paths[f.draft.file])}.`)) : null,
      f.ai?.diagnosis ? h("div", { class: "aibox stack" }, h("div", { class: "row between" }, h("span", { class: "tag" }, "AI review"), h("span", { class: "small muted" }, `${repo.meta.llm} · check before acting`)),
        h("p", {}, f.ai.diagnosis), h("p", {}, h("b", {}, "Suggested change: "), f.ai.fix)) : null,
      f.code.length ? h("div", { class: "stack" }, h("h2", {}, "Proof in the code"), h("div", { class: f.pair && f.code.length === 2 ? "grid2" : "stack" }, f.code.map((c) => CG.code(c, { height: 320 })))) : null,
      f.files.length > 1 ? h("div", { class: "stack" }, h("h3", {}, `${f.files.length} files involved`), h("div", { class: "row" }, f.files.slice(0, 24).map(CG.fileChip))) : null,
      f.commits?.length ? h("details", {}, h("summary", {}, f.c === "hidden" ? "Commits that changed both files" : "Latest commits"),
        h("div", { class: "list" }, f.commits.map(([date, message]) => h("div", { class: "item commit" }, h("span", { class: "small muted num" }, date), h("span", {}, message))))) : null,
      h("details", {}, h("summary", {}, "Why it ranks here"), h("div", { style: "margin-top:10px" }, priorityBars(f))));
  };

  const findingRow = (f, k, current) => h("button", { class: "item", "aria-current": String(current), onclick: () => CG.go("fix", f.id) },
    h("span", { class: "rank", style: `background:color-mix(in srgb, ${statusColor(f.crit.status)} 22%, transparent)` }, k + 1),
    h("span", { class: "stack", style: "gap:0" }, h("span", { style: "font-weight:550;overflow-wrap:anywhere" }, f.title),
      h("span", { class: "small muted ellipsis" }, `${f.crit.title}${f.files.length ? " · " + base(CG.state.repo.files.path[f.files[0]]) : ""}`)),
    f.ai ? h("span", { class: "chip ai" }, "AI") : h("span"));

  CG.views.overview = () => {
    const repo = CG.state.repo, m = repo.meta;
    const criteria = CG.criteria(repo), score = CG.weighted(criteria), groups = groupRows(criteria);
    const { top } = CG.findings(repo);
    const bad = criteria.filter((c) => c.status === "improve").sort((a, b) => a.score - b.score);
    const good = criteria.filter((c) => c.status === "good");
    return h("div", { class: "view" },
      h("section", { class: "card hero" },
        CG.ring(score, 148, 13),
        h("div", { class: "stack" },
          h("h1", {}, bad.length ? `${m.name} needs work in ${plural(bad.length, "area")}` : `${m.name} is in good shape`),
          h("p", { class: "muted" }, bad.length ? `Weakest: ${bad.slice(0, 3).map((c) => c.title.toLowerCase()).join(", ")}. ` : "", good.length ? `Strong: ${good.slice(0, 3).map((c) => c.title.toLowerCase()).join(", ")}.` : ""),
          h("div", { class: "row" }, [`${short(m.files)} files`, `${short(m.loc)} lines`, `${m.modules} modules`, `${short(m.imports)} imports`, `${short(m.commits)} commits`].map((t) => h("span", { class: "chip" }, t)),
            m.url ? h("a", { class: "chip blue", href: `${m.url}/tree/${m.sha}`, target: "_blank", rel: "noopener" }, `${m.sha.slice(0, 8)} ↗`) : h("span", { class: "chip mono" }, m.sha.slice(0, 8))),
          m.notes.map((note) => h("p", { class: "note-line" }, note))),
        h("div", { class: "stack" }, groups.map((g) => {
          const v = CG.weighted(g.rows);
          return h("div", { class: "groupline", title: g.note }, h("span", {}, g.title), CG.meter(v ?? 0, statusColor(statusOf(v))), h("b", { class: "num" }, v ?? "–"));
        }))),
      h("section", { class: "card stack" },
        h("div", { class: "row between" }, h("h2", {}, "Fix these first"), h("a", { class: "btn sm", href: CG.href("fix") }, "All actions →")),
        h("div", { class: "list" }, top.slice(0, 5).map((f, k) => findingRow(f, k, false)), top.length ? null : CG.empty("Every criterion is within its target."))),
      groups.map((g) => h("section", { class: "stack" },
        h("div", { class: "row" }, h("h2", {}, g.title), h("span", { class: "muted small" }, g.note)),
        h("div", { class: "grid3" }, g.rows.map((c) => h("button", { class: "card crit", onclick: () => CG.go("c", c.key) },
          CG.ring(c.score, 62, 6),
          h("span", { class: "stack", style: "gap:3px" }, h("h3", {}, c.title),
            h("span", { class: "small muted" }, c.question), h("span", { class: "small num" }, h("b", { style: `color:${c.status === "good" ? "var(--good)" : c.status === "improve" ? "var(--bad)" : c.status === "watch" ? "var(--watch)" : "var(--muted)"}` }, STATUS[c.status]), valueText(c)))))))),
      h("p", { class: "small muted" }, `Run ${m.hash} on ${m.commitDate}. Scores come from fixed formulas on the code and its history; the same commit gives the same numbers. Change any target on its criterion page.`));
  };

  /* ---------- the picture that belongs to each kind of criterion ---------- */
  const visuals = {
    modules(c, repo) {
      const rows = repo.modules.filter((m) => m.files >= 3);
      return [
        c.key === "modularity" && c.stats ? h("div", { class: "card stack" }, h("h2", {}, "Your folders against the best grouping"),
          CG.bars([["Your folders", c.stats.declared, plural(c.stats.modules, "module"), "layout:module"], ["Best grouping by imports", c.stats.best, plural(c.stats.communities, "group"), "layout:community"]].map(([label, q, sub, view]) => { const share = clamp(Math.round((100 * q) / Math.max(c.stats.best, 0.01)), 0, 100); return { label, sub, share, value: `${share}%`, onclick: () => CG.go("map", view) }; }))) : null,
        h("div", { class: "card stack" }, h("h2", {}, "Links that stay inside each module"), h("p", { class: "small muted" }, "Size is lines of code. Green keeps its links inside, red mostly reaches outward. Click a module to see its files."),
          CG.treemap(rows, (m) => m.cohesion, (m) => (m.cohesion === null ? "no imports" : `${fmt(m.cohesion)}% inside`))),
      ];
    },
    reach(c, repo) {
      const f = repo.files, n = f.path.length;
      const ids = f.path.map((_, i) => i).filter((i) => f.dep[i] > 0).sort((a, b) => f.dep[b] - f.dep[a] || f.rank[b] - f.rank[a]).slice(0, 15);
      return ids.length ? h("div", { class: "card stack" }, h("h2", {}, "The files most others depend on"),
        CG.bars(ids.map((i) => ({ label: base(f.path[i]), sub: CG.moduleName(i), share: (100 * f.dep[i]) / n, value: `${fmt(f.dep[i])} of ${fmt(n)} files`, color: statusColor("improve"), onclick: () => CG.openFile(i), card: () => CG.fileCard(i) })))) : null;
    },
    loops(c, repo) {
      if (!repo.loops.length) return c.value === null ? null : h("div", { class: "card" }, CG.empty("No circle was found."));
      const level = (loop) => (repo.byPath.has(loop[0].from) ? "file" : "module");
      const stage = h("div");
      const label = (loop) => loop.map((x) => (level(loop) === "file" ? base(x.from) : CG.moduleById(x.from))).join(" → ");
      const show = (k) => stage.replaceChildren(CG.loopStory(repo.loops[k], level(repo.loops[k])));
      show(0);
      const big = repo.modules.filter((m) => m.cycle === 1);
      return [h("div", { class: "card stack" }, h("h2", {}, "See the circle"),
        repo.loops.length > 1 ? h("div", { class: "row" }, repo.loops.map((loop, k) => CG.hover(h("button", { class: "chip", "aria-pressed": String(k === 0), onclick: (e) => { [...e.currentTarget.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); show(k); } }, `Circle ${k + 1} · ${loop.length} ${level(loop)}s`), () => ({ title: `Circle ${k + 1}`, text: [label(loop)] })))) : null, stage),
        big.length > 2 ? h("div", { class: "card stack" }, h("h3", {}, `All ${big.length} modules tangled together`), h("div", { class: "row" }, big.map((m) => CG.hover(h("a", { class: "chip", href: CG.href("files", "module:" + m.id) }, h("span", { class: "dot", style: "background:var(--bad)" }), m.name), () => CG.moduleCard(m)))), h("a", { href: CG.href("map", "loops") }, "See them on the map →")) : null];
    },
    rules(c, repo) {
      const rules = c.stats?.rules || [], stated = rules.filter((r) => r.declared);
      const from = [...new Set(stated.map((r) => r.file).filter(Boolean))];
      const broken = rules.filter((r) => r.violations).length;
      /* which rules were checked and where they came from: one line, the list on demand */
      const where = h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Where the rules come from"),
          h("div", { class: "row" }, h("span", { class: "chip" + (stated.length ? " blue" : " watch") }, stated.length ? `${stated.length} stated by the repository` : "none stated by the repository"),
            rules.length > stated.length ? h("span", { class: "chip" }, `${rules.length - stated.length} common conventions`) : null,
            rules.length ? h("span", { class: "chip " + (broken ? "improve" : "good") }, broken ? `${broken} broken` : "all kept") : null)),
        from.length ? h("p", { class: "small muted" }, from.slice(0, 4).join(" · ") + (from.length > 4 ? ` · +${from.length - 4} more` : "")) : null,
        rules.length ? h("details", {}, h("summary", {}, `All ${rules.length} rules`), h("div", { class: "list" }, rules.map((r) => h("div", { class: "item" }, h("span", { class: "dot", style: `background:${r.violations ? "var(--bad)" : "var(--good)"}` }), h("span", { class: "stack tight" }, h("span", {}, r.message || r.name), h("span", { class: "small muted" }, `${r.declared ? "stated" : "convention"}${r.file ? " in " + r.file : ""}`)), h("span", { class: "small num" }, r.violations ? plural(r.violations, "broken import") : "kept")))))
          : h("p", { class: "small muted" }, "Add an architecture test (ArchUnit, import lint rules) or a layered folder structure to get this score."),
        c.suggest?.length ? h("details", {}, h("summary", {}, "Rules you could write down today"), h("ul", { class: "plain" }, c.suggest.map((t) => h("li", {}, t)))) : null);
      if (!repo.flows.length) return where;
      const proof = h("div", { class: "stack" });
      const show = (flow) => { proof.replaceChildren(); CG.add(proof, [h("h3", {}, `${flow.from} → ${flow.to}: ${flow.message}`),
        h("p", { class: "small muted" }, `${flow.declared ? "stated by the repository" : "common convention"} · ${plural(flow.n, "import")}`),
        h("div", { class: "list" }, flow.examples.map(([a, line, b]) => h("a", { class: "item", href: CG.codeHref(repo.files.path[a], line) }, CG.moduleDot(a), h("span", { class: "ellipsis" }, `${base(repo.files.path[a])}:${line} imports ${base(repo.files.path[b])}`), h("span", { class: "small muted" }, "read →"))))]); };
      show(repo.flows[0]);
      return [h("div", { class: "card stack" }, h("h2", {}, "Imports that break a rule"), CG.flowDiagram(repo.flows.slice(0, 14), show),
        CG.legend([["var(--bad)", "stated by the repository"], ["var(--watch-fill)", "common convention"]]), proof), where];
    },
    histogram(c) {
      if (!c.stats?.histogram) return null;
      const methods = c.key === "cognitive";
      return h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, methods ? "How hard the methods are" : "How long the files are"), CG.legend([["var(--accent)", "within the limit"], ["var(--bad)", `over ${c.stats.limit}`]])),
        CG.histogram(c.stats.histogram, c.stats.limit, methods ? "methods" : "files", methods ? "difficulty score" : "lines in the file"));
    },
    treemap(c, repo) {
      const tests = c.key === "tests", key = tests ? "tested" : "docs";
      return h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, tests ? "Where tests reach" : "Where the code explains itself"),
          CG.legend([["var(--good)", tests ? "tested" : "explained"], ["var(--bad)", tests ? "no test" : "unexplained"]])),
        CG.treemap(repo.modules.filter((m) => m.loc > 0), (m) => m[key], (m) => (m[key] === null || m[key] === undefined ? "nothing to check" : `${fmt(m[key])}%`)));
    },
    scatter(c, repo) {
      const ids = repo.files.path.map((_, i) => i).filter((i) => repo.files.churn[i] > 0);
      return ids.length ? h("div", { class: "card stack" }, h("h2", {}, `Every file changed ${repo.window.phrase}`), CG.riskChart(ids)) : null;
    },
    list() { return null; },
  };

  CG.views.c = (key) => {
    const repo = CG.state.repo;
    const c = CG.criteria(repo).find((x) => x.key === key) || CG.criteria(repo)[0];
    const items = CG.findings(repo).all.filter((f) => f.checks.includes(c.key));
    const slider = (which, label) => {
      const value = c.limits[which];
      const input = h("input", { type: "number", min: 0, step: "any", value, "aria-label": label });
      input.addEventListener("change", () => {
        const v = Number(input.value);
        if (!Number.isFinite(v) || v < 0) return;
        const all = store.get("limits", {});
        all[c.key] = { ...c.limits, [which]: v };
        store.set("limits", all);
        CG.render();
      });
      return h("label", { class: "field", style: "width:110px" }, label, input);
    };
    const others = CG.criteria(repo);
    const at = others.findIndex((x) => x.key === c.key);
    return h("div", { class: "view" },
      h("div", { class: "stack" }, h("a", { href: CG.href("overview") }, "← All criteria"),
        h("nav", { class: "critnav", "aria-label": "Criteria" }, others.map((x) => h("a", { class: "chip", href: CG.href("c", x.key), title: `${x.title}: ${STATUS[x.status]}`, "aria-current": x.key === c.key ? "page" : null },
          h("span", { class: "dot", style: `background:${statusColor(x.status)}` }), x.title)))),
      h("section", { class: "card hero" }, CG.ring(c.score, 120, 11),
        h("div", { class: "stack" }, h("div", { class: "row" }, h("span", { class: "chip" }, c.term), CG.statusChip(c.status)), h("h1", {}, c.question),
          c.value === null ? null : h("div", { class: "facts" }, h("div", { class: "fact" }, h("b", {}, fmt(c.value)), h("span", {}, c.unit))), h("p", {}, c.why)),
        h("div", { class: "stack" }, h("h3", {}, "How it is judged"), h("p", { class: "small muted" }, c.rule),
          c.value === null ? null : h("div", { class: "row" }, slider("good", c.better === "high" ? "Good from" : "Good up to"), slider("watch", c.better === "high" ? "Watch from" : "Watch up to"),
            h("button", { class: "btn ghost sm", onclick: () => { const all = store.get("limits", {}); delete all[c.key]; store.set("limits", all); CG.render(); } }, "Reset")),
          h("p", { class: "small muted" }, `Target ${c.better === "high" ? "≥" : "≤"} ${c.limits.good}. Score 80 meets “good”, 50 meets “watch”.`))),
      c.meaning ? h("details", { class: "card" }, h("summary", {}, h("b", {}, "What does this mean and what can I do?")), h("div", { class: "grid3", style: "margin-top:12px" },
        [["What it checks", c.meaning], ["Why it matters", c.impact], ["What you can do", c.action]].map(([title, text]) => h("div", { class: "stack tight" }, h("h3", {}, title), h("p", { class: "small muted" }, text))))) : null,
      visuals[c.view]?.(c, repo),
      c.value === null && !items.length ? null : h("section", { class: "card stack" }, h("h2", {}, items.length ? "What to change, most urgent first" : "Nothing concrete to change"),
        h("div", { class: "list" }, items.map((f, k) => findingRow(f, k, false)))),
      at >= 0 && others[at + 1] ? h("a", { class: "btn ghost", style: "align-self:flex-end", href: CG.href("c", others[at + 1].key) }, `Next: ${others[at + 1].title} →`) : null);
  };

  CG.views.fix = (id) => {
    const repo = CG.state.repo;
    const { all, top } = CG.findings(repo);
    let filter = id && !all.some((f) => f.id === id) ? id : store.get("fixFilter", "top");
    const pool = () => (filter === "top" ? top.slice(0, 15) : filter === "all" ? all : all.filter((f) => f.crit.group === filter || f.checks.includes(filter)));
    const chosen = all.find((f) => f.id === id);
    if (chosen && !pool().includes(chosen)) filter = chosen.c;
    const list = h("div", { class: "list" }), detail = h("div", { class: "stack" });
    const draw = () => {
      const rows = pool();
      const current = rows.find((f) => f.id === id) || rows[0];
      list.replaceChildren(...rows.map((f, k) => findingRow(f, k, f === current)));
      detail.replaceChildren(current ? CG.findingDetail(current) : CG.empty("Nothing to fix here."));
    };
    const groups = CG.state.index.groups;
    const bar = h("div", { class: "row" }, [["top", "Top 15"], ["all", `All ${all.length}`], ...groups.map((g) => [g.id, g.title])].map(([key, text]) =>
      h("button", { class: "chip", "aria-pressed": String(key === filter), onclick: (e) => { filter = key; store.set("fixFilter", key); id = undefined; [...e.currentTarget.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, text)));
    draw();
    return h("div", { class: "view" }, h("div", { class: "row between" }, h("div", {}, h("h1", {}, "Fix first"), h("p", { class: "muted" }, "Ranked by how far from target, how many files it reaches and how often they change.")), bar),
      h("div", { class: "split" }, h("div", { class: "card scroll", style: "padding:8px" }, list), detail));
  };
})();
