/* What AI embeddings and Git history add: topics, look-alikes, undocumented files, search, and how the code changes. */
(() => {
  const fileSide = (i) => {
    const f = CG.state.repo.files;
    return CG.hover(h("a", { class: "stack tight plainlink", href: CG.fileHref(i) },
      h("span", { class: "row nowrap" }, CG.moduleDot(i), h("span", { class: "ellipsis strong" }, base(f.path[i]))), h("span", { class: "small muted ellipsis" }, CG.moduleName(i))), () => CG.fileCard(i));
  };
  /* Two files, what they have in common, and the way to see it. */
  const pairRow = (a, b, share, note, extra) => h("div", { class: "item pairrow" }, fileSide(a),
    h("span", { class: "stack tight middle" }, h("span", { class: "small num" }, note), CG.meter(share * 100, "var(--ai)"), extra || null),
    fileSide(b), h("a", { class: "btn ghost sm", href: CG.compareHref(a, b) }, "Compare"));

  const tabs = {
    topics: ["Topics", async () => {
      const repo = CG.state.repo, f = repo.files;
      const cards = repo.topics.map((name, t) => {
        const ids = f.path.map((_, i) => i).filter((i) => f.cluster[i] === t);
        const byModule = [...d3.rollup(ids, (v) => v.length, (i) => f.mod[i])].sort((a, b) => b[1] - a[1]);
        let covered = 0, spread = 0;
        while (covered < 0.8 * ids.length) covered += byModule[spread++][1];
        return { name, ids, byModule, spread };
      }).filter((c) => c.ids.length).sort((a, b) => b.spread - a.spread);
      const segmentCard = (m, k, total) => () => ({ title: repo.modules[m].name, rows: [["Files about this topic", `${fmt(k)} of ${fmt(total)}`]], hint: "Click to list the module's files" });
      return [h("p", { class: "how" }, "AI grouped the files by what they are about, whatever folder they are in. The coloured strip shows which modules a topic lives in: one colour means it has one home, many colours mean you have to look in many places."),
        h("div", { class: "grid3" }, cards.map((c) => h("div", { class: "card stack" },
          h("div", { class: "row between" }, h("h2", {}, c.name), h("span", { class: "chip " + (c.spread > 6 ? "watch" : "") }, c.spread === 1 ? "mostly 1 module" : `spread over ${c.spread} modules`)),
          h("div", { class: "strip" }, c.byModule.slice(0, 9).map(([m, k]) => CG.hover(h("a", { href: CG.href("files", "module:" + repo.modules[m].id), "aria-label": `${repo.modules[m].name}: ${k} files`, style: `flex:${k};background:var(${repo.moduleColors.of(m)})` }), segmentCard(m, k, c.ids.length))),
            c.byModule.length > 9 ? h("span", { style: `flex:${sum(c.byModule.slice(9).map((x) => x[1]))};background:var(--cx)` }) : null),
          h("p", { class: "small muted" }, `${plural(c.ids.length, "file")}, mostly in ${c.byModule.slice(0, 2).map(([m]) => repo.modules[m].name).join(" and ")}. Typical ones:`),
          h("div", { class: "row" }, [...c.ids].sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 4).map(CG.fileChip)))))];
    }],
    alike: ["Look-alikes", async () => {
      const repo = CG.state.repo;
      if (!repo.bridges.length) return [h("div", { class: "card" }, CG.empty("No two files in different modules look alike without being connected."))];
      const kinds = [...new Set(repo.bridges.map((b) => b.kind))].sort();
      const list = h("div", { class: "list" });
      const draw = (kind) => list.replaceChildren(...repo.bridges.filter((b) => kind === "all" || b.kind === kind).sort((a, b) => b.sim - a.sim).slice(0, 60).map((b) => pairRow(b.a, b.b, b.sim, `${Math.round(b.sim * 100)}% alike`)));
      draw("all");
      return [CG.panel("Files that look alike but are not connected", "Both files are about almost the same thing, sit in different modules and never import each other. That can be copied code, the same data described twice, or one rule written two times. Press Compare to see which.",
        kinds.length > 1 ? CG.segment([["all", `All ${repo.bridges.length}`], ...kinds.map((k) => [k, `${k} ${repo.bridges.filter((b) => b.kind === k).length}`])], "all", draw) : null, list)];
    }],
    docs: ["Missing docs", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const rows = repo.docGaps || [];
      return [CG.panel("Important files that no written document explains", "Ordered by importance: many files depend on them, and the closest document is a weak match. Write or extend a document for the top ones.",
        rows.length ? h("div", { class: "list" }, rows.slice(0, 40).map((g, k) => CG.hover(h("a", { class: "item gap", href: CG.fileHref(g.file) },
          h("span", { class: "rank" }, k + 1), h("span", { class: "stack tight" }, h("span", { class: "ellipsis strong" }, base(f.path[g.file])), h("span", { class: "small muted" }, `${plural(f.dep[g.file], "file")} could be affected by it · ${g.comment ? "has a comment in the code" : "no comment in the code"}`)),
          h("span", { class: "stack tight small muted" }, h("span", { class: "ellipsis" }, d.chunks[g.chunk]?.heading ? `Closest text: “${d.chunks[g.chunk].heading}”` : "No related text"), h("span", {}, `${d.chunks[g.chunk] ? base(d.chunks[g.chunk].path) + " · " : ""}${g.mentioned ? "mentions the file" : "never mentions the file"}`))), () => CG.fileCard(g.file))))
          : CG.empty("The repository has no written documents to compare with."))];
    }],
    misplaced: ["Wrong folder?", async () => {
      const repo = CG.state.repo;
      return [CG.panel("Files that may belong in another folder", "Two signals have to agree: the file's content reads like another module's files, and it imports that module more than its own. Check before moving.",
        repo.misplaced.length ? h("div", { class: "list" }, repo.misplaced.map((m) => h("div", { class: "item moved" }, fileSide(m.file),
          h("span", { class: "row" }, h("span", { class: "chip" }, `now: ${CG.moduleName(m.file)}`), "→", h("span", { class: "chip blue" }, `fits: ${CG.moduleById(m.to)}`)),
          h("span", { class: "small muted" }, `${plural(m.similar, "similar file")} there · ${m.links[0]} imports there, ${m.links[1]} at home`))))
          : CG.empty("No file looks misplaced."))];
    }],
    search: ["Search", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const byMeaning = Boolean(CG.state.live && repo.topics);
      const results = h("div", { class: "list" });
      const note = h("p", { class: "how" }, byMeaning ? "Describe in your own words what the code does, then press Enter." : "Searches file names and code comments. Searching by meaning needs the local server and an analysis with embeddings.");
      const input = h("input", { class: "url", type: "search", placeholder: "For example: where are passwords checked?", "aria-label": "Search the code" });
      const show = (hits, scale) => { results.replaceChildren(...hits.map(([i, score]) => h("a", { class: "item hit", href: CG.fileHref(i) }, fileSide(i),
        CG.meter((100 * score) / scale, "var(--ai)"), h("span", { class: "small muted clamp" }, d.about[i] || d.symbols[i].slice(0, 5).map((x) => x[0]).join(", "))))); if (!hits.length) results.replaceChildren(CG.empty("Nothing found. Try other words.")); };
      const run = async () => {
        const q = input.value.trim();
        if (!q) return;
        if (byMeaning) {
          note.textContent = "Searching…";
          try {
            const r = await CG.api(`/api/search?repo=${encodeURIComponent(repo.meta.slug)}&q=${encodeURIComponent(q)}`);
            const hits = r.hits.map(([p, score]) => [repo.byPath.get(p), score]).filter((x) => x[0] !== undefined);
            note.textContent = `Matched by meaning. This search cost ${money(r.usd)}.`;
            show(hits, Math.max(0.01, hits[0]?.[1] || 1));
          } catch (e) { note.textContent = e.message; }
          return;
        }
        const words = q.toLowerCase().split(/\W+/).filter((w) => w.length > 2);
        const hits = f.path.map((p, i) => {
          const name = base(p).toLowerCase(), text = `${p} ${d.about[i]} ${d.symbols[i].map((x) => x[0]).join(" ")}`.toLowerCase();
          return [i, sum(words.map((w) => (name.includes(w) ? 3 : text.includes(w) ? 1 : 0)))];
        }).filter((x) => x[1]).sort((a, b) => b[1] - a[1] || f.rank[b[0]] - f.rank[a[0]]).slice(0, 30);
        show(hits, Math.max(1, hits[0]?.[1] || 1));
      };
      return [h("div", { class: "card stack" }, h("form", { class: "row nowrap", onsubmit: (e) => { e.preventDefault(); run(); } }, input, h("button", { class: "btn", type: "submit" }, "Search")), note, results)];
    }],
  };

  CG.views.similar = async (arg) => {
    const repo = CG.state.repo;
    const available = Object.keys(tabs).filter((k) => repo.topics || k === "search");
    const tab = available.includes(arg) ? arg : available[0];
    const content = await tabs[tab][1]();
    return h("div", { class: "view" },
      CG.intro("Explore by meaning", "AI compared what every file is about. Use it to find where a topic lives, spot look-alikes, and search without knowing any file names.",
        h("div", { class: "segment" }, available.map((k) => h("button", { "aria-pressed": String(k === tab), onclick: () => CG.go("similar", k) }, tabs[k][0])))),
      repo.topics ? null : h("p", { class: "note-line" }, "This analysis ran without AI embeddings, so only the keyword search is available. ", h("a", { href: "#/new" }, "Run it again with embeddings on.")), content);
  };

  CG.views.history = () => {
    const repo = CG.state.repo, f = repo.files, crit = CG.criteria(repo), p = repo.meta.options;
    const intro = CG.intro("How the code changes", repo.meta.commits ? `Read from ${fmt(repo.meta.commits)} commits that touch the analysed files, ${repo.window.phrase}.` : "This analysis has no Git history, so nothing can be shown here.");
    if (!repo.meta.commits) return h("div", { class: "view" }, intro);

    const months = repo.monthly.slice(-24);
    const timeline = CG.responsive((W) => {
      const bw = W / Math.max(1, months.length), max = Math.max(1, ...months.map((m) => m[1])), every = Math.ceil(52 / bw);
      return s("svg", { width: W, height: 150 }, months.map(([month, count], k) => {
        const height = Math.max(count ? 2 : 0, (108 * count) / max);
        return CG.hover(s("g", {}, s("rect", { x: k * bw, y: 0, width: bw, height: 128, style: "fill:transparent" }),
          s("rect", { x: k * bw + bw * 0.15, y: 126 - height, width: Math.max(2, bw * 0.7), height, rx: 4, style: "fill:var(--accent)" }),
          bw > 24 ? s("text", { x: k * bw + bw / 2, y: 120 - height, "text-anchor": "middle", "font-size": 10, "font-weight": 600 }, count) : null,
          (months.length - 1 - k) % every === 0 ? s("text", { class: "muted-t", x: clamp(k * bw + bw / 2, 22, W - 22), y: 144, "text-anchor": "middle", "font-size": 10 }, month) : null),
          () => ({ title: month, text: [plural(count, "commit")] }));
      }));
    });

    const changed = f.path.map((_, i) => i).filter((i) => f.churn[i]);
    const risky = changed.filter((i) => f.churn[i] >= p.hotChurn && f.cog[i] > p.cognitiveLimit).sort((a, b) => f.churn[b] * f.cog[b] - f.churn[a] * f.cog[a]);
    const risk = changed.length ? CG.panel("Where bugs are most likely", "Each dot is a file that changed. Further right: changed more often. Higher: harder to read. The shaded corner is both.",
      CG.riskChart(changed),
      risky.length ? [h("h3", { class: "section" }, `${plural(risky.length, "file is", "files are")} hard to read and changed often`),
        CG.bars(risky.slice(0, 8).map((i) => ({ label: base(f.path[i]), sub: `changed ${f.churn[i]} times · hardest method scores ${f.cog[i]}`, share: (100 * f.churn[i] * f.cog[i]) / (f.churn[risky[0]] * f.cog[risky[0]]), color: "var(--bad)", value: "simplify →", onclick: () => CG.openFile(i), card: () => CG.fileCard(i) }))),
        crit.some((c) => c.key === "churn") ? h("a", { href: CG.href("c", "churn") }, "See what to do about them →") : null]
        : h("p", {}, `No file is both changed ${p.hotChurn} or more times and harder than ${p.cognitiveLimit}. Good.`)) : null;

    const busy = [...changed].sort((a, b) => f.churn[b] - f.churn[a]).slice(0, 10);
    const most = busy.length ? CG.panel("Most changed files", `Number of commits that touched the file, ${repo.window.phrase}.`,
      CG.bars(busy.map((i) => ({ label: base(f.path[i]), sub: CG.moduleName(i), share: (100 * f.churn[i]) / f.churn[busy[0]], value: `${plural(f.churn[i], "change")} · ${short(f.changed[i])} lines`, onclick: () => CG.openFile(i), card: () => CG.fileCard(i) })))) : null;

    const hidden = crit.find((c) => c.key === "hidden");
    const pairs = repo.cochange, unlinked = pairs.filter((c) => !c[4]), linked = pairs.length - unlinked.length;
    const list = h("div", { class: "list" });
    const nothing = { hidden: "Every pair that changes together is connected by an import: the code shows what belongs together.", linked: "No pair that changes together is connected by an import.", all: "No two files were changed together often enough." };
    const draw = (which) => {
      const rows = pairs.filter((c) => which === "all" || c[4] === (which === "linked" ? 1 : 0));
      list.replaceChildren(...rows.slice(0, 25).map(([a, b, n, conf, link]) => pairRow(a, b, conf, `${plural(n, "shared commit")}`, h("span", { class: "chip " + (link ? "" : "watch") }, link ? "connected by import" : "no import"))));
      if (!rows.length) list.replaceChildren(CG.empty(nothing[which]));
      else if (rows.length > 25) list.append(h("p", { class: "small muted" }, `${fmt(rows.length - 25)} more pairs are not shown.`));
    };
    const start = unlinked.length ? "hidden" : "all";
    draw(start);
    const together = CG.panel("Files that change together", `Two files often edited in the same commit depend on each other. If neither imports the other, nothing warns you when you change one and forget the other. The bar shows how often: of the rarer file's commits, the share that also touched the other.`,
      pairs.length ? h("p", {}, h("b", {}, `${fmt(unlinked.length)} of ${fmt(pairs.length)} such pairs`), ` have no import between them${linked ? `; ${fmt(linked)} are connected` : ""}.`) : null,
      CG.segment([["hidden", "Without import"], ["linked", "With import"], ["all", "All pairs"]], start, draw), list,
      hidden?.status && hidden.status !== "good" && hidden.status !== "none" ? h("a", { href: CG.href("c", "hidden") }, "See what to do about them →") : null);

    return h("div", { class: "view" }, intro, CG.panel("Commits per month", months.length < repo.monthly.length ? "The last 24 months. Hover a column for the number." : "Hover a column for the number.", timeline), risk, together, most);
  };
})();
