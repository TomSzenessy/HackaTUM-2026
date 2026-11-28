/* What embeddings and Git add: topics, look-alikes, documentation gaps, comparison, search, history. */
(() => {
  const fileSide = (i) => {
    const f = CG.state.repo.files;
    return CG.hover(h("a", { class: "stack tight plainlink", href: CG.fileHref(i) },
      h("span", { class: "row nowrap" }, CG.moduleDot(i), h("span", { class: "ellipsis strong" }, base(f.path[i]))), h("span", { class: "small muted ellipsis" }, `${CG.moduleName(i)} · ${f.lang[i]}`)), () => CG.fileCard(i));
  };
  /* Two files, how much they share, and the way to see it. */
  const pairRow = (a, b, sim, note, extra, open = true) => h("div", { class: "item pairrow" }, fileSide(a),
    h("span", { class: "stack tight middle" }, h("span", { class: "small num" }, note), CG.meter(sim * 100, "var(--ai)"), extra || null),
    fileSide(b), open ? h("a", { class: "btn ghost sm", href: CG.compareHref(a, b) }, "Compare") : h("span"));

  /* A type-ahead over all files. */
  const filePicker = (label, current, onpick) => {
    const f = CG.state.repo.files;
    /* files often share a name, so the folder is what tells them apart */
    const folder = (i) => f.path[i].split("/").slice(0, -1).join("/") || "top folder";
    const input = h("input", { type: "search", placeholder: "Type a file name…", value: current === null ? "" : base(f.path[current]), "aria-label": label });
    const options = h("div", { class: "list", style: "max-height:220px;overflow:auto" });
    input.addEventListener("input", () => {
      const q = input.value.toLowerCase();
      const hits = q.length < 2 ? [] : f.path.map((_, i) => i).filter((i) => f.path[i].toLowerCase().includes(q)).sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 8);
      CG.replace(options, ...hits.map((i) => h("button", { class: "item", onclick: () => onpick(i) }, CG.moduleDot(i), h("span", { class: "ellipsis" }, base(f.path[i])), h("span", { class: "small muted ellipsis", title: f.path[i] }, folder(i)))));
    });
    return h("div", { class: "stack" }, h("label", { class: "field" }, label, input),
      current === null ? null : h("span", { class: "small muted ellipsis", title: f.path[current] }, folder(current)), options);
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
          h("div", { class: "strip" }, c.byModule.slice(0, 9).map(([m, k]) => CG.hover(h("a", { href: CG.href("files", "module:" + repo.modules[m].id), "aria-label": `${repo.modules[m].name}: ${k} files`, style: `flex:${k};background:var(${repo.moduleColors.of(m)})` }), () => ({ title: repo.modules[m].name, rows: [["Files about this topic", `${fmt(k)} of ${fmt(c.ids.length)}`]], hint: "Click to list the module" }))), c.byModule.length > 9 ? h("span", { style: `flex:${sum(c.byModule.slice(9).map((x) => x[1]))};background:var(--cx)` }) : null),
          h("div", { class: "small muted" }, `${fmt(c.ids.length)} files · mostly ${c.byModule.slice(0, 2).map(([m]) => repo.modules[m].name).join(", ")}`),
          h("div", { class: "row" }, [...c.ids].sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 4).map(CG.fileChip)))))];
    }],
    bridges: ["Hidden bridges", async () => {
      const repo = CG.state.repo;
      const kinds = [...new Set(repo.bridges.map((b) => b.kind))].sort();
      const list = h("div", { class: "list" });
      const draw = (kind) => CG.replace(list, ...repo.bridges.filter((b) => kind === "all" || b.kind === kind).sort((a, b) => b.sim - a.sim).slice(0, 60).map((b) => pairRow(b.a, b.b, b.sim, Math.round(b.sim * 100) + "% alike")));
      draw("all");
      return [h("p", { class: "muted" }, "Files in different modules that read almost the same but do not import each other: copies, mirrored types, or the same rule implemented twice."),
        h("div", { class: "card stack" }, kinds.length > 1 ? CG.segment([["all", `All ${repo.bridges.length}`], ...kinds.map((k) => [k, `${k} ${repo.bridges.filter((b) => b.kind === k).length}`])], "all", draw) : null, list, repo.bridges.length ? null : CG.empty("No look-alike pairs above the threshold."))];
    }],
    docs: ["Doc gaps", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const rows = repo.docGaps || [], max = Math.max(1, ...rows.map((g) => g.score));
      return [h("p", { class: "muted" }, "Important files that no document explains, most important first."),
        h("div", { class: "card list" }, rows.slice(0, 40).map((g, k) => CG.hover(h("a", { class: "item gap", href: CG.fileHref(g.file) },
          h("span", { class: "rank" }, k + 1), h("span", { class: "stack", style: "gap:0" }, h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[g.file])), h("span", { class: "small muted" }, `${fmt(f.dep[g.file])} files depend on it · ${g.comment ? "has a code comment" : "no code comment"}`)),
          CG.meter((100 * g.score) / max, "var(--bad)"),
          h("span", { class: "stack small muted", style: "gap:0" }, h("span", { class: "ellipsis", title: d.chunks[g.chunk]?.path }, `closest: ${d.chunks[g.chunk]?.heading || "none"}`), h("span", {}, `${Math.round(g.sim * 100)}% match${g.mentioned ? " · names it" : " · never names it"}`))), () => CG.fileCard(g.file))), rows.length ? null : CG.empty("No Markdown documentation was embedded."))];
    }],
    misplaced: ["Misplaced files", async () => {
      const repo = CG.state.repo, f = repo.files;
      return [h("p", { class: "muted" }, "Both signals agree: the file reads like another module and imports it more than its own."),
        h("div", { class: "card list" }, repo.misplaced.map((m) => h("div", { class: "item moved" }, fileSide(m.file),
          h("span", { class: "row", style: "flex-wrap:nowrap" }, h("span", { class: "chip ellipsis" }, CG.moduleName(m.file)), "→", h("span", { class: "chip blue ellipsis" }, CG.moduleById(m.to))),
          h("span", { class: "small muted" }, `${plural(m.similar, "look-alike")} there · ${m.links[0]} imports there, ${m.links[1]} at home`))), repo.misplaced.length ? null : CG.empty("No file looks misplaced."))];
    }],
    compare: ["Compare", async (a, b) => {
      const repo = CG.state.repo, f = repo.files;
      const go = (x, y) => CG.go("similar", `compare:${x ?? ""}:${y ?? ""}`);
      const pickers = h("div", { class: "grid2" }, h("div", { class: "card" }, filePicker("First file", a, (i) => go(i, b))), h("div", { class: "card" }, filePicker("Second file", b, (i) => go(a, i))));
      if (a === null || b === null || a === b) {
        const mutual = repo.edges.filter(([x, y]) => x < y && repo.out[y].some(([k]) => k === x)).slice(0, 6).map(([x, y]) => [x, y, "import each other"]);
        const found = repo.findings.filter((x) => x.pair).map((x) => [x.pair[0], x.pair[1], x.c === "hidden" ? "change together, no import" : "share a name"]);
        const pairs = [...mutual, ...found].slice(0, 10);
        return [pickers, pairs.length ? h("div", { class: "card stack" }, h("h2", {}, "Pairs worth a look"), h("div", { class: "list" }, pairs.map(([x, y, why]) => h("a", { class: "item", href: CG.compareHref(x, y) }, CG.moduleDot(x), h("span", { class: "wrap" }, `${base(f.path[x])} and ${base(f.path[y])}`), h("span", { class: "small muted" }, why))))) : null];
      }
      const d = await CG.loadDetail(repo.meta.slug);
      const out = (i) => new Set(repo.out[i].map((e) => e[0])), into = (i) => new Set(repo.in[i].map((e) => e[0]));
      const shared = (x, y) => [...x].filter((v) => y.has(v));
      const needs = shared(out(a), out(b)), users = shared(into(a), into(b));
      const sim = d.near?.[a]?.find(([j]) => j === b)?.[1] ?? d.near?.[b]?.find(([j]) => j === a)?.[1];
      const pair = repo.cochange.find(([x, y]) => (x === a && y === b) || (x === b && y === a));
      const relation = out(a).has(b) && out(b).has(a) ? "both ways" : out(a).has(b) || out(b).has(a) ? "one way" : "none";
      const names = (i) => new Set(d.symbols[i].filter((x) => x[3] !== null).map((x) => x[0]));
      const common = shared(names(a), names(b));
      const list = (title, ids) => h("div", { class: "card stack" }, h("h3", {}, `${title}: ${ids.length}`), h("div", { class: "row" }, ids.slice(0, 30).map(CG.fileChip), ids.length ? null : h("span", { class: "small muted" }, "none")));
      return [pickers, h("div", { class: "card stack" }, pairRow(a, b, sim ?? 0, sim === undefined ? "not close" : Math.round(sim * 100) + "% alike", null, false),
        CG.facts([["Meaning", sim === undefined ? "far apart" : `${Math.round(sim * 100)}%`], ["Imports between them", relation], ["Changed together", pair ? plural(pair[2], "commit") : "rarely", pair ? repo.window.phrase : null], ["Method names in common", common.length]]),
        common.length ? h("details", {}, h("summary", { class: "small muted" }, `Show the ${plural(common.length, "shared method name")}`), h("div", { class: "row", style: "margin-top:10px;max-height:220px;overflow:auto" }, common.map((n) => h("span", { class: "chip mono" }, n)))) : null),
        await CG.comparison(a, b), h("div", { class: "grid2" }, list("Both import", needs), list("Both are imported by", users))];
    }],
    search: ["Search by meaning", async () => {
      const repo = CG.state.repo, f = repo.files;
      const d = await CG.loadDetail(repo.meta.slug);
      const results = h("div", { class: "card list", hidden: true });
      const note = h("p", { class: "small muted" }, CG.state.live && repo.topics ? "Describe what the code does, then press Enter." : "Keyword match on names and doc comments. Searching by meaning needs the local server. Press Enter.");
      const input = h("input", { class: "url", type: "search", placeholder: "e.g. where are payments refunded?", "aria-label": "Search the code" });
      const show = (hits, scale) => (results.hidden = false) || CG.replace(results, ...hits.map(([i, score]) => h("button", { class: "item hit", onclick: () => CG.openFile(i) },
        h("span", { class: "stack", style: "gap:0" }, h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap" }, CG.moduleDot(i), h("span", { class: "ellipsis", style: "font-weight:550" }, base(f.path[i]))), h("span", { class: "small muted ellipsis" }, CG.moduleName(i))),
        CG.meter((100 * score) / scale, "var(--ai)"), h("span", { class: "small muted ellipsis" }, d.about[i] || d.symbols[i].slice(0, 5).map((x) => x[0]).join(", ")))), hits.length ? "" : CG.empty("Nothing found."));
      let latest = 0;
      const run = async () => {
        const q = input.value.trim();
        if (!q) return;
        const mine = ++latest;
        if (CG.state.live && repo.topics) {
          note.textContent = "Searching…";
          try {
            const r = await CG.api(`/api/search?repo=${encodeURIComponent(repo.meta.slug)}&q=${encodeURIComponent(q)}`);
            if (mine !== latest) return; /* a newer search was started meanwhile */
            const hits = r.hits.map(([p, score]) => [repo.byPath.get(p), score]).filter((x) => x[0] !== undefined);
            note.textContent = `Matched by meaning through the embedding API · this search cost ${money(r.usd)}.`;
            show(hits, Math.max(0.01, hits[0]?.[1] || 1));
          } catch (e) { if (mine === latest) note.textContent = e.message; }
          return;
        }
        const words = q.toLowerCase().split(/\W+/).filter((w) => w.length > 1); /* keep "db", "ai", "ui", "id" */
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
    const root = h("div", { class: "view" },
      h("div", { class: "row between" }, h("h1", {}, "Similarity"), h("div", { class: "segment" }, available.map((k) => h("button", { "aria-pressed": String(k === tab), onclick: () => CG.go("similar", k) }, tabs[k][0])))),
      repo.topics ? null : h("p", { class: "note-line" }, "This run had embeddings switched off."), content);
    root.onMount = () => root.querySelector(".sidebyside")?.onShown?.();
    return root;
  };

  const evolutionCard = (repo) => {
    const evo = repo.evolution;
    if (!evo) return null;
    const tone = evo.classification === "Healthy Evolution" ? "good" : evo.classification === "AI-Induced Decay" ? "improve" : "watch";
    const signed = (v, suffix = "") => `${v > 0 ? "+" : ""}${fmt(v)}${suffix}`;
    return h("section", { class: "card stack" },
      h("div", { class: "row between" },
        h("div", {}, h("h2", {}, `Evolution since ${evo.baselineDate}`),
          h("p", { class: "small muted" }, `${evo.baselineSha.slice(0, 8)} → ${evo.currentSha.slice(0, 8)}`)),
        h("span", { class: "chip " + tone }, evo.classification)),
      CG.facts([
        ["Lines of code", signed(evo.locDelta), `${fmt(evo.locBefore)} → ${fmt(evo.locAfter)}`],
        ["Engine health", signed(evo.healthDelta), `${evo.healthBefore} → ${evo.healthAfter}`],
        ["Module cycles", `+${evo.newCycles} / -${evo.resolvedCycles}`, "new / resolved"],
        ["Rule violations", `+${evo.newViolations} / -${evo.resolvedViolations}`, "new / resolved"],
        ["Churn change", signed(evo.churnDeltaPct, "%"), "avg commits per file"],
      ]),
      evo.aiVerdict ? h("div", { class: "aibox stack tight" }, h("span", { class: "tag" }, "AI drift verdict"), h("p", { class: "small" }, evo.aiVerdict)) : null,
      evo.hotspotShifts?.length ? h("details", { open: true }, h("summary", {}, `Largest structural shifts (${evo.hotspotShifts.length})`),
        h("div", { class: "list", style: "margin-top:8px" }, evo.hotspotShifts.map((sh) => {
          const row = h(sh.file !== null && sh.file !== undefined ? "a" : "div", { class: "item", href: sh.file !== null && sh.file !== undefined ? CG.fileHref(sh.file) : null },
            h("span", { class: "chip " + (sh.deltaPct > 0 ? "improve" : "good") }, `${sh.metric} ${signed(sh.deltaPct, "%")}`),
            h("span", { class: "stack tight" }, h("span", { class: "strong ellipsis" }, base(sh.path)), h("span", { class: "small muted" }, sh.interpretation)),
            h("span", { class: "small muted num" }, `${fmt(sh.before)} → ${fmt(sh.after)}`));
          return sh.file !== null && sh.file !== undefined ? CG.hover(row, () => CG.fileCard(sh.file)) : row;
        }))) : null);
  };

  const aiEvidenceCard = (repo) => {
    const ev = repo.aiEvidence;
    if (!ev || !ev.aiCommits) return null;
    const tools = Object.entries(ev.tools || {});
    return h("section", { class: "card stack" },
      h("div", { class: "row between" },
        h("h2", {}, `Git-declared AI commits since ${ev.since}`),
        h("span", { class: "chip ai" }, `${fmt(ev.aiCommits)} of ${fmt(ev.commitsTotal)} (${fmt(ev.aiSharePct)}%)`)),
      h("p", { class: "small muted" }, "Counted strictly from Co-authored-by trailers and AI agent bot accounts — never guessed."),
      tools.length ? h("div", { class: "row" }, tools.map(([tool, n]) => h("span", { class: "chip" }, `${tool}: ${fmt(n)}`))) : null,
      CG.facts([["Avg lines / AI commit", ev.avgLinesAi], ["Avg lines / other commit", ev.avgLinesOther]]),
      ev.files?.length ? h("details", {}, h("summary", {}, `Most AI-touched files (${ev.files.length})`),
        h("div", { class: "list", style: "margin-top:8px" }, ev.files.slice(0, 15).map(([fid, aiN, totN, ts]) => CG.hover(
          h("a", { class: "item", href: CG.fileHref(fid) }, CG.moduleDot(fid),
            h("span", { class: "ellipsis strong" }, base(repo.files.path[fid])),
            h("span", { class: "small muted num" }, `${aiN}/${totN} commits · ${ts.join(", ")}`)),
          () => CG.fileCard(fid))))) : null);
  };

  const commitTopicsCard = (repo) => {
    const data = repo.commitTopics;
    if (!data?.commits?.length) return null;
    const available = data.commits.length;
    let windowSize = Math.min(200, available), shown = 8;
    const input = h("input", { type: "number", min: 1, max: available, step: 1, value: windowSize, style: "width:96px", "aria-label": "Recent commits window" });
    const status = h("p", { class: "small muted" });
    const body = h("div", { class: "stack" });
    const commitLink = (sha) => (data.commitUrlPrefix && /^[a-f0-9]{40,64}$/.test(sha) ? data.commitUrlPrefix + sha : null);
    const draw = () => {
      const { files, skipped } = CG.assessCommitTopics(data, windowSize);
      status.textContent = `${plural(files.length, "divergent file")} in ${plural(windowSize, "commit")} · ${fmt(skipped)} skipped (merges, renames, generic messages)`
        + (data.backend ? ` · ${data.backend}${data.model ? " / " + data.model : ""}` : "")
        + (data.shallow ? " · shallow clone" : "");
      if (!files.length) {
        CG.replace(body, CG.empty(windowSize < available ? "No file has ≥ 2 supported commit topics in this window. Increase the commit count." : "No file meets the ≥ 2 topics (≥ 2 commits each) threshold."));
        return;
      }
      const rows = files.slice(0, shown).map(({ file, totalCommits, topics }) => {
        const p = repo.files.path[file];
        return h("div", { class: "topic-file stack", style: "gap:8px" },
          h("div", { class: "row between" },
            CG.hover(h("a", { class: "row nowrap plainlink", href: CG.fileHref(file) }, CG.moduleDot(file), h("b", {}, base(p)), h("span", { class: "small muted ellipsis" }, CG.moduleName(file))), () => CG.fileCard(file)),
            h("span", { class: "small muted num" }, `${plural(topics.length, "topic")} · ${plural(totalCommits, "commit")} · ${plural(repo.in[file].length, "importer")}`)),
          h("div", { class: "grid2" }, topics.slice(0, 4).map((t) => {
            const share = Math.round((100 * t.commits.length) / totalCommits);
            return h("div", { class: "topic-group stack tight" },
              h("span", { class: "small strong" }, `Topic ${t.id + 1} · ${plural(t.commits.length, "commit")} (${share}%)`),
              t.commits.slice(0, 2).map((c) => {
                const href = commitLink(c.sha);
                return h("div", { class: "small muted row between nowrap" },
                  h("span", { class: "ellipsis" }, c.subject),
                  href ? h("a", { class: "mono", href, target: "_blank", rel: "noopener" }, c.sha.slice(0, 8)) : h("code", {}, c.sha.slice(0, 8)));
              }));
          })));
      });
      CG.replace(body, ...rows, files.length > shown ? h("button", { class: "btn ghost sm", onclick: () => { shown += 8; draw(); } }, `Show more (${files.length - shown} remaining)`) : null);
    };
    input.addEventListener("change", () => {
      const v = clamp(Math.round(Number(input.value) || windowSize), 1, available);
      windowSize = v; input.value = v; shown = 8; draw();
    });
    draw();
    return h("section", { class: "card stack" },
      h("div", { class: "row between" },
        h("div", {}, h("h2", {}, "Commit topics (divergent change)"),
          h("p", { class: "small muted" }, "Logic files modified repeatedly for ≥ 2 unrelated commit topics (≥ 2 commits per topic), signalling mixed responsibilities.")),
        h("label", { class: "row small muted" }, "Recent commits", input, `of ${fmt(available)}`)),
      status, body);
  };

  CG.views.history = () => {
    const repo = CG.state.repo, f = repo.files, crit = CG.criteria(repo);
    const intro = h("div", {}, h("h1", {}, "History"), h("p", { class: "muted" }, repo.meta.commits ? `${fmt(repo.meta.commits)} commits touching analysed files, ${repo.window.phrase}.` : "This analysis has no Git history."));
    if (!repo.meta.commits) return h("div", { class: "view" }, intro);
    const months = repo.monthly.slice(-24);
    const aiByMonth = new Map((repo.aiEvidence?.monthly || []).map((x) => [x.month, x.ai_commits || 0]));
    const hasAi = [...aiByMonth.values()].some((v) => v > 0);
    const timeline = CG.responsive((W) => {
      const bw = W / Math.max(1, months.length), max = Math.max(1, ...months.map((m) => m[1])), every = Math.ceil(52 / bw);
      return s("svg", { width: W, height: 150 }, months.map(([month, count], k) => {
        const height = Math.max(count ? 2 : 0, (108 * count) / max);
        const aiN = Math.min(count, aiByMonth.get(month) || 0);
        const aiH = aiN ? Math.max(2, (height * aiN) / Math.max(1, count)) : 0;
        return CG.hover(s("g", {}, s("rect", { x: k * bw, y: 0, width: bw, height: 128, style: "fill:transparent" }),
          s("rect", { x: k * bw + bw * 0.15, y: 126 - height, width: Math.max(2, bw * 0.7), height, rx: 4, style: "fill:var(--accent)" }),
          aiH ? s("rect", { x: k * bw + bw * 0.15, y: 126 - aiH, width: Math.max(2, bw * 0.7), height: aiH, rx: 3, style: "fill:var(--ai)" }) : null,
          bw > 24 ? s("text", { x: k * bw + bw / 2, y: 120 - height, "text-anchor": "middle", "font-size": 10, "font-weight": 600 }, count) : null,
          (months.length - 1 - k) % every === 0 ? s("text", { class: "muted-t", x: clamp(k * bw + bw / 2, 22, W - 22), y: 144, "text-anchor": "middle", "font-size": 10 }, month) : null),
          () => ({ title: month, text: [plural(count, "commit"), aiN ? `${plural(aiN, "AI-declared commit")} (${Math.round((100 * aiN) / count)}%)` : null] }));
      }));
    });
    const changed = f.path.map((_, i) => i).filter((i) => f.churn[i]);
    const busy = [...changed].sort((a, b) => f.churn[b] - f.churn[a]).slice(0, 12);
    const hidden = crit.find((c) => c.key === "hidden");
    const all = repo.cochange, unlinked = all.filter((c) => !c[4]).length, linked = all.length - unlinked;
    const list = h("div", { class: "list" });
    const draw = (which) => {
      const rows = all.filter((c) => which === "all" || c[4] === (which === "linked" ? 1 : 0));
      CG.replace(list, ...rows.slice(0, 25).map(([a, b, n, conf, link]) => pairRow(a, b, conf, plural(n, "shared commit"), h("span", { class: "chip " + (link ? "" : "watch") }, link ? "linked by import" : "no import"))));
      if (!rows.length) CG.replace(list, CG.empty(which === "hidden" ? "Every pair that changes together is linked by an import." : "No such pair."));
    };
    const start = unlinked ? "hidden" : "all";
    draw(start);
    const together = h("div", { class: "card stack" }, h("h2", {}, "Files that change together"),
      all.length ? [h("div", { class: "row", style: "gap:18px" }, CG.ring((100 * linked) / all.length, 84, 9),
          h("p", { class: "grow" }, h("b", {}, `${fmt(linked)} of ${fmt(all.length)} pairs`), " are linked by an import. The others change together without an import.")),
        CG.segment([["hidden", `No import ${unlinked}`], ["linked", `Linked ${linked}`], ["all", "All"]], start, draw), list,
        hidden && hidden.status !== "good" && hidden.status !== "none" ? h("a", { href: CG.href("c", "hidden") }, "See criterion & fixes →") : null]
        : CG.empty("No two files were changed together often enough."));
    return h("div", { class: "view" }, intro,
      evolutionCard(repo),
      h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, "Commits per month"), hasAi ? CG.legend([["var(--accent)", "all commits"], ["var(--ai)", "AI-declared commits"]]) : null),
        months.length ? [h("p", { class: "small muted" }, `Each bar counts commits that touched analysed files, from ${months[0][0]} to ${months.at(-1)[0]}.`), timeline] : CG.empty("No monthly counts are available.")),
      aiEvidenceCard(repo),
      commitTopicsCard(repo),
      changed.length ? h("div", { class: "card stack" }, h("h2", {}, "Where change meets complexity"), CG.riskChart(changed)) : null,
      together,
      busy.length ? h("div", { class: "card stack" }, h("h2", {}, "Most changed files"), CG.bars(busy.map((i) => ({ label: base(f.path[i]), sub: CG.moduleName(i), share: (100 * f.churn[i]) / f.churn[busy[0]], value: `${plural(f.churn[i], "change")} · ${short(f.changed[i])} lines`, onclick: () => CG.openFile(i), card: () => CG.fileCard(i) })))) : null);
  };
})();
