/* Every file: a sortable list, and one page per file with what it needs on the left and who needs it on the right. */
(() => {
  /* The checks a single file fails, each in words. Same limits as the repository-wide checks. */
  CG.flags = (i) => {
    const repo = CG.state.repo, f = repo.files, p = repo.meta.options, out = [];
    const flag = (kind, key, text, why) => out.push({ kind, key, text, why });
    const hard = f.cog[i] > p.cognitiveLimit, wide = (100 * f.dep[i]) / f.path.length;
    if (f.cycle[i]) flag("improve", "cycles", "in a circle", "Following its imports leads back to it, so it cannot be changed or tested on its own.");
    if (hard && f.churn[i] >= p.hotChurn) flag("improve", "churn", "hard and busy", `It is hard to read and changed ${fmt(f.churn[i])} times ${repo.window.phrase}. Bugs are likely here.`);
    else if (hard) flag("improve", "cognitive", "hard method", `Its hardest method scores ${f.cog[i]}. Above ${p.cognitiveLimit} a method is hard to follow.`);
    if (f.testable[i] && !f.test[i]) flag("watch", "tests", "no test", "No test file imports it.");
    if ((f.declares ?? f.testable)[i] && !f.doc[i]) flag("watch", "docs", "no description", "No comment says what it is for.");
    if (f.loc[i] > p.longFile) flag("watch", "length", "very long", `${fmt(f.loc[i])} lines. Above ${p.longFile} a file is hard to take in.`);
    if (f.dup[i]) flag("watch", "duplication", "copied code", "Some of its code also exists somewhere else.");
    if (f.path.length >= p.blastMinFiles && wide >= p.blastShare) flag("watch", "blast", "wide effect", `A change here can affect ${Math.round(wide)}% of all files.`);
    if (repo.misplaced?.some((m) => m.file === i)) flag("watch", "drift", "wrong folder?", "Its content and its imports point to another module.");
    return out;
  };
  const flagChip = (x, tag = "span") => CG.hover(h(tag, { class: "chip " + x.kind, href: tag === "a" ? CG.href("c", x.key) : null }, x.text), () => ({ title: x.text, text: [x.why], hint: tag === "a" ? "Click to learn about this check" : "" }));

  /* ---------- what it needs on the left, who needs it on the right ---------- */
  const depsGraph = (i) => {
    const repo = CG.state.repo, f = repo.files;
    const byRank = (a, b) => f.rank[b[0]] - f.rank[a[0]] || f.path[a[0]].localeCompare(f.path[b[0]]);
    const needs = [...repo.out[i]].sort(byRank), users = [...repo.in[i]].sort(byRank);
    const limits = { out: 8, in: 8 };
    const holder = h("div", { class: "stack" });
    const column = (title, rows, side) => {
      const limit = limits[side], shown = rows.slice(0, limit);
      const nodes = shown.map(([j, line]) => {
        const mutual = (side === "in" ? repo.out[i] : repo.in[i]).some(([k]) => k === j);
        const [from, to] = side === "out" ? [i, j] : [j, i];
        return CG.hover(h("button", { class: "node", onclick: () => CG.openFile(j) },
          CG.moduleDot(j), h("span", { style: "min-width:0" }, h("b", {}, base(f.path[j])), h("small", {}, f.mod[j] === f.mod[i] ? "same module" : CG.moduleName(j))),
          mutual ? h("span", { class: "small status-improve" }, "↺ both") : null),
          () => CG.fileCard(j, { rows: [["Import", `${base(f.path[from])} line ${line} imports ${base(f.path[to])}`], ["Module", CG.moduleName(j)], ["Lines", fmt(f.loc[j])], ...(mutual ? [["Note", "they import each other"]] : [])] }));
      });
      const area = side === "out" ? "l" : "r";
      return { nodes, count: shown.length,
        head: h("div", { class: `row between ${area}-head` }, h("h3", {}, title), h("span", { class: "small muted" }, rows.length > limit ? `${limit} of ${fmt(rows.length)}` : fmt(rows.length))),
        more: rows.length > 8 ? h("div", { class: `${area}-more` }, h("button", { class: "chip", onclick: () => { limits[side] = limit > 8 ? 8 : rows.length; draw(); } }, limit > 8 ? "Show fewer" : `Show all ${fmt(rows.length)}`)) : null };
    };
    const wires = (count, height, side, colorOf) => {
      const rowH = 46, top = (height - (count * rowH - 6)) / 2;
      return s("svg", { class: `wires ${side === "out" ? "l" : "r"}-wires`, viewBox: `0 0 70 ${height}`, preserveAspectRatio: "none", style: `height:${height}px`, "aria-hidden": "true" }, Array.from({ length: count }, (_, k) => {
        const y = top + k * rowH + 20, mid = height / 2;
        const d = side === "out" ? `M70,${mid} C30,${mid} 40,${y} 0,${y}` : `M70,${y} C30,${y} 40,${mid} 0,${mid}`;
        return s("g", {}, s("path", { class: "flowline", d, style: `stroke:var(${colorOf(k)})` }), s("path", { d: side === "out" ? `M2,${y} l8,-4 v8 z` : `M2,${mid} l8,-4 v8 z`, style: `fill:var(${colorOf(k)})` }));
      }));
    };
    const draw = () => {
      const L = column("It imports", needs, "out"), R = column("Imported by", users, "in");
      const height = Math.max(L.count, R.count, 3) * 46;
      const centre = h("div", { class: "centre stack tight", style: "align-items:center" }, CG.moduleDot(i), h("b", { class: "strong" }, base(f.path[i])), h("span", { class: "small muted" }, CG.moduleName(i)));
      /* one grid with named places, so that a phone can stack each list under its own heading */
      holder.replaceChildren();
      CG.add(holder, [h("div", { class: "deps" }, L.head,
        h("div", { class: "col l-list" }, L.nodes, L.count ? null : CG.empty("Imports no other file of this repository.")),
        L.more, wires(L.count, height, "out", (k) => repo.moduleColors.of(f.mod[needs[k][0]])), centre,
        wires(R.count, height, "in", (k) => repo.moduleColors.of(f.mod[users[k][0]])), R.head,
        h("div", { class: "col r-list" }, R.nodes, R.count ? null : CG.empty("No file imports this one.")), R.more)]);
    };
    draw();
    return holder;
  };

  const simRow = (i, j, sim) => {
    const repo = CG.state.repo, f = repo.files;
    const imports = repo.out[i].some(([k]) => k === j), used = repo.in[i].some(([k]) => k === j), other = f.mod[j] !== f.mod[i];
    const relation = imports && used ? "they import each other" : imports ? "this file imports it" : used ? "it imports this file" : "no import between them";
    return h("div", { class: "item similar" },
      CG.hover(h("a", { class: "stack tight plainlink", href: CG.fileHref(j) }, h("span", { class: "row nowrap" }, CG.moduleDot(j), h("span", { class: "ellipsis strong" }, base(f.path[j]))), h("span", { class: "small muted ellipsis" }, `${relation} · ${CG.moduleName(j)}`)), () => CG.fileCard(j)),
      h("span", { class: "row nowrap" }, h("span", { class: "grow" }, CG.meter(sim * 100, !imports && !used && other ? "var(--watch-fill)" : "var(--ai)")), h("span", { class: "small num" }, `${Math.round(sim * 100)}%`)),
      h("a", { class: "btn ghost sm", href: CG.compareHref(i, j) }, "Compare"));
  };

  CG.views.file = async (path) => {
    const repo = CG.state.repo, f = repo.files, p = repo.meta.options;
    const i = repo.byPath.get(path);
    if (i === undefined) return CG.views.files();
    const d = await CG.loadDetail(repo.meta.slug);
    const flags = CG.flags(i), github = CG.github(path);
    const mine = CG.findings(repo).all.filter((x) => x.files[0] === i || x.pair?.includes(i));

    const head = h("section", { class: "card stack" },
      h("div", { class: "row between" },
        h("div", { style: "min-width:0" }, h("h1", { class: "path" }, base(path)), h("p", { class: "mono small muted wrap" }, path)),
        h("div", { class: "row" }, h("a", { class: "btn sm", href: CG.codeHref(path) }, "Read the code"), h("a", { class: "btn ghost sm", href: CG.href("map", "file:" + i) }, "Show on map"), github ? h("a", { class: "btn ghost sm", href: github, target: "_blank", rel: "noopener" }, "GitHub ↗") : null)),
      h("p", { class: d.about[i] ? "lead" : "muted" }, d.about[i] || "No comment in the code says what this file is for."),
      h("div", { class: "row" }, CG.hover(h("a", { class: "chip", href: CG.href("files", "module:" + repo.modules[f.mod[i]].id) }, CG.moduleDot(i), CG.moduleName(i)), () => CG.moduleCard(repo.modules[f.mod[i]])), h("span", { class: "chip" }, f.lang[i]), f.layer[i] && f.layer[i] !== "unknown" ? h("span", { class: "chip" }, `${f.layer[i]} layer`) : null),
      CG.facts([["Lines", f.loc[i], f.loc[i] > p.longFile ? `long: over ${p.longFile}` : `limit ${p.longFile}`], ["Hardest method", f.cog[i], f.cog[i] > p.cognitiveLimit ? `too hard: over ${p.cognitiveLimit}` : `difficulty, limit ${p.cognitiveLimit}`],
        ["Files affected by a change", f.dep[i], `of ${fmt(f.path.length)}, through imports`], ["Times changed", f.churn[i], repo.window.phrase], ["Test files using it", f.test[i], f.test[i] ? "they import it" : "none import it"]]));

    const problems = CG.panel(flags.length || mine.length ? "What is wrong and what to do" : "Nothing to fix here",
      flags.length || mine.length ? null : "This file passes every check that looks at single files.",
      flags.length ? h("div", { class: "list" }, flags.map((x) => h("a", { class: "item problem", href: CG.href("c", x.key) }, h("span", { class: "chip " + x.kind }, x.text), h("span", {}, x.why), h("span", { class: "small muted" }, "about this check →")))) : null,
      mine.length ? [h("h3", { class: "section" }, `${plural(mine.length, "action")} for this file`), h("div", { class: "list" }, mine.map((x, k) => CG.actionRow(x, k, false)))] : null);

    const deps = CG.panel("What it needs and who needs it", "Arrows point from a file to what it imports. Click a file to open it; hover to see the import line.", depsGraph(i));

    const symbols = d.symbols[i];
    const maxCog = Math.max(p.cognitiveLimit, ...symbols.map((x) => x[3] || 0));
    const inside = CG.panel("What is inside", symbols.length ? "The bar shows how hard each method is to follow; red is over the limit. Click to read it." : null,
      h("div", { class: "list tall" }, symbols.map(([name, line, loc, cog]) => h("a", { class: "item similar", href: CG.codeHref(path, line, line) },
        h("span", { class: "ellipsis mono" + (cog === null ? " strong" : "") }, name),
        cog === null ? h("span", { class: "small muted" }, "class or type") : h("span", { class: "row nowrap" }, h("span", { class: "grow" }, CG.meter((100 * cog) / maxCog, cog > p.cognitiveLimit ? "var(--bad)" : "var(--accent)")), h("span", { class: "small num" }, cog)),
        h("span", { class: "small muted num" }, plural(loc, "line")))), symbols.length ? null : CG.empty("No classes or methods were found.")));

    const together = repo.cochange.filter(([a, b]) => a === i || b === i).slice(0, 10);
    const history = CG.panel("Changes together with", together.length ? `Files that were often changed in the same commit as this one, ${repo.window.phrase}. “No import” means nothing in the code warns you.` : "No other file regularly changes together with this one.",
      together.length ? h("div", { class: "list" }, together.map(([a, b, n, , linked]) => { const j = a === i ? b : a; return h("div", { class: "item together" },
        CG.fileChip(j), h("span", { class: "small muted" }, `${plural(n, "shared commit")}`), h("span", { class: "chip " + (linked ? "" : "watch") }, linked ? "imported" : "no import"), h("a", { class: "btn ghost sm", href: CG.compareHref(i, j) }, "Compare")); })) : null,
      d.commits?.[i]?.length ? [h("h3", { class: "section" }, "Latest commits"), h("div", { class: "list" }, d.commits[i].map(([date, message]) => h("div", { class: "item commit" }, h("span", { class: "small muted num" }, date), h("span", {}, message))))] : null);

    const related = d.related?.[i] || [];
    const docs = CG.panel("Documentation and tests", null,
      h("h3", { class: "section" }, "Tests that import it"),
      d.tests[i].length ? h("div", { class: "list" }, d.tests[i].map((t) => h("a", { class: "item", href: CG.github(t) || CG.codeHref(t), target: CG.github(t) ? "_blank" : null, rel: "noopener" }, h("span", { class: "dot", style: "background:var(--good)" }), h("span", { class: "ellipsis" }, base(t)), h("span", { class: "small muted" }, "open →"))))
        : h("p", { class: "small muted" }, f.testable[i] ? "None. A test here would catch broken changes early." : "None, and the file holds no methods to test."),
      related.length ? [h("h3", { class: "section" }, "Closest sections in the written docs"), related.map(([c, sim, named]) => {
        const chunk = d.chunks[c], link = CG.github(chunk.path, chunk.line);
        return h("details", {}, h("summary", { class: "wrap" }, h("b", {}, chunk.heading + " "), named ? h("span", { class: "chip good" }, "names this file") : null, h("span", { class: "small muted" }, ` ${base(chunk.path)} · ${Math.round(sim * 100)}% match`)),
          h("p", { class: "small quote" }, chunk.text), link ? h("a", { class: "small", href: link, target: "_blank", rel: "noopener" }, "Read on GitHub ↗") : null);
      })] : null);

    let similar = null;
    if (d.near?.[i]?.length) {
      const list = h("div", { class: "list" });
      const unlinked = ([j]) => !repo.out[i].some(([k]) => k === j) && !repo.in[i].some(([k]) => k === j);
      const types = Object.keys(d.nearType?.[i] || {});
      const draw = (type) => {
        const rows = type === "all" ? d.near[i] : type === "unlinked" ? d.near[i].filter(unlinked) : d.nearType[i][type];
        list.replaceChildren(...rows.map(([j, sim]) => simRow(i, j, sim)));
        if (!rows.length) list.replaceChildren(CG.empty("All of its closest files are already connected to it by an import."));
      };
      draw("all");
      similar = CG.panel("Files about the same thing", "AI compared what each file is about. A high match without an import can mean the same logic exists twice. “Compare” shows both files side by side.",
        CG.segment([["all", "All"], ["unlinked", "Not imported"], ...(types.length > 1 ? types.map((t) => [t, `Only ${t}`]) : [])], "all", draw), list);
    }

    return h("div", { class: "view" }, h("a", { href: CG.href("files") }, "← All files"), head, problems, deps, h("div", { class: "grid2" }, inside, history, docs, similar));
  };

  CG.views.files = (arg) => {
    const repo = CG.state.repo, f = repo.files, p = repo.meta.options;
    /* title, value, what the column means */
    const columns = [
      ["File", (i) => base(f.path[i]), "The file's name. The folder is shown under it."],
      ["Module", (i) => CG.moduleName(i), "The folder group the file belongs to."],
      ["Lines", (i) => f.loc[i], `Lines of code. Over ${p.longFile} is long.`],
      ["Imported by", (i) => repo.in[i].length, "How many files import it directly."],
      ["Affects", (i) => f.dep[i], "How many files could break if it changes, through direct and indirect imports."],
      ["Changes", (i) => f.churn[i], `How often it was changed ${repo.window.phrase}.`],
      ["Difficulty", (i) => f.cog[i], `How hard its hardest method is to follow. Over ${p.cognitiveLimit} is hard.`],
      ["Problems", (i) => CG.flags(i).reduce((n, x) => n + (x.kind === "improve" ? 10 : 1), 0), "The checks this file fails."],
    ];
    const module = arg?.startsWith("module:") ? repo.modules.findIndex((m) => m.id === arg.slice(7)) : -1;
    let sort = 4, down = true, shown = 100, only = "all";
    let query = arg && !arg.startsWith("module:") ? arg : "";
    const body = h("tbody"), count = h("span", { class: "small muted" }), more = h("button", { class: "btn ghost", onclick: () => { shown += 200; draw(); } }, "Show more");
    const head = h("tr");
    const keep = { all: () => true, problems: (i) => CG.flags(i).length > 0, serious: (i) => CG.flags(i).some((x) => x.kind === "improve") };
    const draw = () => {
      const words = query.toLowerCase().split(/\s+/).filter(Boolean);
      const ids = f.path.map((_, i) => i).filter((i) => (module < 0 || f.mod[i] === module) && words.every((w) => f.path[i].toLowerCase().includes(w)) && keep[only](i));
      const get = columns[sort][1], values = new Map(ids.map((i) => [i, get(i)]));
      ids.sort((a, b) => { const x = values.get(a), y = values.get(b); return (typeof x === "number" ? x - y : x.localeCompare(y)) * (down ? -1 : 1) || f.path[a].localeCompare(f.path[b]); });
      head.replaceChildren(...columns.map(([name, , note], k) => h("th", { "aria-sort": k === sort ? (down ? "descending" : "ascending") : null },
        CG.hover(h("button", { onclick: () => { down = k === sort ? !down : k > 1; sort = k; draw(); } }, name + (k === sort ? (down ? " ↓" : " ↑") : "")), () => ({ title: name, text: [note], hint: "Click to sort" })))));
      body.replaceChildren(...ids.slice(0, shown).map((i) => {
        const flags = CG.flags(i);
        return h("tr", { onclick: () => CG.openFile(i) },
          h("td", { class: "name" }, CG.hover(h("a", { href: CG.fileHref(i) }, base(f.path[i])), () => CG.fileCard(i)), h("small", {}, dir(f.path[i]))),
          h("td", {}, h("span", { class: "row nowrap" }, CG.moduleDot(i), h("span", {}, CG.moduleName(i)))),
          [2, 3, 4, 5, 6].map((k) => h("td", { class: "num" }, fmt(columns[k][1](i)))),
          h("td", {}, h("span", { class: "row nowrap" }, flags.slice(0, 2).map((x) => flagChip(x)), flags.length > 2 ? CG.hover(h("span", { class: "chip" }, `+${flags.length - 2}`), () => ({ title: "More problems", rows: flags.slice(2).map((x) => [x.text, x.why]) })) : null)));
      }));
      if (!ids.length) body.replaceChildren(h("tr", {}, h("td", { colspan: columns.length }, CG.empty("No file matches."))));
      count.textContent = `${fmt(Math.min(shown, ids.length))} of ${fmt(ids.length)} files shown`;
      more.hidden = ids.length <= shown;
    };
    const input = h("input", { type: "search", placeholder: "Filter by file or folder name…", value: query, "aria-label": "Filter files" });
    input.addEventListener("input", () => { query = input.value; shown = 100; draw(); });
    draw();
    const m = module >= 0 ? repo.modules[module] : null;
    return h("div", { class: "view" },
      CG.intro(m ? `Module ${m.name}` : "All files", m ? m.about || `${plural(m.files, "file")} with ${fmt(m.loc)} lines.` : "Sorted by how many files a change could affect. Click a file to see what it needs, who needs it and what to fix. Hover a column title to learn what it means.",
        m ? h("a", { class: "btn ghost sm", href: CG.href("files") }, "Show all modules") : null),
      h("div", { class: "card stack" }, h("div", { class: "row between" }, h("div", { class: "field grow" }, input),
        CG.segment([["all", "All"], ["problems", "With problems"], ["serious", "Serious only"]], only, (id) => { only = id; shown = 100; draw(); })),
        h("div", { class: "tablewrap" }, h("table", { class: "files" }, h("thead", {}, head), body)), h("div", { class: "row between" }, count, more)));
  };
})();
