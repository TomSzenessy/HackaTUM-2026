/* What embeddings and Git add: topics, look-alikes, documentation gaps, comparison, search, history. */
(() => {
  const pairRow = (a, b, sim, note) => {
    const f = CG.state.repo.files;
    const side = (i) => h("button", { class: "stack", style: "gap:0;min-width:0", onclick: () => CG.openFile(i), title: f.path[i] },
      h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap" }, CG.moduleDot(i), h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[i]))), h("span", { class: "small muted ellipsis" }, `${CG.moduleName(i)} · ${f.lang[i]}`));
    return h("div", { class: "item", style: "grid-template-columns:minmax(0,1fr) 110px minmax(0,1fr) auto" }, side(a),
      h("span", { class: "stack", style: "gap:2px;align-items:center" }, h("span", { class: "small num" }, note), h("span", { style: "width:100%" }, CG.meter(sim * 100, "var(--ai)"))),
      side(b), h("a", { class: "btn ghost sm", href: CG.href("similar", `compare:${a}:${b}`) }, "Compare"));
  };

  /* A type-ahead over all files. */
  const filePicker = (label, current, onpick) => {
    const f = CG.state.repo.files;
    const input = h("input", { type: "search", placeholder: "Type a file name…", value: current === null ? "" : base(f.path[current]), "aria-label": label });
    const options = h("div", { class: "list", style: "max-height:220px;overflow:auto" });
    input.addEventListener("input", () => {
      const q = input.value.toLowerCase();
      const hits = q.length < 2 ? [] : f.path.map((_, i) => i).filter((i) => f.path[i].toLowerCase().includes(q)).sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 8);
      options.replaceChildren(...hits.map((i) => h("button", { class: "item", onclick: () => onpick(i) }, CG.moduleDot(i), h("span", { class: "ellipsis" }, base(f.path[i])), h("span", { class: "small muted" }, CG.moduleName(i)))));
    });
    return h("div", { class: "stack" }, h("label", { class: "field" }, label, input), options);
  };

  const tabs = {
    topics: ["Topics", async () => {
      const repo = CG.state.repo, f = repo.files;
      const cards = repo.topics.map((name, t) => {
        const ids = f.path.map((_, i) => i).filter((i) => f.cluster[i] === t);
        const byModule = [...d3.rollup(ids, (v) => v.length, (i) => f.mod[i])].sort((a, b) => b[1] - a[1]);
        let covered = 0, spread = 0;
        while (covered < 0.8 * ids.length) covered += byModule[spread++][1];
        return { name, ids, byModule, spread };
      }).sort((a, b) => b.spread - a.spread);
      return [h("p", { class: "muted" }, "Files grouped by what they are about, regardless of folder. A topic spread over many modules means one idea lives in many places."),
        h("div", { class: "grid3" }, cards.map((c) => h("div", { class: "card stack" },
          h("div", { class: "row between" }, h("h2", {}, c.name), h("span", { class: "chip " + (c.spread > 6 ? "improve" : c.spread > 2 ? "watch" : "good") }, `in ${plural(c.spread, "module")}`)),
          h("div", { style: "display:flex;height:12px;border-radius:99px;overflow:hidden;gap:2px" }, c.byModule.slice(0, 9).map(([m, k]) => h("span", { title: `${repo.modules[m].name}: ${k} files`, style: `flex:${k};background:var(${repo.moduleColors.of(m)})` })), c.byModule.length > 9 ? h("span", { style: `flex:${sum(c.byModule.slice(9).map((x) => x[1]))};background:var(--cx)` }) : null),
          h("div", { class: "small muted" }, `${fmt(c.ids.length)} files · mostly ${c.byModule.slice(0, 2).map(([m]) => repo.modules[m].name).join(", ")}`),
          h("div", { class: "row" }, [...c.ids].sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 4).map(CG.fileChip)))))];
    }],
    bridges: ["Hidden bridges", async () => {
      const repo = CG.state.repo;
      const kinds = [...new Set(repo.bridges.map((b) => b.kind))].sort();
      const list = h("div", { class: "list" });
      const draw = (kind) => list.replaceChildren(...repo.bridges.filter((b) => kind === "all" || b.kind === kind).sort((a, b) => b.sim - a.sim).slice(0, 60).map((b) => pairRow(b.a, b.b, b.sim, Math.round(b.sim * 100) + "% alike")));
      draw("all");
      return [h("p", { class: "muted" }, "Files in different modules that read almost the same but do not import each other: copies, mirrored types, or the same rule implemented twice."),
        h("div", { class: "card stack" }, CG.segment([["all", `All ${repo.bridges.length}`], ...kinds.map((k) => [k, `${k} ${repo.bridges.filter((b) => b.kind === k).length}`])], "all", draw), list, repo.bridges.length ? null : CG.empty("No look-alike pairs above the threshold."))];
    }],
    docs: ["Doc gaps", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const rows = repo.docGaps || [], max = Math.max(1, ...rows.map((g) => g.score));
      return [h("p", { class: "muted" }, "Important files that no document is close to. Ranked by how many files depend on them, their size, and how weak the best documentation match is."),
        h("div", { class: "card list" }, rows.slice(0, 40).map((g, k) => h("button", { class: "item", style: "grid-template-columns:auto minmax(0,1.5fr) minmax(60px,1fr) minmax(0,1.5fr)", onclick: () => CG.openFile(g.file) },
          h("span", { class: "rank" }, k + 1), h("span", { class: "stack", style: "gap:0" }, h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[g.file])), h("span", { class: "small muted" }, `${fmt(f.dep[g.file])} files depend on it · ${g.comment ? "has a code comment" : "no code comment"}`)),
          CG.meter((100 * g.score) / max, "var(--bad)"),
          h("span", { class: "stack small muted", style: "gap:0" }, h("span", { class: "ellipsis", title: d.chunks[g.chunk]?.path }, `closest: ${d.chunks[g.chunk]?.heading || "none"}`), h("span", {}, `${Math.round(g.sim * 100)}% match${g.mentioned ? " · names it" : " · never names it"}`)))), rows.length ? null : CG.empty("No Markdown documentation was embedded."))];
    }],
    misplaced: ["Misplaced files", async () => {
      const repo = CG.state.repo, f = repo.files;
      return [h("p", { class: "muted" }, "Both signals agree: the file reads like another module and imports it more than its own."),
        h("div", { class: "card list" }, repo.misplaced.map((m) => h("button", { class: "item", style: "grid-template-columns:minmax(0,1.4fr) minmax(0,1.6fr) auto", onclick: () => CG.openFile(m.file) },
          h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap" }, CG.moduleDot(m.file), h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[m.file]))),
          h("span", { class: "row", style: "flex-wrap:nowrap" }, h("span", { class: "chip ellipsis" }, CG.moduleName(m.file)), "→", h("span", { class: "chip blue ellipsis" }, CG.moduleById(m.to))),
          h("span", { class: "small muted" }, `${m.similar} look-alikes · ${m.links[0]} vs ${m.links[1]} links`))), repo.misplaced.length ? null : CG.empty("No file looks misplaced."))];
    }],
    compare: ["Compare", async (a, b) => {
      const repo = CG.state.repo, f = repo.files;
      const go = (x, y) => CG.go("similar", `compare:${x ?? ""}:${y ?? ""}`);
      const pickers = h("div", { class: "grid2" }, h("div", { class: "card" }, filePicker("First file", a, (i) => go(i, b))), h("div", { class: "card" }, filePicker("Second file", b, (i) => go(a, i))));
      if (a === null || b === null) return [h("p", { class: "muted" }, "Pick two files to see how they relate."), pickers];
      const d = await CG.loadDetail(repo.meta.slug);
      const out = (i) => new Set(repo.out[i].map((e) => e[0])), into = (i) => new Set(repo.in[i].map((e) => e[0]));
      const shared = (x, y) => [...x].filter((v) => y.has(v));
      const needs = shared(out(a), out(b)), users = shared(into(a), into(b));
      const sim = d.near?.[a]?.find(([j]) => j === b)?.[1] ?? d.near?.[b]?.find(([j]) => j === a)?.[1];
      const pair = repo.cochange.find(([x, y]) => (x === a && y === b) || (x === b && y === a));
      const relation = out(a).has(b) && out(b).has(a) ? "import each other" : out(a).has(b) ? `${base(f.path[a])} imports the other` : out(b).has(a) ? `${base(f.path[b])} imports the other` : "no import between them";
      const names = (i) => new Set(d.symbols[i].filter((x) => x[3] !== null).map((x) => x[0]));
      const common = shared(names(a), names(b));
      const code = h("div", { class: "grid2" });
      if (CG.state.live) for (const i of [a, b]) {
        const slot = h("div"); code.append(slot);
        CG.api(`/api/file?repo=${encodeURIComponent(repo.meta.slug)}&path=${encodeURIComponent(f.path[i])}`).then((r) => slot.replaceChildren(CG.code({ file: f.path[i], from: 1, lines: r.text.split("\n") }, { height: 520 }))).catch((e) => slot.replaceChildren(h("p", { class: "chip watch" }, e.message)));
      }
      const list = (title, ids) => h("div", { class: "card stack" }, h("h3", {}, `${title}: ${ids.length}`), h("div", { class: "row" }, ids.slice(0, 30).map(CG.fileChip), ids.length ? null : h("span", { class: "small muted" }, "none")));
      return [pickers, h("div", { class: "card stack" }, pairRow(a, b, sim ?? 0, sim === undefined ? "not close" : Math.round(sim * 100) + "% alike"),
        CG.facts([["Meaning", sim === undefined ? "far apart" : `${Math.round(sim * 100)}%`], ["Imports", relation], ["Changed together", pair ? `${pair[2]} commits` : "rarely"], ["Method names in common", common.length]]),
        common.length ? h("div", { class: "row" }, common.map((n) => h("span", { class: "chip mono" }, n))) : null),
        h("div", { class: "grid2" }, list("Both depend on", needs), list("Both are used by", users)), CG.state.live ? code : h("p", { class: "small muted" }, "Run the local server to read both sources side by side.")];
    }],
    search: ["Search by meaning", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const results = h("div", { class: "card list", hidden: true });
      const note = h("p", { class: "small muted" }, CG.state.live && repo.topics ? "Describe what the code does, then press Enter." : "Keyword match on names and doc comments. Searching by meaning needs the local server. Press Enter.");
      const input = h("input", { class: "url", type: "search", placeholder: "e.g. where are payments refunded?", "aria-label": "Search the code" });
      const show = (hits, scale) => (results.hidden = false) || results.replaceChildren(...hits.map(([i, score]) => h("button", { class: "item hit", onclick: () => CG.openFile(i) },
        h("span", { class: "stack", style: "gap:0" }, h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap" }, CG.moduleDot(i), h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[i]))), h("span", { class: "small muted ellipsis" }, CG.moduleName(i))),
        CG.meter((100 * score) / scale, "var(--ai)"), h("span", { class: "small muted ellipsis" }, d.about[i] || d.symbols[i].slice(0, 5).map((x) => x[0]).join(", ")))), hits.length ? "" : CG.empty("Nothing found."));
      const run = async () => {
        const q = input.value.trim();
        if (!q) return;
        if (CG.state.live && repo.topics) {
          note.textContent = "Searching…";
          try {
            const r = await CG.api(`/api/search?repo=${encodeURIComponent(repo.meta.slug)}&q=${encodeURIComponent(q)}`);
            const hits = r.hits.map(([p, score]) => [repo.byPath.get(p), score]).filter((x) => x[0] !== undefined);
            note.textContent = `Matched by meaning through the embedding API · this search cost ${money(r.usd)}.`;
            show(hits, Math.max(0.01, hits[0]?.[1] || 1));
          } catch (e) { note.textContent = e.message; }
          return;
        }
        const words = q.toLowerCase().split(/\W+/).filter((w) => w.length > 2);
        const hits = f.path.map((p, i) => {
          const name = base(p).toLowerCase(), text = `${p} ${d.about[i]} ${d.symbols[i].map((x) => x[0]).join(" ")}`.toLowerCase();
          return [i, sum(words.map((w) => (name.includes(w) ? 3 : text.includes(w) ? 1 : 0)))];
        }).filter((x) => x[1]).sort((a, b) => b[1] - a[1] || f.rank[b[0]] - f.rank[a[0]]).slice(0, 30);
        note.textContent = "Keyword match on names and doc comments. Searching by meaning needs the local server.";
        show(hits, Math.max(1, hits[0]?.[1] || 1));
      };
      return [h("form", { class: "stack", onsubmit: (e) => { e.preventDefault(); run(); } }, input), note, results];
    }],
  };

  CG.views.similar = async (arg) => {
    const repo = CG.state.repo;
    const [kind = "", x, y] = (arg || "").split(":");
    const available = Object.keys(tabs).filter((k) => repo.topics || k === "search" || k === "compare");
    const tab = available.includes(kind) ? kind : available[0];
    const index = (v) => (v === undefined || v === "" || !repo.files.path[Number(v)] ? null : Number(v));
    const content = await tabs[tab][1](index(x), index(y));
    return h("div", { class: "view" },
      h("div", { class: "row between" }, h("h1", {}, "Similarity"), h("div", { class: "segment" }, available.map((k) => h("button", { "aria-pressed": String(k === tab), onclick: () => CG.go("similar", k) }, tabs[k][0])))),
      repo.topics ? null : h("p", { class: "chip watch" }, "This run had embeddings switched off."), content);
  };

  CG.views.history = () => {
    const repo = CG.state.repo, f = repo.files, crit = CG.criteria(repo);
    const months = repo.monthly.slice(-24);
    const max = Math.max(1, ...months.map((m) => m[1]));
    const timeline = s("svg", { viewBox: `0 0 ${Math.max(1, months.length) * 40} 150`, width: "100%", style: "max-height:220px" }, months.map(([month, count], k) => {
      const height = (110 * count) / max;
      return s("g", {}, s("rect", { x: k * 40 + 6, y: 125 - height, width: 28, height, rx: 6, style: "fill:var(--accent)" }), s("text", { x: k * 40 + 20, y: 119 - height, "text-anchor": "middle", "font-size": 9, "font-weight": 600 }, count),
        s("text", { class: "muted-t", x: k * 40 + 20, y: 142, "text-anchor": "middle", "font-size": 9 }, month.slice(2)));
    }));
    const busy = f.path.map((_, i) => i).filter((i) => f.churn[i]).sort((a, b) => f.churn[b] - f.churn[a]).slice(0, 12);
    const hidden = crit.find((c) => c.key === "hidden");
    const linked = hidden?.stats?.linked || 0, total = hidden?.stats?.pairs || 0;
    const pairs = h("div", { class: "list" });
    const draw = (which) => pairs.replaceChildren(...repo.cochange.filter((c) => which === "all" || c[4] === (which === "linked" ? 1 : 0)).slice(0, 30)
      .map(([a, b, n, conf, link]) => pairRow(a, b, conf, `${n}× · ${link ? "imported" : "no import"}`)));
    draw("hidden");
    return h("div", { class: "view" },
      h("div", {}, h("h1", {}, "History"), h("p", { class: "muted" }, `${fmt(repo.meta.commits)} commits that touch the analysed files, ${repo.window.phrase}.`)),
      h("div", { class: "card stack" }, h("h2", {}, "Commits per month"), timeline),
      h("div", { class: "card stack" }, h("h2", {}, "Where change meets complexity"), CG.scatter()),
      h("div", { class: "grid2" },
        h("div", { class: "card stack" }, h("h2", {}, "Most changed files"), CG.bars(busy.map((i) => ({ label: base(f.path[i]), title: f.path[i], share: (100 * f.churn[i]) / f.churn[busy[0]], value: `${f.churn[i]}× · ${short(f.changed[i])} lines`, onclick: () => CG.openFile(i) })))),
        h("div", { class: "card stack" }, h("h2", {}, "Do imports explain what changes together?"),
          total ? h("div", { class: "row", style: "gap:20px" }, CG.ring((100 * linked) / total, 110, 12), h("p", { class: "grow" }, h("b", {}, `${fmt(linked)} of ${fmt(total)} pairs `), "that change together are connected by an import (the ring shows that share). The rest are coupling the dependency graph cannot see.")) : CG.empty("Not enough history."),
          CG.segment([["hidden", "No import"], ["linked", "Imported"], ["all", "All"]], "hidden", draw))),
      h("div", { class: "card stack" }, h("h2", {}, "Pairs that change together"), h("p", { class: "small muted" }, "Bar: share of the rarer file's commits that also touched the other."), pairs));
  };
})();
