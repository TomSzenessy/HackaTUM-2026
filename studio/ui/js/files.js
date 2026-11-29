/* Every file: a sortable list, and an inspector with what it needs on the left and who needs it on the right. */
(() => {
  /* Table dots: a name for assistive tech and a card on hover, but not a Tab stop per dot (the row's file link opens the same facts). */
  const rowDot = (x) => { const d = CG.hover(h("span", { class: "dot", role: "img", "aria-label": x.text, style: `background:${statusColor(x.kind)}` }), () => ({ title: x.text, text: [x.why] })); d.setAttribute("tabindex", "-1"); return d; };
  /* The checks a single file fails: a short label, and the reason on hover. Same limits as the repository-wide checks. */
  /* Flags depend only on the report, so each file's list is worked out once per repository: sorting the
     Files table by "Checks" used to rebuild it about N log N times (#77). */
  const flagCache = new WeakMap();
  CG.flags = (i) => {
    const repo = CG.state.repo;
    let memo = flagCache.get(repo);
    if (!memo) flagCache.set(repo, (memo = { lists: [], misplaced: new Set((repo.misplaced || []).map((m) => m.file)), cuts: moduleCuts(repo) }));
    return (memo.lists[i] ||= fileFlags(repo, i, memo));
  };
  /* File -> the module-circle finding whose import to cut sits in it. Such a file is in no file circle itself, yet one
     of its imports keeps whole modules in a circle, so its page must say so (#93). */
  const moduleCuts = (repo) => new Map(CG.findings(repo).all.filter((x) => x.c === "cycles" && x.loop?.level === "module")
    .map((x) => [x.files[0], x]));
  /* The shortest way a file's imports lead back to it, as [file, next file, import line] hops (#93). */
  CG.wayBack = (i) => {
    const repo = CG.state.repo, chain = [i, ...(repo.files.back?.[i] || []), i];
    return chain.length < 3 ? [] : chain.slice(0, -1).map((a, k) => [a, chain[k + 1], repo.out[a].find(([b]) => b === chain[k + 1])?.[1]]);
  };
  const fileFlags = (repo, i, { misplaced, cuts }) => {
    const f = repo.files, p = repo.meta.options, out = [];
    const flag = (kind, key, text, why, href) => out.push({ kind, key, text, why, href });
    const hard = f.cog[i] > p.cognitiveLimit, wide = (100 * f.dep[i]) / f.path.length;
    const way = CG.wayBack(i);
    if (f.cycle[i]) flag("improve", "cycles", "in a circle", way.length
      ? `Its imports lead back to it: ${[...way.map(([a]) => base(f.path[a])), base(f.path[i])].join(" → ")}.` : "Following its imports leads back to it.");
    const cut = cuts.get(i), hop = cut?.loop.hops[0];
    if (cut) flag("improve", "cycles", "closes a module circle", `Its import of ${base(f.path[hop.target])} (line ${hop.line}) keeps `
      + `${cut.facts.find(([label]) => label === "Modules in this circle")?.[1] ?? "several"} modules in a circle; it is the import to cut.`, CG.href("fix", cut.id));
    if (hard && f.churn[i] >= p.hotChurn) flag("improve", "churn", "hard and busy", `Hard to read and changed ${fmt(f.churn[i])} times ${repo.window.phrase}.`);
    else if (hard) flag("improve", "cognitive", "hard method", `Its hardest method scores ${f.cog[i]}; the limit is ${p.cognitiveLimit}.`);
    if (f.testable[i] && !f.test[i]) flag("watch", "tests", "no test", "No test file imports it.");
    if ((f.declares ?? f.testable)[i] && !f.doc[i]) flag("watch", "docs", "no description", "No comment says what it is for.");
    if (f.loc[i] > p.longFile) flag("watch", "length", "very long", `${fmt(f.loc[i])} lines; the limit is ${p.longFile}.`);
    if (f.dup[i]) flag("watch", "duplication", "copied code", "Some of its code also exists elsewhere.");
    if (f.path.length >= p.blastMinFiles && wide >= p.blastShare) flag("watch", "blast", "wide effect", `A change here can affect ${Math.round(wide)}% of all files.`);
    if (misplaced.has(i)) flag("watch", "drift", "wrong folder?", "Its content and imports point to another module.");
    return out;
  };

  /* Commit topics over the whole window, worked out once per repository instead of on every file open (#77). */
  const topicCache = new WeakMap();
  const topicsOf = (repo) => {
    if (!topicCache.has(repo)) topicCache.set(repo, CG.assessCommitTopics(repo.commitTopics, repo.commitTopics.commits.length));
    return topicCache.get(repo);
  };

  /* Arrows run left to right: what the file imports flows into it, and it flows into the files that import it. */
  const ROW = 46;
  const column = (title, rows, i, side, redraw, limit) => {
    const repo = CG.state.repo, f = repo.files;
    const shown = rows.slice(0, limit);
    const nodes = shown.map(([j, line]) => {
      const mutual = (side === "in" ? repo.out[i] : repo.in[i]).some(([k]) => k === j);
      const [from, to] = side === "out" ? [i, j] : [j, i];
      return CG.hover(h("button", { class: "node", "aria-label": f.path[j], onclick: () => CG.openFile(j) },
        CG.moduleDot(j), h("span", { style: "min-width:0" }, h("b", {}, base(f.path[j])), h("small", {}, f.mod[j] === f.mod[i] ? "same module" : CG.moduleName(j))),
        h("span", { class: "small " + (mutual ? "status-improve" : "muted") }, mutual ? "↺ both ways" : "L" + line)),
        () => CG.fileCard(j, { rows: [["Import", `${base(f.path[from])} line ${line} imports ${base(f.path[to])}`], ["Module", CG.moduleName(j)], ["Lines", fmt(f.loc[j])], ...(mutual ? [["Note", "they import each other"]] : [])] }), true);
    });
    const area = side === "out" ? "l" : "r";
    return { nodes, count: shown.length, head: h("div", { class: `row between ${area}-head` }, h("h3", {}, title), h("span", { class: "small muted" }, rows.length > limit ? `top ${limit} of ${fmt(rows.length)}` : fmt(rows.length))),
      more: rows.length > 8 ? h("div", { class: `${area}-more` }, h("button", { class: "chip", onclick: () => redraw(side, limit > 8 ? 8 : rows.length) }, limit > 8 ? "Show less" : `Show all ${fmt(rows.length)}`)) : null };
  };

  const wires = (count, height, side, colorOf) => {
    const top = (height - (count * ROW - 6)) / 2, mid = height / 2;
    const head = (y, color) => s("path", { class: "head", d: `M69,${y} l-8,-4.5 v9 z`, style: `fill:${color}` });
    return s("svg", { class: `wires ${side === "out" ? "l" : "r"}-wires`, viewBox: `0 0 70 ${height}`, preserveAspectRatio: "none", style: `height:${height}px`, "aria-hidden": "true" }, Array.from({ length: count }, (_, k) => {
      const y = top + k * ROW + 20, color = `var(${colorOf(k)})`;
      const d = side === "out" ? `M0,${y} C40,${y} 30,${mid} 62,${mid}` : `M0,${mid} C40,${mid} 30,${y} 62,${y}`;
      return [s("path", { class: "flowline", d, style: `stroke:${color}` }), side === "in" ? head(y, color) : null];
    }), side === "out" && count ? head(mid, "var(--accent)") : null);
  };

  const depsGraph = (i) => {
    const repo = CG.state.repo, f = repo.files;
    const byRank = (a, b) => f.rank[b[0]] - f.rank[a[0]] || f.path[a[0]].localeCompare(f.path[b[0]]);
    const needs = [...repo.out[i]].sort(byRank), users = [...repo.in[i]].sort(byRank);
    const limits = { out: 8, in: 8 };
    const holder = h("div", {});
    const fitLabels = () => {
      for (const label of holder.querySelectorAll(".node b, .node small")) {
        label.style.visibility = label.scrollWidth > label.clientWidth ? "hidden" : "";
      }
    };
    const draw = () => {
      const redraw = (side, n) => { limits[side] = n; draw(); };
      const L = column("It imports", needs, i, "out", redraw, limits.out), R = column("Imported by", users, i, "in", redraw, limits.in);
      const height = Math.max(L.count, R.count, 3) * ROW;
      const centre = h("a", { class: "centre plainlink", href: CG.codeHref(f.path[i]) }, CG.ring(fileScore(i), 46, 5), h("b", {}, base(f.path[i])));
      CG.hover(centre, () => CG.fileCard(i, { hint: "Click to inspect code" }));
      /* one grid with named places, so that a phone can stack each list under its own heading */
      CG.replace(holder);
      CG.add(holder, [h("div", { class: "deps" }, L.head,
        h("div", { class: "col l-list" }, L.nodes, L.count ? null : CG.empty("Imports nothing from this repository.")),
        L.more, wires(L.count, height, "out", (k) => repo.moduleColors.of(f.mod[needs[k][0]])), centre,
        wires(R.count, height, "in", (k) => repo.moduleColors.of(f.mod[users[k][0]])), R.head,
        h("div", { class: "col r-list" }, R.nodes, R.count ? null : CG.empty("Nothing imports this file.")), R.more)]);
      fitLabels();
    };
    draw();
    const observer = new ResizeObserver(fitLabels);
    holder.onMount = () => { observer.observe(holder); document.fonts.ready.then(fitLabels); };
    holder.onUnmount = () => observer.disconnect();
    return holder;
  };
  /* A file's own health: the share of file-level checks it passes. */
  const fileScore = (i) => Math.round(100 * Math.max(0, 1 - sum(CG.flags(i).map((x) => (x.kind === "improve" ? 0.22 : 0.1)))));

  const sourceCard = (path) => {
    const box = h("div", { class: "stack" });
    let viewer = null;
    const show = async (from, to) => {
      if (!viewer) {
        const text = await CG.fileText(path);
        if (text === null) { CG.replace(box, CG.noSource(path)); return; }
        viewer = CG.viewer(path, text, [], { height: "560px" });
        CG.replace(box, viewer.el);
      }
      if (from) requestAnimationFrame(() => { viewer.el.scrollIntoView({ block: "nearest", behavior: "smooth" }); viewer.show(from, to || from); });
    };
    const github = CG.github(path);
    const card = h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Source"),
      h("div", { class: "row" }, h("button", { class: "btn sm", onclick: () => show() }, "Show source"), h("a", { class: "btn ghost sm", href: CG.codeHref(path) }, "Full page with marked lines"), github ? h("a", { class: "btn ghost sm", href: github, target: "_blank", rel: "noopener" }, "GitHub ↗") : null)), box);
    return { card, show };
  };

  CG.views.file = async (path) => {
    const repo = CG.state.repo, f = repo.files;
    const i = repo.byPath.get(path);
    if (i === undefined) return CG.views.files();
    const d = await CG.loadDetail(repo.meta.slug);
    const source = sourceCard(path);
    const related = d.related?.[i] || [];
    const docs = h("div", { class: "card stack" }, h("h2", {}, "Documentation"),
      d.about[i] ? h("p", {}, d.about[i]) : h("p", { class: "small muted" }, (f.declares ?? f.testable)[i] ? "No comment in the code says what this file is for." : "It defines nothing of its own, so there is nothing to describe."),
      related.length ? h("h3", {}, "Closest sections in the Markdown docs") : null,
      related.map(([c, sim, named]) => {
        const chunk = d.chunks[c], link = CG.github(chunk.path, chunk.line);
        return h("details", {}, h("summary", { style: "cursor:pointer;overflow-wrap:anywhere" }, h("b", {}, chunk.heading + " "), named ? h("span", { class: "chip good" }, "names this file") : null, h("span", { class: "small muted" }, ` ${Math.round(sim * 100)}% match · ${base(chunk.path)}`)),
          h("p", { class: "small", style: "white-space:pre-wrap;overflow-wrap:anywhere" }, chunk.text), link ? h("a", { class: "small", href: link, target: "_blank", rel: "noopener" }, "Read on GitHub ↗") : null);
      }),
      h("h3", {}, "Tests that import it"),
      d.tests[i].length ? h("div", { class: "list" }, d.tests[i].map((t) => h("a", { class: "item", href: CG.github(t) || CG.codeHref(t), target: CG.github(t) ? "_blank" : null, rel: "noopener", title: t }, h("span", { class: "dot", style: "background:var(--good)" }), h("span", { class: "ellipsis" }, base(t)), h("span", { class: "small muted" }, "↗"))))
        : h("p", { class: "small muted" }, "None found."));

    const similar = h("div", { class: "card stack" });
    if (d.near?.[i]?.length) {
      const types = Object.keys(d.nearType[i] || {});
      const list = h("div", { class: "list" });
      const draw = (type) => {
        const rows = type === "all" ? d.near[i] : type === "unlinked" ? d.near[i].filter(([j]) => !repo.out[i].some(([k]) => k === j) && !repo.in[i].some(([k]) => k === j)) : d.nearType[i][type];
        CG.replace(list, ...rows.map(([j, sim]) => {
          const imports = repo.out[i].some(([k]) => k === j), used = repo.in[i].some(([k]) => k === j);
          const relation = imports ? "it imports this" : used ? "this imports it" : f.mod[j] !== f.mod[i] ? "no link · other module" : "no link";
          return h("div", { class: "item similar" },
            CG.hover(h("a", { class: "stack tight plainlink", href: CG.fileHref(j) }, h("span", { class: "row nowrap" }, CG.moduleDot(j), h("span", { class: "ellipsis strong" }, base(f.path[j]))), h("span", { class: "small muted ellipsis" }, `${relation} · ${CG.moduleName(j)}`)), () => CG.fileCard(j)),
            h("span", { class: "row", style: "flex-wrap:nowrap" }, h("span", { class: "grow" }, CG.meter(sim * 100, !imports && !used && f.mod[j] !== f.mod[i] ? "var(--watch-fill)" : "var(--ai)")), h("span", { class: "small num" }, Math.round(sim * 100) + "%")),
            h("a", { class: "btn ghost sm", href: CG.compareHref(i, j) }, "Compare"));
        }));
        if (!rows.length) CG.replace(list, CG.empty("All its closest files are already linked to it."));
      };
      draw("all");
      CG.add(similar, [h("h2", {}, "Similar in meaning"), CG.segment([["all", "All"], ["unlinked", "No import link"], ...(types.length > 1 ? types.map((t) => [t, t]) : [])], "all", draw), list]);
    } else CG.add(similar, [h("h2", {}, "Similar in meaning"), CG.empty("This file was not embedded.")]);

    const together = repo.cochange.filter(([a, b]) => a === i || b === i).slice(0, 10);
    const fileTopics = repo.commitTopics ? topicsOf(repo).files.find((x) => x.file === i) : null;
    const history = h("div", { class: "card stack" }, h("h2", {}, "History"), CG.facts([["Times changed", f.churn[i], repo.window.phrase], ["Lines rewritten", f.changed[i], repo.window.phrase]]),
      fileTopics ? [h("h3", {}, `Divergent commit topics (${fileTopics.topics.length})`),
        h("div", { class: "stack tight" }, fileTopics.topics.slice(0, 4).map((t) => h("div", { class: "small" }, h("b", {}, `Topic ${t.id + 1} (${t.commits.length}): `), h("span", { class: "muted" }, t.commits[0].subject))))] : null,
      together.length ? h("h3", {}, "Changes together with") : h("p", { class: "small muted" }, "No file regularly changes with this one."),
      h("div", { class: "list" }, together.map(([a, b, n, , linked]) => { const j = a === i ? b : a; return h("div", { class: "item together" }, CG.fileChip(j), h("span", { class: "chip " + (linked ? "" : "watch") }, `${n}× · ${linked ? "linked by import" : "no import"}`), h("a", { class: "btn ghost sm", href: CG.compareHref(i, j) }, "Compare")); })),
      d.commits?.[i]?.length ? h("details", {}, h("summary", {}, "Latest commits"), h("div", { class: "list" }, d.commits[i].map(([date, message]) => h("div", { class: "item commit" }, h("span", { class: "small muted num" }, date), h("span", {}, message))))) : null);

    const symbols = d.symbols[i];
    const maxCog = Math.max(repo.meta.options.cognitiveLimit, ...symbols.map((x) => x[3] || 0));
    const structure = h("div", { class: "card stack" }, h("h2", {}, "What is inside"), h("p", { class: "small muted" }, "Bars show how hard each method is to follow. Click to read it."),
      h("div", { class: "list", style: "max-height:420px;overflow:auto" }, symbols.map(([name, line, loc, cog]) => h("button", { class: "item similar", onclick: () => source.show(line, line + loc - 1) },
        h("span", { class: "ellipsis mono", title: name, style: cog === null ? "font-weight:700" : "" }, name),
        cog === null ? h("span", { class: "small muted" }, "type") : CG.meter((100 * cog) / maxCog, cog > repo.meta.options.cognitiveLimit ? "var(--bad)" : "var(--accent)"),
        h("span", { class: "small muted num" }, `${cog === null ? "" : cog + " · "}${loc} lines`))), symbols.length ? null : CG.empty("No classes or methods found.")));

    const mine = CG.findings(repo).all.filter((x) => x.files[0] === i || x.pair?.includes(i));
    const flags = CG.flags(i);
    const wayBack = f.cycle[i] ? CG.wayBack(i) : [];
    const github = CG.github(path);
    const dependencies = depsGraph(i);
    const view = h("div", { class: "view" },
      h("div", { class: "row between" }, h("a", { href: CG.href("files") }, "← All files"),
        h("div", { class: "row" }, h("a", { class: "btn sm", href: CG.codeHref(path) }, "Inspect code"),
          h("a", { class: "btn ghost sm", href: CG.href("map", "file:" + i) }, "Show on map"),
          github ? h("a", { class: "btn ghost sm", href: github, target: "_blank", rel: "noopener" }, "GitHub ↗") : null)),
      h("section", { class: "card stack" },
        h("div", {}, h("h1", { style: "overflow-wrap:anywhere" }, base(path)), h("p", { class: "mono muted", style: "overflow-wrap:anywhere" }, dir(path))),
        h("div", { class: "row" }, h("a", { class: "chip", href: CG.href("files", "module:" + repo.modules[f.mod[i]].id) }, CG.moduleDot(i), CG.moduleName(i)), h("span", { class: "chip" }, f.lang[i]), f.layer[i] && f.layer[i] !== "unknown" ? h("span", { class: "chip" }, `${f.layer[i]} layer`) : null,
          flags.map((x) => CG.hover(h("a", { class: "chip " + x.kind, href: x.href || CG.href("c", x.key) }, x.text), () => ({ title: x.text, text: [x.why], hint: x.href ? "Click to see how to break it" : "Click to learn about this check" }))), flags.length ? null : h("span", { class: "chip good" }, "passes every file check")),
        CG.facts([["Lines", f.loc[i]], ["It imports", repo.out[i].length], ["Imported by", repo.in[i].length], ["Affected if it breaks", f.dep[i]], ["Hardest method", f.cog[i]], ["Test files", f.test[i]]]),
        wayBack.length ? h("p", { class: "small wrap" }, h("b", {}, "The way back: "), base(path), wayBack.map(([a, b, line]) =>
          [" → ", h("a", { href: CG.codeHref(f.path[a], line), title: `The import in ${base(f.path[a])}, line ${line}` }, base(f.path[b])), h("span", { class: "muted" }, ` (line ${line})`)])) : null),
      h("section", { class: "card" }, dependencies),
      mine.length ? h("section", { class: "card stack" }, h("h2", {}, "What to do with this file"), h("div", { class: "list" }, mine.map((x) => h("a", { class: "item", href: CG.href("fix", x.id) }, h("span", { class: "dot", style: `background:${statusColor(x.crit.status)}` }), h("span", {}, x.title), h("span", { class: "small muted" }, x.crit.title + " →"))))) : null,
      h("div", { class: "grid2" }, docs, similar, structure, history), source.card);
    view.onMount = dependencies.onMount;
    view.onUnmount = dependencies.onUnmount;
    return view;
  };

  CG.views.files = (arg) => {
    const repo = CG.state.repo, f = repo.files;
    const columns = [["File", (i) => base(f.path[i])], ["Module", (i) => CG.moduleName(i)], ["Lines", (i) => f.loc[i]], ["Imports", (i) => repo.out[i].length], ["Affects", (i) => f.dep[i]], ["Changes", (i) => f.churn[i]], ["Complexity", (i) => f.cog[i]], ["Checks", (i) => CG.flags(i).length]];
    let sort = 4, down = true, shown = 100;
    let query = arg && !arg.startsWith("module:") ? arg : "";
    const module = arg?.startsWith("module:") ? repo.modules.findIndex((m) => m.id === arg.slice(7)) : -1;
    const body = h("tbody"), count = h("span", { class: "small muted" }), more = h("button", { class: "btn ghost", onclick: () => { shown += 200; draw(); } }, "Show more");
    const head = h("tr");
    const draw = () => {
      const words = query.toLowerCase().split(/\s+/).filter(Boolean);
      const ids = f.path.map((_, i) => i).filter((i) => (module < 0 || f.mod[i] === module) && words.every((w) => f.path[i].toLowerCase().includes(w)));
      const get = columns[sort][1];
      ids.sort((a, b) => { const x = get(a), y = get(b); return (typeof x === "number" ? x - y : x.localeCompare(y)) * (down ? -1 : 1) || f.path[a].localeCompare(f.path[b]); });
      CG.replace(head, ...columns.map(([name], k) => h("th", {}, h("button", { onclick: () => { down = k === sort ? !down : k > 1; sort = k; draw(); } }, name + (k === sort ? (down ? " ↓" : " ↑") : "")))));
      /* a click on the row opens the file; a click on its link (Cmd/Ctrl/middle click too) is left to the browser */
      CG.replace(body, ...ids.slice(0, shown).map((i) => h("tr", { onclick: (e) => { if (!e.target.closest("a")) CG.openFile(i); } },
        h("td", {}, CG.hover(h("a", { href: CG.fileHref(i) }, base(f.path[i])), () => CG.fileCard(i))), h("td", {}, h("span", { class: "row", style: "flex-wrap:nowrap;gap:6px" }, CG.moduleDot(i), h("span", { class: "ellipsis", style: "max-width:220px" }, CG.moduleName(i)))),
        [2, 3, 4, 5, 6].map((k) => h("td", { class: "num" }, fmt(columns[k][1](i)))),
        h("td", {}, h("span", { class: "row", style: "gap:3px;flex-wrap:nowrap" }, CG.flags(i).map((x) => rowDot(x)))))));
      count.textContent = `${fmt(ids.length)} of ${fmt(f.path.length)} files`;
      more.hidden = ids.length <= shown;
    };
    const input = h("input", { type: "search", placeholder: "Filter by name or folder…", value: query, "aria-label": "Filter files" });
    let typing = 0;  /* sorting thousands of rows on every key press froze big repositories (#77) */
    input.addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(() => { query = input.value; shown = 100; draw(); }, 150); });
    draw();
    return h("div", { class: "view" },
      h("div", { class: "row between" }, h("div", {}, h("h1", {}, module >= 0 ? repo.modules[module].name : "Files"), h("p", { class: "muted" }, module >= 0 ? repo.modules[module].about || "" : "Click any file to see what it needs, who needs it, its docs and its look-alikes.")),
        h("div", { class: "row" }, module >= 0 ? h("a", { class: "chip", href: CG.href("files") }, "All modules ✕") : null, count)),
      h("div", { class: "card stack" }, h("div", { class: "field" }, input), h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, head), body)), more));
  };
})();
