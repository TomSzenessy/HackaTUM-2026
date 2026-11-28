/* Every file: a sortable list, and an inspector with what it needs on the left and who needs it on the right. */
(() => {
  CG.flags = (i) => {
    const repo = CG.state.repo, f = repo.files, p = repo.meta.options, out = [];
    const flag = (kind, text, key) => out.push({ kind, text, key });
    if (f.cycle[i]) flag("improve", "in a loop", "cycles");
    if (f.cog[i] > p.cognitiveLimit) flag("improve", `complexity ${f.cog[i]}`, "cognitive");
    if (f.churn[i] >= p.hotChurn && f.cog[i] > p.cognitiveLimit) flag("improve", "complex and busy", "churn");
    if (!f.test[i]) flag("watch", "no test imports it", "tests");
    if (!f.doc[i]) flag("watch", "no doc comment", "docs");
    if (f.loc[i] > p.longFile) flag("watch", "long", "length");
    if (f.dup[i]) flag("watch", "duplicated code", "duplication");
    if (f.dep[i] >= (p.blastShare / 100) * f.path.length) flag("watch", "wide blast radius", "blast");
    if (repo.misplaced?.some((m) => m.file === i)) flag("watch", "looks misplaced", "drift");
    return out;
  };

  const column = (title, rows, i, side, redraw, limit) => {
    const repo = CG.state.repo, f = repo.files;
    const shown = rows.slice(0, limit);
    const nodes = shown.map(([j, line]) => {
      const mutual = (side === "in" ? repo.out[i] : repo.in[i]).some(([k]) => k === j);
      return h("button", { class: "node", onclick: () => CG.openFile(j), title: `${f.path[j]}\n${side === "out" ? "imported at line " + line : "imports this file at line " + line}` },
        CG.moduleDot(j), h("span", { style: "min-width:0" }, h("b", {}, base(f.path[j])), h("small", {}, f.mod[j] === f.mod[i] ? "same module" : CG.moduleName(j))),
        h("span", { class: "small", style: `color:${mutual ? "var(--bad)" : "var(--muted)"}` }, mutual ? "↺ both ways" : "L" + line));
    });
    return { nodes, count: shown.length, head: h("div", { class: "row between" }, h("h3", {}, title), h("span", { class: "small muted" }, rows.length > limit ? `top ${limit} of ${fmt(rows.length)}` : fmt(rows.length))),
      more: rows.length > 8 ? h("button", { class: "chip", onclick: () => redraw(side, limit > 8 ? 8 : rows.length) }, limit > 8 ? "Show less" : `Show all ${fmt(rows.length)}`) : null };
  };

  const wires = (count, height, side, colorOf) => {
    const rowH = 46, top = (height - (count * rowH - 6)) / 2;
    return s("svg", { class: "wires", viewBox: `0 0 70 ${height}`, preserveAspectRatio: "none", style: `height:${height}px` }, Array.from({ length: count }, (_, k) => {
      const y = top + k * rowH + 20, mid = height / 2;
      const d = side === "out" ? `M0,${y} C40,${y} 30,${mid} 70,${mid}` : `M0,${mid} C40,${mid} 30,${y} 70,${y}`;
      return s("path", { class: "flowline", d, style: `stroke:var(${colorOf(k)})` });
    }));
  };

  const depsGraph = (i) => {
    const repo = CG.state.repo, f = repo.files;
    const byRank = (a, b) => f.rank[b[0]] - f.rank[a[0]] || f.path[a[0]].localeCompare(f.path[b[0]]);
    const needs = [...repo.out[i]].sort(byRank), users = [...repo.in[i]].sort(byRank);
    const limits = { out: 8, in: 8 };
    const holder = h("div", { class: "stack" });
    const draw = () => {
      const redraw = (side, n) => { limits[side] = n; draw(); };
      const L = column("← It depends on", needs, i, "out", redraw, limits.out), R = column("It is used by →", users, i, "in", redraw, limits.in);
      const height = Math.max(L.count, R.count, 4) * 46;
      const centre = h("div", { class: "centre stack", style: "align-items:center;gap:6px" }, CG.ring(fileScore(i), 64, 6), h("b", { style: "font-size:15px" }, base(f.path[i])),
        h("span", { class: "small muted" }, CG.moduleName(i)), h("span", { class: "small" }, `${fmt(f.loc[i])} lines · ${fmt(f.dep[i])} files can be affected`));
      holder.replaceChildren(
        h("div", { class: "deps" }, L.head, h("span"), h("span"), h("span"), R.head),
        h("div", { class: "deps" },
          h("div", { class: "col" }, L.nodes, L.count ? null : CG.empty("Imports nothing from this repository.")),
          wires(L.count, height, "out", (k) => repo.moduleColors.of(f.mod[needs[k][0]])),
          centre,
          wires(R.count, height, "in", (k) => repo.moduleColors.of(f.mod[users[k][0]])),
          h("div", { class: "col" }, R.nodes, R.count ? null : CG.empty("Nothing imports this file."))),
        h("div", { class: "deps" }, h("div", {}, L.more), h("span"), h("span"), h("span"), h("div", {}, R.more)));
    };
    draw();
    return holder;
  };
  /* A file's own health: the share of file-level checks it passes. */
  const fileScore = (i) => Math.round(100 * Math.max(0, 1 - sum(CG.flags(i).map((x) => (x.kind === "improve" ? 0.22 : 0.1)))));

  const sourceCard = (path, detailSymbols) => {
    const box = h("div", { class: "stack" });
    let lines = null;
    const github = CG.github(path);
    const show = async (from) => {
      if (!CG.state.live) { const link = CG.github(path, from); if (link) window.open(link, "_blank", "noopener"); return; }
      try {
        lines ||= (await CG.api(`/api/file?repo=${encodeURIComponent(CG.state.repo.meta.slug)}&path=${encodeURIComponent(path)}`)).text.split("\n");
      } catch (e) { box.replaceChildren(h("p", { class: "chip watch" }, e.message)); return; }
      const view = CG.code({ file: path, from: 1, marks: from ? [[from, from]] : [], lines }, { height: 560 });
      box.replaceChildren(view);
      if (from) requestAnimationFrame(() => { const pre = view.querySelector("pre"); pre.scrollTop = Math.max(0, (from - 4) * 19); view.scrollIntoView({ block: "nearest", behavior: "smooth" }); });
    };
    const card = h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Source"),
      h("div", { class: "row" }, CG.state.live ? h("button", { class: "btn sm", onclick: () => show() }, "Show source") : null, github ? h("a", { class: "btn ghost sm", href: github, target: "_blank", rel: "noopener" }, "Open on GitHub ↗") : null)),
      !CG.state.live ? h("p", { class: "small muted" }, "This is a published snapshot: source opens on GitHub. Run the local server to read it here.") : null, box);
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
      d.about[i] ? h("p", {}, d.about[i]) : h("p", { class: "chip watch" }, "No doc comment on the main declaration"),
      related.length ? h("h3", {}, "Closest sections in the Markdown docs") : null,
      related.map(([c, sim, named]) => {
        const chunk = d.chunks[c], link = CG.github(chunk.path, chunk.line);
        return h("details", {}, h("summary", { style: "cursor:pointer;overflow-wrap:anywhere" }, h("b", {}, chunk.heading + " "), named ? h("span", { class: "chip good" }, "names this file") : null, h("span", { class: "small muted" }, ` ${Math.round(sim * 100)}% match · ${base(chunk.path)}`)),
          h("p", { class: "small", style: "white-space:pre-wrap;overflow-wrap:anywhere" }, chunk.text), link ? h("a", { class: "small", href: link, target: "_blank", rel: "noopener" }, "Read on GitHub ↗") : null);
      }),
      h("h3", {}, "Tests that import it"),
      d.tests[i].length ? h("div", { class: "list" }, d.tests[i].map((t) => h("a", { class: "item", href: CG.github(t) || "#", target: "_blank", rel: "noopener" }, h("span", { class: "dot", style: "background:var(--good)" }), h("span", { class: "ellipsis", title: t }, base(t)), h("span", { class: "small muted" }, "↗"))))
        : h("p", { class: "small muted" }, "None found."));

    const similar = h("div", { class: "card stack" });
    if (d.near?.[i]?.length) {
      const types = Object.keys(d.nearType[i] || {});
      const list = h("div", { class: "list" });
      const draw = (type) => {
        const rows = type === "all" ? d.near[i] : type === "unlinked" ? d.near[i].filter(([j]) => !repo.out[i].some(([k]) => k === j) && !repo.in[i].some(([k]) => k === j)) : d.nearType[i][type];
        list.replaceChildren(...rows.map(([j, sim]) => {
          const imports = repo.out[i].some(([k]) => k === j), used = repo.in[i].some(([k]) => k === j);
          const relation = imports ? "it imports this" : used ? "this imports it" : f.mod[j] !== f.mod[i] ? "no link · other module" : "no link";
          return h("div", { class: "item", style: "grid-template-columns:minmax(0,1.4fr) minmax(60px,1fr) auto" },
            h("button", { class: "stack", style: "gap:0", onclick: () => CG.openFile(j), title: f.path[j] }, h("span", { class: "row", style: "gap:6px" }, CG.moduleDot(j), h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[j]))), h("span", { class: "small muted ellipsis" }, `${relation} · ${CG.moduleName(j)}`)),
            h("span", { class: "row", style: "flex-wrap:nowrap" }, h("span", { class: "grow" }, CG.meter(sim * 100, !imports && !used && f.mod[j] !== f.mod[i] ? "var(--watch-fill)" : "var(--ai)")), h("span", { class: "small num" }, Math.round(sim * 100) + "%")),
            h("a", { class: "btn ghost sm", href: CG.href("similar", `compare:${i}:${j}`) }, "Compare"));
        }));
        if (!rows.length) list.replaceChildren(CG.empty("All its closest files are already linked to it."));
      };
      draw("all");
      CG.add(similar, [h("h2", {}, "Similar in meaning"), CG.segment([["all", "All"], ["unlinked", "No import link"], ...(types.length > 1 ? types.map((t) => [t, t]) : [])], "all", draw), list]);
    } else CG.add(similar, [h("h2", {}, "Similar in meaning"), CG.empty("This file was not embedded.")]);

    const together = repo.cochange.filter(([a, b]) => a === i || b === i).slice(0, 10);
    const history = h("div", { class: "card stack" }, h("h2", {}, "History"), CG.facts([["Times changed", f.churn[i], repo.window.phrase], ["Lines rewritten", f.changed[i], repo.window.phrase]]),
      together.length ? h("h3", {}, "Changes together with") : h("p", { class: "small muted" }, "No file regularly changes with this one."),
      h("div", { class: "list" }, together.map(([a, b, n, conf, linked]) => { const j = a === i ? b : a; return h("button", { class: "item", onclick: () => CG.openFile(j) }, CG.moduleDot(j), h("span", { class: "ellipsis", title: f.path[j] }, base(f.path[j])), h("span", { class: "chip " + (linked ? "" : "watch") }, `${n}× · ${linked ? "linked by import" : "no import"}`)); })));

    const symbols = d.symbols[i];
    const maxCog = Math.max(repo.meta.options.cognitiveLimit, ...symbols.map((x) => x[3] || 0));
    const structure = h("div", { class: "card stack" }, h("h2", {}, "What is inside"), h("p", { class: "small muted" }, "Bars show how hard each method is to follow. Click to read it."),
      h("div", { class: "list", style: "max-height:420px;overflow:auto" }, symbols.map(([name, line, loc, cog]) => h("button", { class: "item", style: "grid-template-columns:minmax(0,1.4fr) minmax(60px,1fr) auto", onclick: () => source.show(line) },
        h("span", { class: "ellipsis mono", title: name, style: cog === null ? "font-weight:700" : "" }, name),
        cog === null ? h("span", { class: "small muted" }, "type") : CG.meter((100 * cog) / maxCog, cog > repo.meta.options.cognitiveLimit ? "var(--bad)" : "var(--accent)"),
        h("span", { class: "small muted num" }, `${cog === null ? "" : cog + " · "}${loc} lines`))), symbols.length ? null : CG.empty("No classes or methods found.")));

    const mine = CG.findings(repo).all.filter((x) => x.files[0] === i || (x.pair && x.pair.includes(i)));
    const flags = CG.flags(i);
    const github = CG.github(path);
    return h("div", { class: "view" },
      h("div", { class: "row between" }, h("a", { href: CG.href("files") }, "← All files"), h("div", { class: "row" }, h("a", { class: "btn ghost sm", href: CG.href("map", "file:" + i) }, "Show on map"), github ? h("a", { class: "btn ghost sm", href: github, target: "_blank", rel: "noopener" }, "GitHub ↗") : null)),
      h("section", { class: "card stack" },
        h("div", {}, h("h1", { style: "overflow-wrap:anywhere" }, base(path)), h("p", { class: "mono muted", style: "overflow-wrap:anywhere" }, dir(path))),
        h("div", { class: "row" }, h("a", { class: "chip", href: CG.href("files", "module:" + repo.modules[f.mod[i]].id) }, CG.moduleDot(i), CG.moduleName(i)), h("span", { class: "chip" }, f.lang[i]), h("span", { class: "chip" }, f.layer[i]),
          flags.map((x) => h("a", { class: "chip " + x.kind, href: CG.href("c", x.key) }, x.text)), flags.length ? null : h("span", { class: "chip good" }, "passes every file check")),
        CG.facts([["Lines", f.loc[i]], ["Depends on", repo.out[i].length], ["Used directly by", repo.in[i].length], ["Affected if it breaks", f.dep[i]], ["Hardest method", f.cog[i]], ["Tests", f.test[i]]])),
      h("section", { class: "card" }, depsGraph(i)),
      mine.length ? h("section", { class: "card stack" }, h("h2", {}, "What to do with this file"), h("div", { class: "list" }, mine.map((x) => h("a", { class: "item", href: CG.href("fix", x.id) }, h("span", { class: "dot", style: `background:${statusColor(x.crit.status)}` }), h("span", {}, x.title), h("span", { class: "small muted" }, x.crit.title + " →"))))) : null,
      h("div", { class: "grid2" }, docs, similar, structure, history), source.card);
  };

  CG.views.files = (arg) => {
    const repo = CG.state.repo, f = repo.files;
    const columns = [["File", (i) => base(f.path[i])], ["Module", (i) => CG.moduleName(i)], ["Lines", (i) => f.loc[i]], ["Depends on", (i) => repo.out[i].length], ["Affects", (i) => f.dep[i]], ["Changes", (i) => f.churn[i]], ["Complexity", (i) => f.cog[i]], ["Checks", (i) => CG.flags(i).length]];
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
      head.replaceChildren(...columns.map(([name], k) => h("th", {}, h("button", { onclick: () => { down = k === sort ? !down : k > 1; sort = k; draw(); } }, name + (k === sort ? (down ? " ↓" : " ↑") : "")))));
      body.replaceChildren(...ids.slice(0, shown).map((i) => h("tr", { onclick: () => CG.openFile(i) },
        h("td", { title: f.path[i] }, h("a", { href: CG.fileHref(i) }, base(f.path[i]))), h("td", {}, h("span", { class: "row", style: "flex-wrap:nowrap;gap:6px" }, CG.moduleDot(i), h("span", { class: "ellipsis", style: "max-width:220px" }, CG.moduleName(i)))),
        [2, 3, 4, 5, 6].map((k) => h("td", { class: "num" }, fmt(columns[k][1](i)))),
        h("td", {}, h("span", { class: "row", style: "gap:3px;flex-wrap:nowrap" }, CG.flags(i).map((x) => h("span", { class: "dot", title: x.text, style: `background:${statusColor(x.kind)}` })))))));
      count.textContent = `${fmt(ids.length)} of ${fmt(f.path.length)} files`;
      more.hidden = ids.length <= shown;
    };
    const input = h("input", { type: "search", placeholder: "Filter by name or folder…", value: query, "aria-label": "Filter files" });
    input.addEventListener("input", () => { query = input.value; shown = 100; draw(); });
    draw();
    return h("div", { class: "view" },
      h("div", { class: "row between" }, h("div", {}, h("h1", {}, module >= 0 ? repo.modules[module].name : "Files"), h("p", { class: "muted" }, module >= 0 ? repo.modules[module].about || "" : "Click any file to see what it needs, who needs it, its docs and its look-alikes.")),
        h("div", { class: "row" }, module >= 0 ? h("a", { class: "chip", href: CG.href("files") }, "All modules ✕") : null, count)),
      h("div", { class: "card stack" }, h("div", { class: "field" }, input), h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, head), body)), more));
  };
})();
