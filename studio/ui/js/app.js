/* Header, routing and the quick-find palette. */
(() => {
  const TABS = [["overview", "Overview"], ["fix", "Fix first"], ["files", "Files"], ["map", "Map"], ["similar", "Similarity"], ["history", "History"]];
  /* pages that belong to a tab without having their own */
  const UNDER = { c: "overview", pipeline: "overview", file: "files", code: "files", compare: "similar" };
  const bar = document.getElementById("bar"), main = document.getElementById("main");
  let mounted = null, ticket = 0, current = "overview";

  const aiChip = () => {
    const m = CG.state.repo?.meta;
    if (!m) return null;
    const usage = m.usage;
    const detail = usage.rows.map((r) => `${r.model}: ${fmt(r.input + r.reused)} tokens in${r.output + r.reusedOutput ? `, ${fmt(r.output + r.reusedOutput)} out` : ""} = ${money(r.fullUsd)}`).join("\n");
    const names = [m.ai ? m.llm : null, m.embedded ? "embeddings" : null].filter(Boolean);
    return h("button", { class: "chip ai", title: "What this analysis cost", onclick: () => costDialog(detail) }, names.length ? ["✦ ", h("span", { class: "wide" }, `${m.ai ? m.llm : "Embeddings only"} · `), money(usage.fullUsd)] : "No AI · $0");
  };
  const costDialog = () => {
    const m = CG.state.repo.meta, prices = CG.state.index.prices;
    const box = h("dialog", {}, h("div", { class: "stack", style: "padding:20px" },
      h("div", { class: "row between" }, h("h2", {}, "What this analysis cost"), h("button", { class: "chip", onclick: () => box.close() }, "Close")),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Model", "Tokens in", "Tokens out", "Full price", "Paid last run"].map((t) => h("th", {}, t)))),
        h("tbody", {}, m.usage.rows.map((r) => h("tr", {}, h("td", {}, r.model), h("td", { class: "num" }, fmt(r.input + r.reused)), h("td", { class: "num" }, fmt(r.output + r.reusedOutput)), h("td", { class: "num" }, money(r.fullUsd)), h("td", { class: "num" }, money(r.usd))))))),
      CG.facts([["Total", money(m.usage.fullUsd)], ["Paid last run", money(m.usage.usd)], ["Files embedded", m.embedded], ["Run time", `${m.seconds} s`],
        ...(m.sourceTokens ? [["Whole repo into LLM", `~${short(m.sourceTokens)} tokens`]] : [])]),
      m.usage.unpriced.length ? h("p", { class: "chip watch" }, "No price configured for " + m.usage.unpriced.join(", ")) : null,
      h("div", { class: "row between" },
        h("p", { class: "small muted" }, "Cached answers are free on reruns. ", prices.note, " ", h("a", { href: prices.source, target: "_blank", rel: "noopener" }, "Source"), `, ${prices.date}.`),
        h("a", { class: "btn ghost sm", href: CG.href("pipeline"), onclick: () => box.close() }, "Pipeline view →")),
      h("p", { class: "small muted" }, "AI writes module descriptions, topic names, drift verdicts, and finding reviews. Every score, ranking, and proof is computed deterministically without it.")));
    box.addEventListener("close", () => box.remove());
    box.addEventListener("click", (e) => { if (e.target === box) box.close(); });
    document.body.append(box); box.showModal();
  };

  const magnifier = () => s("svg", { class: "magnifier", viewBox: "0 0 24 24", "aria-hidden": "true" }, s("circle", { cx: 11, cy: 11, r: 7 }), s("path", { d: "M20 20l-3.8-3.8" }));
  const palette = () => {
    const repo = CG.state.repo;
    if (!repo || document.querySelector("dialog[open]")) return;
    const f = repo.files;
    const items = [
      ...TABS.map(([id, t]) => ({ kind: "Page", text: t, go: CG.href(id) })),
      ...CG.criteria(repo).map((c) => ({ kind: "Check", text: c.title, go: CG.href("c", c.key) })),
      ...repo.modules.map((m) => ({ kind: "Module", text: m.name, go: CG.href("files", "module:" + m.id) })),
      ...CG.findings(repo).all.map((x) => ({ kind: "Action", text: x.title, go: CG.href("fix", x.id) })),
    ];
    const list = h("div", { class: "list", style: "max-height:50vh;overflow:auto;padding:8px" });
    const input = h("input", { placeholder: "Find a file, module, check or action…", "aria-label": "Quick find" });
    let hits = [];
    const draw = () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      const match = (t) => words.every((w) => t.toLowerCase().includes(w));
      const files = words.length ? f.path.map((_, i) => i).filter((i) => match(f.path[i])).sort((a, b) => Number(match(base(f.path[b]))) - Number(match(base(f.path[a]))) || f.rank[b] - f.rank[a]).slice(0, 12).map((i) => ({ kind: "File", text: base(f.path[i]), sub: dir(f.path[i]), go: CG.fileHref(i) })) : [];
      hits = [...files, ...items.filter((x) => match(x.text)).slice(0, 14)];
      CG.replace(list, ...hits.map((x) => h("a", { class: "item", href: x.go, onclick: () => box.close() }, h("span", { class: "chip" }, x.kind), h("span", { class: "stack", style: "gap:0" }, h("span", { class: "ellipsis" }, x.text), x.sub ? h("span", { class: "small muted ellipsis" }, x.sub) : null), h("span"))));
    };
    const box = h("dialog", {}, input, list);
    input.addEventListener("input", draw);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" && hits[0]) { location.hash = hits[0].go; box.close(); } });
    box.addEventListener("keydown", (e) => {   // arrows walk input -> results -> input
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const stops = [input, ...list.querySelectorAll("a.item")];
      const at = stops.indexOf(document.activeElement);
      if (at < 0) return;
      e.preventDefault();
      stops[Math.min(stops.length - 1, Math.max(0, at + (e.key === "ArrowDown" ? 1 : -1)))].focus();
    });
    box.addEventListener("close", () => box.remove());
    box.addEventListener("click", (e) => { if (e.target === box) box.close(); });
    document.body.append(box); draw(); box.showModal(); input.focus();
  };

  const ICONS = {
    light: ["M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z", "M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"],
    dark: ["M20 14.5A8.5 8.5 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z"],
  };
  /* One switch for the whole session, so its knob can slide instead of being redrawn. */
  const themeSwitch = (() => {
    const buttons = Object.entries(ICONS).map(([id, paths]) => h("button", { type: "button", "data-id": id, title: `${id === "dark" ? "Dark" : "Light"} mode`, "aria-label": `${id === "dark" ? "Dark" : "Light"} mode`, onclick: () => CG.setTheme(id) },
      s("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" }, paths.map((d) => s("path", { d })))));
    const box = h("div", { class: "theme", role: "group", "aria-label": "Colour theme" }, h("i"), buttons);
    const sync = () => {
      box.dataset.on = CG.theme();
      for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.id === CG.theme()));
    };
    CG.onTheme(sync); sync();
    return box;
  })();

  CG.header = () => {
    const repo = CG.state.repo, index = CG.state.index;
    const pick = h("select", { class: "pick", "aria-label": "Repository" }, index.repos.map((r) => h("option", { value: r.slug }, `${r.name} · ${r.score ?? "–"}`)));
    if (repo) pick.value = repo.meta.slug;
    pick.addEventListener("change", () => { location.hash = `#/${pick.value}/${["overview", "fix", "files", "map", "similar", "history"].includes(current) ? current : "overview"}`; });
    CG.replace(bar, h("div", { class: "bar-row" },
      h("a", { class: "logo", href: repo ? CG.href("overview") : "#/new" }, "check", h("b", {}, "GPT")), index.repos.length ? pick : null,
      h("nav", { class: "tabs" }, repo ? TABS.map(([id, text]) => h("a", { href: CG.href(id), "aria-current": id === (UNDER[current] || current) ? "page" : null }, text)) : null),
      repo ? h("button", { class: "searchbox", "aria-label": "Search files, modules and actions", onclick: palette }, magnifier(), h("span", {}, "Search"), h("kbd", {}, "⌘K")) : null, aiChip(),
      themeSwitch, h("a", { class: "btn sm", href: "#/new" }, "+ Analyse")));
    /* on a narrow screen the tabs scroll sideways: keep the open one visible */
    const tabs = bar.querySelector("nav.tabs"), open = tabs.querySelector("[aria-current]");
    if (open) tabs.scrollLeft = open.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - open.offsetWidth) / 2;
  };

  CG.render = async () => {
    const mine = ++ticket;
    const parts = location.hash.replace(/^#\/?/, "").split("/").map((p) => { try { return decodeURIComponent(p); } catch { return p; } });
    let [slug, view = "overview", ...rest] = parts;
    try {
      if (slug === "new") { view = "new"; rest = parts.slice(1); slug = CG.state.repo?.meta.slug; }
      const known = CG.state.index.repos.find((r) => r.slug === slug) || CG.state.index.repos[0];
      /* a newer navigation may finish first: never let an older one overwrite shared state */
      if (known) {
        const repo = await CG.loadRepo(known.slug);
        if (mine !== ticket) return;
        CG.state.repo = repo;
      } else view = "new";
      if (view === "new" && CG.state.live) {
        const live = await CG.api("/api/status").catch(() => CG.state.live);
        if (mine !== ticket) return;
        CG.state.live = live;
      }
      if (!CG.views[view]) view = "overview";
      current = view;
      const node = await CG.views[view](rest.join("/") || undefined);
      if (mine !== ticket) return;
      mounted?.onUnmount?.();
      document.querySelectorAll("dialog").forEach((d) => d.close());
      CG.header();
      CG.replace(main, node);
      mounted = node;
      node.onMount?.();
    } catch (error) {
      if (mine !== ticket) return;
      console.error(error);
      CG.replace(main, h("div", { class: "card stack" }, h("h2", {}, "This view could not be shown"), h("p", { class: "muted" }, error.message), h("a", { class: "btn", href: "#/" }, "Start over")));
    }
  };

  addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette(); } });
  let last = "";
  addEventListener("hashchange", () => {
    const view = location.hash.split("/").slice(0, 3).join("/");
    const keep = view === last && /\/(fix)\//.test(location.hash);
    last = view;
    if (!keep) scrollTo(0, 0);
    CG.render();
  });

  (async () => {
    try {
      CG.state.index = await CG.json("data/index.json");
    } catch (error) {
      CG.state.index = { repos: [], criteria: [], groups: [], stages: [], defaults: {}, prices: { usdPerMillion: {} } };
      console.error(error);
    }
    try {
      const status = await CG.api("/api/status");
      CG.state.live = status.live ? status : null;
    } catch { CG.state.live = null; }
    CG.render();
  })();
})();
