/* Start an analysis and watch the live animated pipeline flowchart (or replay a completed run). */
(() => {
  const COMMAND = ".venv/bin/python -m studio.server";

  const NODES = [
    { id: "clone", label: "Repository", x: 76, y: 180, unit: "files", desc: "Fetches or opens the Git repository at HEAD (and checks baseline history for Pre-/Post-March 2025 diff)." },
    { id: "scan", label: "Filter", x: 212, y: 180, unit: "source files", desc: "Drops generated code, lockfiles, vendored dependencies, and fixtures; discovers architecture rule files and Markdown docs." },
    { id: "parse", label: "Parse", x: 348, y: 180, unit: "lines read", desc: "Parses every file with tree-sitter AST plugins (Java, TypeScript, Python, C/C++, Go, Rust, …) for classes, methods, and cognitive complexity." },
    { id: "meaning", label: "Embeddings", x: 518, y: 66, unit: "vectors", desc: "Selective semantic vectors for files, methods in large classes, commit subjects, and documentation sections (cached locally)." },
    { id: "graph", label: "Dependencies", x: 518, y: 180, unit: "imports", desc: "NetworkX dependency graph: Fan-In/Out, Tarjan SCC cycles, Louvain communities, and intended vs. actual architecture rules." },
    { id: "history", label: "Git history", x: 518, y: 294, unit: "commits", desc: "Git forensics: churn, co-change coupling, commit-topic divergent change, AI-assisted commit trailers, and baseline snapshot diff." },
    { id: "score", label: "Score & DuckDB", x: 688, y: 180, unit: "checks", desc: "Deterministic 0–100 scoring across all measured criteria, Severity × Reach × Churn ranking, and 6-table DuckDB persistence." },
    { id: "ai", label: "AI Judge", x: 824, y: 180, unit: "tokens", desc: "Sends only the top ranked findings plus exact code slices (never whole repos) for diagnosis, refactoring steps, and drift verdict." },
    { id: "save", label: "Findings", x: 960, y: 180, unit: "to fix", desc: "Writes static report JSON, click-through whole-file source snapshots, and DuckDB artifacts." },
  ];
  const EDGES = [
    ["clone", "scan"], ["scan", "parse"],
    ["parse", "meaning"], ["parse", "graph"], ["scan", "history"],
    ["meaning", "score"], ["graph", "score"], ["history", "score"],
    ["score", "ai"], ["ai", "save"],
  ];
  const BY_ID = Object.fromEntries(NODES.map((n) => [n.id, n]));
  const ORDER = ["clone", "scan", "parse", "graph", "history", "safety", "meaning", "score", "ai", "save"];
  const R = 42, CIRC = 2 * Math.PI * R;

  const costNote = (index, o) => {
    const runs = index.repos.filter((r) => r.usage?.fullUsd && r.files);
    if (!o.ai && !o.meaning) return "No API calls: this run is free.";
    if (!runs.length) return "Cost appears live during the run.";
    const per = (pick) => sum(runs.map((r) => sum(r.usage.rows.filter(pick).map((x) => x.fullUsd || 0)))) / sum(runs.map((r) => r.files));
    const meaning = o.meaning ? per((x) => x.model.includes("embed")) * 1000 : 0;
    const written = runs.map((r) => sum(r.usage.rows.filter((x) => !x.model.includes("embed")).map((x) => x.fullUsd || 0))).filter(Boolean);
    const ai = !o.ai ? "" : written.length ? ` plus ${money(sum(written) / written.length)} for AI text` : " plus a few cents at most for AI text";
    return `Expected cost: about ${money(meaning)} per 1,000 files for embeddings${ai}, based on earlier runs here.`;
  };

  const curvePath = (a, b) => {
    if (a.y === b.y) return `M${a.x + R + 2},${a.y} L${b.x - R - 2},${b.y}`;
    if (b.x - a.x > 200 && b.y > a.y) {
      const x1 = a.x + R * 0.52, y1 = a.y + R * 0.86;
      const x2 = b.x - R - 2, y2 = b.y;
      return `M${x1},${y1} C${x1 + 36},${y2 + 6} ${x2 - 90},${y2} ${x2},${y2}`;
    }
    const x1 = a.x + R * 0.85, y1 = a.y + (b.y > a.y ? R * 0.5 : -R * 0.5);
    const x2 = b.x - R * 0.95, y2 = b.y;
    const mx = (x1 + x2) / 2;
    return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
  };

  /* Build the interactive branching pipeline SVG + live inspector + token contrast panel. */
  const buildPipelineCanvas = () => {
    const svg = s("svg", { class: "pipeline-svg", viewBox: "0 0 1040 360", role: "img", "aria-label": "Analysis pipeline flowchart" });
    const defs = s("defs", {},
      s("filter", { id: "pipe-glow", x: "-30%", y: "-30%", width: "160%", height: "160%" },
        s("feGaussianBlur", { stdDeviation: "4", result: "blur" }),
        s("feMerge", {}, s("feMergeNode", { in: "blur" }), s("feMergeNode", { in: "SourceGraphic" }))));
    svg.append(defs);
    const edgeEls = {}, nodeEls = {};
    const edgeLayer = s("g", {});
    for (const [u, v] of EDGES) {
      const d = curvePath(BY_ID[u], BY_ID[v]);
      const baseLine = s("path", { class: "pipe-edge", d });
      const activeLine = s("path", { class: "pipe-edge-flow", d });
      edgeLayer.append(baseLine, activeLine);
      edgeEls[`${u}>${v}`] = { baseLine, activeLine };
    }
    svg.append(edgeLayer);
    let onSelect = () => {};
    const nodeLayer = s("g", {});
    for (const n of NODES) {
      const bg = s("circle", { class: "pipe-bg", cx: n.x, cy: n.y, r: R });
      const track = s("circle", { class: "pipe-track", cx: n.x, cy: n.y, r: R });
      const arc = s("circle", { class: "pipe-arc", cx: n.x, cy: n.y, r: R, "stroke-dasharray": CIRC, "stroke-dashoffset": CIRC, transform: `rotate(-90 ${n.x} ${n.y})` });
      const num = s("text", { class: "pipe-num", x: n.x, y: n.y - 2, "text-anchor": "middle" }, "–");
      const unit = s("text", { class: "pipe-unit", x: n.x, y: n.y + 15, "text-anchor": "middle" }, n.unit);
      const caption = s("text", { class: "pipe-label", x: n.x, y: n.y + R + 21, "text-anchor": "middle" }, n.label);
      const g = s("g", { class: "pipe-node", tabindex: "0", role: "button", "aria-label": `${n.label}: ${n.desc}`, onclick: () => onSelect(n.id) },
        bg, track, arc, num, unit, caption);
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(n.id); } });
      nodeLayer.append(g);
      nodeEls[n.id] = { g, arc, num, unit };
    }
    svg.append(nodeLayer);

    const inspectTitle = h("h3", {}, "Repository");
    const inspectText = h("p", { class: "small muted" }, NODES[0].desc);
    const inspectDetail = h("p", { class: "small mono muted" }, "");
    const inspectCard = h("div", { class: "card stack tight" }, inspectTitle, inspectText, inspectDetail);

    const llmBar = h("i", { style: "width:0%;background:var(--good)" });
    const llmCount = h("span", { class: "small num" }, "0 tokens");
    const repoBar = h("i", { style: "width:0%;background:var(--accent)" });
    const repoCount = h("span", { class: "small num" }, "–");
    const ratioNote = h("p", { class: "small muted" }, "Deterministic stages run first; the LLM only reviews top ranked findings.");
    const efficiencyCard = h("div", { class: "card stack", style: "gap:10px" },
      h("h3", {}, "AI used only where needed"),
      h("div", { class: "contrast-row" }, h("span", { class: "small muted" }, "checkGPT"), h("div", { class: "meter" }, llmBar), llmCount),
      h("div", { class: "contrast-row" }, h("span", { class: "small muted" }, "LLM reads all"), h("div", { class: "meter" }, repoBar), repoCount),
      ratioNote);

    let selectedId = null, latestState = null;
    const renderInspector = (id) => {
      const n = BY_ID[id] || NODES[0];
      inspectTitle.textContent = n.label;
      inspectText.textContent = n.desc;
      const st = latestState?.nodes?.[n.id];
      inspectDetail.textContent = st?.detail ? `${st.detail}${st.at !== undefined ? ` · ${st.at} s` : ""}` : "";
      for (const node of NODES) nodeEls[node.id].g.classList.toggle("selected", node.id === n.id);
    };
    onSelect = (id) => { selectedId = id; renderInspector(id); };

    const update = (state) => {
      latestState = state;
      for (const n of NODES) {
        const st = state.nodes[n.id] || { status: "idle", progress: 0, value: "–", unit: n.unit };
        const el = nodeEls[n.id];
        el.g.dataset.status = st.status;
        el.arc.setAttribute("stroke-dashoffset", String(CIRC * (1 - clamp(st.progress, 0, 1))));
        el.num.textContent = st.value;
        el.unit.textContent = st.unit ?? n.unit;
      }
      for (const [u, v] of EDGES) {
        const su = state.nodes[u]?.status || "idle", sv = state.nodes[v]?.status || "idle";
        const edge = edgeEls[`${u}>${v}`];
        const active = (su === "done" && sv === "active") || (su === "active" && sv === "active");
        /* a skipped stage is finished too: its outgoing edges must not stay idle */
        const finished = (x) => x === "done" || x === "skipped";
        const done = finished(su) && finished(sv);
        edge.baseLine.dataset.status = done ? "done" : active ? "active" : "idle";
        edge.activeLine.dataset.status = active ? "active" : "idle";
      }
      const llm = state.llmTokens || 0, whole = state.sourceTokens || 0;
      const pct = whole > 0 ? clamp(Math.max(llm > 0 ? 1.5 : 0, (100 * llm) / whole), 0, 100) : 0;
      llmBar.style.width = pct + "%";
      repoBar.style.width = whole > 0 ? "100%" : "0%";
      llmCount.textContent = `${short(llm)} tokens`;
      repoCount.textContent = whole > 0 ? `${short(whole)} tokens` : "–";
      if (whole > 0) {
        const saved = Math.max(0, 100 * (1 - llm / whole));
        const mult = llm > 0 ? Math.round(whole / llm) : null;
        ratioNote.textContent = llm > 0
          ? `${saved.toFixed(saved >= 99.9 ? 2 : 1)}% fewer tokens than sending the codebase to an LLM${mult && mult > 1 ? ` (${fmt(mult)}× smaller)` : ""}.`
          : `0 LLM tokens used — 100% deterministic analysis over ${short(whole)} source tokens.`;
      }
      renderInspector(selectedId || state.activeId || "clone");
    };

    const board = h("div", { class: "card pipeline-board" }, svg);
    return { board, bottom: h("div", { class: "grid2" }, inspectCard, efficiencyCard), update };
  };

  /* Which commit to analyse: a month on the timeline, or a commit, tag or branch typed in. Both stay on screen;
     choosing one clears the other, and choosing neither analyses the newest commit. */
  const LINK = /^(?:https:\/\/)?github\.com\/([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:\/(?:tree|commit|releases\/tag)\/([^\s?#]{1,200}?))?\/?(?:[?#]\S*)?$/;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const monthName = (ym) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}`;
  const versionPicker = (live) => {
    let pick = null, loadedFor = null, token = 0, data = null;   /* pick: {sha, label, date} chosen on the timeline */
    const status = h("p", { class: "small", "aria-live": "polite" });
    const clear = h("button", { type: "button", class: "btn ghost sm", hidden: true }, "Use the newest commit");
    const bars = h("div", { class: "tl-bars", role: "group", "aria-label": "Commits per month: pick one to analyse the repository as it was then" });
    const axis = h("div", { class: "tl-axis", "aria-hidden": "true" });
    const tlNote = h("p", { class: "small muted" }, live ? "Paste a link above to see its history." : "The timeline needs the local server.");
    const commit = h("input", { type: "text", spellcheck: "false", autocomplete: "off", placeholder: "e.g. 3f2c1ab, v8.5.0 or main", "aria-label": "Commit, tag or branch" });
    const describe = () => {
      const typed = commit.value.trim();
      clear.hidden = !pick && !typed;
      status.textContent = pick ? `Analyses ${pick.label}: the last commit of ${monthName(pick.date.slice(0, 7))} (${pick.date}).`
        : typed ? `Analyses ${typed} instead of the newest commit.`
        : `Analyses the newest commit${data?.branch ? ` on ${data.branch}` : ""}.`;
      for (const b of bars.children) b.setAttribute("aria-pressed", String(!!pick && b.dataset.sha === pick.sha));
    };
    const draw = () => {
      CG.replace(bars); CG.replace(axis);
      if (!data?.months.length) return;
      const top = Math.max(...data.months.map((m) => m.commits));
      const years = new Set(data.months.map((m) => m.month.slice(0, 4))).size, every = Math.max(1, Math.ceil(years / 10));
      data.months.forEach((m, i) => {
        const ai = m.ai ? ` · ${plural(m.ai, "AI-declared commit")} (${m.aiTools.join(", ")})` : "";
        bars.append(h("button", { type: "button", class: "tl-month" + (m.ai ? " ai" : ""), "data-sha": m.sha,
          title: `${monthName(m.month)} · ${plural(m.commits, "commit")}${ai}\nlast: ${m.sha.slice(0, 8)} ${m.subject}`,
          "aria-label": `${monthName(m.month)}, ${plural(m.commits, "commit")}${m.ai ? `, ${plural(m.ai, "AI-declared commit")}` : ""}`,
          onclick: () => {
            pick = pick?.sha === m.sha ? null : { sha: m.sha, label: m.sha.slice(0, 8), date: m.date };
            if (pick) commit.value = "";
            describe();
          } }, h("i", { style: `height:${Math.max(6, Math.round((100 * Math.sqrt(m.commits)) / Math.sqrt(top)))}%` })));
        if ((m.month.endsWith("-01") && Number(m.month.slice(0, 4)) % every === 0) || (i === 0 && !m.month.endsWith("-12"))) axis.append(h("span", { style: `left:${(100 * i) / data.months.length}%` }, m.month.slice(0, 4)));
      });
    };
    const load = async (url) => {
      const m = LINK.exec(url.trim());
      const key = m ? `${m[1]}/${m[2]}`.toLowerCase() : null;
      if (!live || key === loadedFor) return;
      loadedFor = key; data = null; pick = null; draw(); describe();
      if (!key) { tlNote.textContent = "Paste a link above to see its history."; return; }
      const mine = ++token;
      tlNote.textContent = `Reading the history of ${m[1]}/${m[2]}… (the first time takes a while for large repositories)`;
      try {
        const got = await CG.api(`/api/timeline?url=${encodeURIComponent(`https://github.com/${m[1]}/${m[2]}`)}`);
        if (mine !== token) return;
        data = got;
        const span = got.months.length ? `${monthName(got.months[0].month)} – ${monthName(got.months.at(-1).month)}` : "no commits";
        const ai = got.firstAi
          ? ` Purple dots mark months with commits that declare AI assistance (Co-authored-by trailer or AI agent account): ${plural(got.aiCommits, "commit")}, the first on ${got.firstAi.date} (${got.firstAi.tools.join(", ")}).`
          : " No commit declares AI assistance (no Co-authored-by trailer naming an AI tool, no AI agent account).";
        tlNote.textContent = `${plural(got.commits, "commit")} on ${got.branch || "the default branch"}, ${span}.${ai} Click a month to analyse its last commit; click again to undo.`;
        draw(); describe();
      } catch (e) { if (mine === token) { loadedFor = null; tlNote.textContent = e.message; } }
    };
    /* a pasted .../tree/<ref> or .../commit/<sha> link: keep the repository link, move the commit into the field */
    const takeLink = (urlInput) => {
      const m = LINK.exec(urlInput.value.trim());
      if (m?.[3]) {
        urlInput.value = `https://github.com/${m[1]}/${m[2]}`;
        commit.value = m[3]; pick = null; describe();
      }
    };
    commit.addEventListener("input", () => { if (commit.value.trim()) pick = null; describe(); });
    clear.addEventListener("click", () => { pick = null; commit.value = ""; describe(); });
    describe();
    const el = h("div", { class: "card stack version" },
      h("div", { class: "row between" }, h("div", {}, h("h2", {}, "Version"), status), clear),
      h("div", { class: "stack tight" }, h("h3", {}, "Pick a month"), h("div", { class: "tl" }, bars, axis), tlNote),
      h("label", { class: "field" }, "…or type a commit, tag or branch", commit));
    return { el, load, takeLink, ref: () => pick?.sha || commit.value.trim() || null };
  };

  const setup = () => {
    const index = CG.state.index, live = CG.state.live;
    const d = { ...(live?.defaults || index.defaults), ...store.get("options", {}) };
    const o = { ...d };
    const note = h("p", { class: "small muted" });
    const update = () => { note.textContent = costNote(index, o); };
    const toggle = (key, title, text) => {
      const input = h("input", { type: "checkbox", checked: o[key] });
      input.addEventListener("change", () => { o[key] = input.checked; update(); });
      return h("div", { class: "card stack" }, h("label", { class: "switch" }, input, title), h("p", { class: "small muted" }, text));
    };
    const number = (key, label, attrs = {}) => {
      const input = h("input", { type: "number", min: 0, value: o[key], ...attrs });
      input.addEventListener("change", () => { o[key] = Number(input.value); });
      return h("label", { class: "field" }, label, input);
    };
    const textField = (key, label, placeholder = "") => {
      const input = h("input", { type: "text", value: o[key] || "", placeholder });
      input.addEventListener("change", () => { o[key] = input.value.trim(); });
      return h("label", { class: "field" }, label, input);
    };
    const models = live?.embeddingModels?.length ? live.embeddingModels : Object.keys(index.prices.usdPerMillion).filter((m) => m.includes("embed"));
    const model = h("select", {}, models.map((m) => h("option", { value: m }, `${m}${index.prices.usdPerMillion[m] ? ` · $${index.prices.usdPerMillion[m].input}/M tokens` : ""}`)));
    model.value = o.embeddingModel;
    model.addEventListener("change", () => { o.embeddingModel = model.value; });
    const dims = h("select", {}, [128, 256, 512, 1024].map((v) => h("option", { value: v }, v + " dimensions")));
    dims.value = String(o.embeddingDim);
    dims.addEventListener("change", () => { o.embeddingDim = Number(dims.value); });
    const exclude = h("textarea", { rows: 3, placeholder: "one pattern per line, e.g.\n*/generated/*\napps/docs/*" }, (o.exclude || []).join("\n"));
    exclude.addEventListener("change", () => { o.exclude = exclude.value.split("\n").map((x) => x.trim()).filter(Boolean); });
    o.embedLanguages ||= [];
    const known = live?.languages || [];
    const languages = known.map((x) => x.id);
    const chips = h("div", { class: "row" }, known.map(({ id: lang, title }) => h("button", { type: "button", class: "chip", "aria-pressed": String(!o.embedLanguages.length || o.embedLanguages.includes(lang)), onclick: (e) => {
      const on = new Set(o.embedLanguages.length ? o.embedLanguages : languages);
      /* [] means "every language", so the last language cannot be switched off */
      if (on.has(lang) && on.size === 1) return;
      on.has(lang) ? on.delete(lang) : on.add(lang);
      o.embedLanguages = on.size === languages.length ? [] : [...on];
      e.currentTarget.setAttribute("aria-pressed", String(on.has(lang)));
    } }, title)));
    const flag = (key, text) => { const input = h("input", { type: "checkbox", checked: o[key] }); input.addEventListener("change", () => { o[key] = input.checked; }); return h("label", { class: "switch small" }, input, text); };
    const url = h("input", { class: "url", type: "url", required: true, placeholder: "https://github.com/owner/repository", "aria-label": "GitHub repository link", value: store.get("url", "") });
    const error = h("p", { class: "note-line", role: "alert", hidden: true });
    const submit = h("button", { class: "btn", type: "submit", disabled: !live }, "Analyse repository");
    const version = versionPicker(live);
    let typing = 0;
    const onLink = () => { version.takeLink(url); clearTimeout(typing); typing = setTimeout(() => version.load(url.value), 600); };
    url.addEventListener("input", onLink);
    url.addEventListener("change", onLink);
    const form = h("form", { class: "view", onsubmit: async (e) => {
      e.preventDefault();
      error.hidden = true; submit.disabled = true;
      store.set("url", url.value);
      store.set("options", Object.fromEntries(Object.entries(o).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify((live.defaults || {})[k]))));
      try { const job = await CG.api("/api/runs", { url: url.value, ref: version.ref(), options: o }); location.hash = "#/new/" + job.id; }
      catch (err) { error.textContent = err.message; error.hidden = false; submit.disabled = false; }
    } },
      h("div", {}, h("h1", {}, "Analyse a repository"), h("p", { class: "muted" }, "Paste a GitHub link. Cloned locally, parsed deterministically into DuckDB, and scored without executing repo code.")),
      live ? null : h("div", { class: "card stack" }, h("b", {}, "This published page is a snapshot and cannot run analyses."), h("p", { class: "muted" }, "Start the local server in the project folder, then open the address it prints:"), h("div", { class: "code" }, h("pre", {}, h("div", { class: "ln" }, h("i", {}, "1"), h("span", {}, COMMAND))))),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, h("div", { class: "grow" }, url), submit), error,
      version.el,
      live?.running ? h("a", { class: "chip blue", href: "#/new/" + live.running.id }, "A run is in progress: watch it →") : null,
      h("div", { class: "grid2" },
        toggle("meaning", "Embeddings", "Computes semantic vectors for look-alikes, topics, misplaced files, method outliers, commit topics, and doc gaps (cached locally)."),
        toggle("ai", "AI explanations", `Lets ${live?.llm || index.llm} describe modules, review top findings, and judge architectural evolution. Scores never come from AI.`)),
      note,
      h("div", { class: "card stack" }, h("h2", {}, "Which files get embedded"),
        languages.length ? h("div", { class: "stack" }, h("h3", {}, "File types"), chips) : null,
        h("div", { class: "grid3" }, number("minLoc", "Skip files shorter than (lines)"), number("maxEmbeddedFiles", "Embed at most (files)"), h("label", { class: "field" }, "Embedding model", model), h("label", { class: "field" }, "Vector size", dims)),
        h("div", { class: "row", style: "gap:20px" }, flag("embedDocs", "Include Markdown docs"), flag("embedBoilerplate", "Include barrel and constant files")),
        h("label", { class: "field" }, "Exclude paths (globs, one per line)", exclude)),
      h("details", { class: "card" }, h("summary", {}, h("b", {}, "History, baseline diff & limits")), h("div", { class: "grid3", style: "margin-top:12px" },
        number("maxCommits", "Commits to read", { min: 20 }), number("cloneDepth", "Clone depth", { min: 2 }),
        textField("baselineDate", "Snapshot diff baseline date", "2025-02-28 (blank to skip)"),
        number("cognitiveLimit", "Complexity limit per method"), number("longFile", "Long file threshold (lines)"),
        number("longMethod", "Long method threshold (lines)"), number("blastShare", "Wide blast radius from (% of files)"),
        number("hotChurn", "High-churn threshold (commits)"), number("aiFindings", "Top findings reviewed by AI")),
        h("button", { type: "button", class: "btn ghost sm", style: "margin-top:12px", onclick: () => { store.set("options", {}); CG.render(); } }, "Back to defaults")),
      h("p", { class: "small muted" }, "Source excerpts are sent to the API configured in .env only when embeddings or AI are enabled. Prices: ", h("a", { href: index.prices.source, target: "_blank", rel: "noopener" }, "list prices"), ` (${index.prices.date}).`));
    update();
    version.takeLink(url);
    if (url.value) version.load(url.value);
    return form;
  };

  /* Live run view: polls /api/runs/<id> and drives the animated flowchart in real time. */
  /* Counts for the live run view. An older server sends no `job.metrics`: then they come from the finished report
     (metricsFromRepo) or from the numbers in the stage details (metricsFromStages). Counts already streamed win. */
  const firstNum = (text) => { const match = String(text || "").match(/([\d,]+)/); return match ? Number(match[1].replace(/,/g, "")) : undefined; };
  const metricsFromRepo = (m, loaded) => {
    const rm = loaded.meta || {};
    m.trackedFiles ??= rm.trackedFiles ?? rm.files;
    m.sourceFiles ??= rm.files;
    m.loc ??= rm.loc;
    m.vectors ??= (rm.embedded || 0) + (rm.embeddedMethods || 0) + (rm.docSections || 0);
    m.imports ??= rm.imports;
    m.commits ??= rm.commits;
    m.criteriaMeasured ??= CG.criteria(loaded).filter((c) => c.score !== null).length;
    m.findings ??= CG.findings(loaded).top.length;
    m.sourceTokens ??= rm.sourceTokens || Math.round((rm.loc || 0) * 14);
  };
  const metricsFromStages = (m, done) => {
    m.sourceFiles ??= firstNum(done.scan?.detail);
    m.imports ??= firstNum(done.graph?.detail);
    m.commits ??= firstNum(done.history?.detail);
    m.vectors ??= firstNum(done.meaning?.detail);
    m.findings ??= firstNum(done.score?.detail);
  };
  /* The number each pipeline node shows: a count once it is known, else what the stage says. */
  const stageValues = (m, done, llmTok) => ({
    clone: m.trackedFiles !== undefined ? short(m.trackedFiles) : done.clone ? "ready" : "…",
    scan: m.sourceFiles !== undefined ? short(m.sourceFiles) : "–",
    parse: m.loc !== undefined ? short(m.loc) : "–",
    meaning: m.vectors !== undefined ? short(m.vectors) : (done.meaning && done.meaning.detail === "skipped" ? "off" : "–"),
    graph: m.imports !== undefined ? short(m.imports) : "–",
    history: m.commits !== undefined ? short(m.commits) : "–",
    score: m.criteriaMeasured !== undefined ? short(m.criteriaMeasured) : "–",
    ai: llmTok ? short(llmTok) : (done.ai ? "0" : "–"),
    save: m.findings !== undefined ? short(m.findings) : "–",
  });
  /* Status and progress of every node, the active one, and the summed progress for the bar. */
  const stageNodes = (job, values) => {
    const nodes = {};
    /* "safety" (safe-move checks) runs after "graph" has finished: show it under Dependencies */
    const stageNode = { safety: "graph" }[job.stage] || job.stage;
    const activeId = job.state === "running" && BY_ID[stageNode] ? stageNode : "clone";
    let doneWeight = 0;
    for (const n of NODES) {
      const isDone = Boolean(job.done[n.id]) || job.state === "done";
      const skipped = isDone && String(job.done[n.id]?.detail || "").startsWith("skipped");
      const isActive = !isDone && job.state === "running" && stageNode === n.id;
      const prog = isDone ? 1 : isActive ? Math.max(0.15, job.fraction || 0.2) : 0;
      doneWeight += prog;
      nodes[n.id] = { status: skipped ? "skipped" : isDone ? "done" : isActive ? "active" : "idle", progress: prog, value: values[n.id], detail: job.done[n.id]?.detail || (isActive ? job.detail : ""), at: job.done[n.id]?.at };
    }
    return { nodes, activeId, doneWeight };
  };
  const runTitle = (job, activeId) => {
    if (job.state === "running") return `${BY_ID[activeId]?.label || "Working"}…`;
    if (job.state === "done") return `${job.slug || "Repository"} is ready`;
    return job.state === "cancelled" ? "Cancelled" : "The run failed";
  };

  const liveProgress = (id) => {
    const bar = h("i", { style: "width:0%" }), title = h("h1", {}, "Starting analysis…");
    const detail = h("p", { class: "small muted" }), spent = h("span", { class: "chip ai" }, "AI cost $0"), clock = h("span", { class: "chip" }, "0 s");
    const actions = h("div", { class: "row" });
    const cancel = h("button", { class: "btn ghost sm", onclick: () => CG.api(`/api/runs/${encodeURIComponent(id)}/cancel`, {}).catch(() => {}) }, "Cancel");
    actions.append(cancel);
    const canvas = buildPipelineCanvas();
    const root = h("div", { class: "view" },
      h("div", { class: "card stack", style: "gap:12px" },
        h("div", { class: "row between" }, h("div", {}, title, detail), h("div", { class: "row" }, clock, spent, actions)),
        h("div", { class: "bigbar" }, bar)),
      canvas.board, canvas.bottom);
    let timer = null, alive = true;
    const poll = async () => {
      let job;
      try { job = await CG.api(`/api/runs/${encodeURIComponent(id)}`); }
      catch (e) { if (!alive) return; title.textContent = "This run is not available"; detail.textContent = e.message; CG.replace(actions, h("a", { class: "btn sm", href: "#/new" }, "Start a new one")); return; }
      if (!alive) return;
      const m = { ...(job.metrics || {}) };
      if (job.state === "done" && job.slug) {
        delete CG.state.repos[job.slug]; delete CG.state.detail[job.slug]; delete CG.state.code[job.slug];
        try {
          const loaded = await CG.loadRepo(job.slug);
          if (!alive) return;
          metricsFromRepo(m, loaded);
        } catch { /* keep streamed metrics */ }
      } else metricsFromStages(m, job.done);
      const llmTok = m.llmTokens ?? sum((job.usage?.rows || []).filter((r) => !r.model.includes("embed")).map((r) => r.input + r.reused + r.output + r.reusedOutput));
      const { nodes, activeId, doneWeight } = stageNodes(job, stageValues(m, job.done, llmTok));
      const share = job.state === "done" ? 100 : Math.round((100 * doneWeight) / NODES.length);
      bar.style.width = share + "%";
      title.textContent = runTitle(job, activeId);
      detail.textContent = job.state === "failed" ? job.error : `${job.url}${job.ref ? ` @ ${job.ref}` : ""}${job.detail && job.state === "running" ? " · " + job.detail : ""}`;
      clock.textContent = job.elapsed + " s";
      if (job.usage) spent.textContent = `AI cost ${money(job.usage.usd)}${job.usage.fullUsd > job.usage.usd * 1.01 ? ` (${money(job.usage.fullUsd)} uncached)` : ""}`;
      canvas.update({ nodes, activeId: job.state === "done" ? "save" : activeId, llmTokens: llmTok, sourceTokens: m.sourceTokens || 0 });
      if (job.state === "running") { timer = setTimeout(poll, 450); return; }
      if (job.state === "done") {
        try { CG.state.index = await CG.json("data/index.json"); } catch (e) { console.error(e); }
        if (!alive) return;
        CG.header();
        CG.replace(actions,
          h("a", { class: "btn ghost sm", href: `#/${job.slug}/map` }, "Open the map"),
          h("a", { class: "btn sm", href: `#/${job.slug}/overview` }, "Open report →"));
      } else CG.replace(actions, h("a", { class: "btn sm", href: "#/new" }, "Back"));
    };
    root.onMount = () => { poll(); root.onUnmount = () => { alive = false; clearTimeout(timer); }; };
    return root;
  };

  /* Recorded pipeline replay for any already-analysed repository (#/<slug>/pipeline). */
  CG.views.pipeline = () => {
    const repo = CG.state.repo, m = repo.meta;
    const critMeasured = CG.criteria(repo).filter((c) => c.score !== null).length;
    const vectors = (m.embedded || 0) + (m.embeddedMethods || 0) + (m.docSections || 0);
    const llmTok = m.llmTokens ?? sum((m.usage?.rows || []).filter((r) => !r.model.includes("embed")).map((r) => r.input + r.reused + r.output + r.reusedOutput));
    const sourceTok = m.sourceTokens || Math.round((m.loc || 0) * 14);
    const topCount = CG.findings(repo).top.length;
    const finals = {
      clone: { raw: m.trackedFiles || m.files, detail: `Commit ${m.sha.slice(0, 8)} (${m.commitDate})` },
      scan: { raw: m.files, detail: `${fmt(m.files)} source files, ${fmt(m.tests)} tests, ${fmt(m.docs)} docs` },
      parse: { raw: m.loc, detail: `${fmt(m.loc)} LOC, ${fmt(m.methods)} methods` },
      meaning: { raw: vectors, skipped: vectors === 0, detail: vectors ? `${fmt(m.embedded)} files, ${fmt(m.embeddedMethods)} methods, ${fmt(m.docSections)} doc sections` : "Embeddings skipped" },
      graph: { raw: m.imports, detail: `${fmt(m.imports)} imports across ${fmt(m.modules)} modules · ${fmt(m.rulesChecked ?? repo.criteria.intended?.stats?.rules?.length ?? 0)} rules checked` },
      history: { raw: m.commits, detail: `${fmt(m.commits)} commits (${repo.window.span})${repo.evolution ? ` · diff: ${repo.evolution.classification}` : ""}` },
      score: { raw: critMeasured, detail: `${critMeasured} criteria scored · overall ${m.score ?? "–"}/100 · DuckDB saved` },
      ai: { raw: llmTok, skipped: !m.ai, detail: m.ai ? `${m.llm} · ${fmt(llmTok)} tokens · ${money(m.usage?.fullUsd)}` : "AI wording disabled ($0)" },
      save: { raw: topCount, detail: `${topCount} top actions (${repo.findings.length} total) · hash ${m.hash}` },
    };
    const bar = h("i", { style: "width:0%" });
    const title = h("h1", {}, `${m.name} is ready`);
    const canvas = buildPipelineCanvas();
    const replayBtn = h("button", { class: "btn ghost sm" }, "Replay");
    const root = h("div", { class: "view" },
      h("div", { class: "card stack", style: "gap:12px" },
        h("div", { class: "row between" },
          h("div", {}, title, h("p", { class: "small muted" }, `Recorded run ${m.hash} · ${m.seconds} s · ${money(m.usage?.fullUsd)} full API cost`)),
          h("div", { class: "row" }, h("span", { class: "chip" }, "replays recorded run"), replayBtn,
            h("a", { class: "btn ghost sm", href: CG.href("map") }, "Open the map"),
            h("a", { class: "btn sm", href: CG.href("overview") }, "Overview →"))),
        h("div", { class: "bigbar" }, bar)),
      canvas.board, canvas.bottom);

    /* Waves match the branching DAG so parallel tracks animate simultaneously. */
    const WAVES = [["clone"], ["scan"], ["parse"], ["meaning", "graph", "history"], ["score"], ["ai"], ["save"]];
    let frame = 0;
    const play = () => {
      cancelAnimationFrame(frame);
      const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      const start = performance.now(), duration = still ? 1 : 2600;
      const step = (now) => {
        const t = still ? 1 : Math.min(1, (now - start) / duration);
        const wavePos = t * WAVES.length;
        const nodes = {};
        let activeId = "save";
        WAVES.forEach((ids, w) => {
          const p = clamp(wavePos - w, 0, 1);
          for (const id of ids) {
            const f = finals[id];
            const status = p >= 1 ? (f.skipped ? "skipped" : "done") : p > 0 ? "active" : "idle";
            if (status === "active") activeId = id;
            const shown = f.skipped ? "off" : p === 0 ? "–" : short(Math.round(f.raw * p));
            nodes[id] = { status, progress: f.skipped && p >= 1 ? 1 : p, value: shown, detail: p > 0 ? f.detail : "" };
          }
        });
        bar.style.width = Math.round(t * 100) + "%";
        canvas.update({ nodes, activeId, llmTokens: Math.round(llmTok * clamp((t - 0.7) / 0.3, 0, 1)), sourceTokens: t > 0.15 ? sourceTok : 0 });
        if (t < 1) frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    };
    replayBtn.addEventListener("click", play);
    root.onMount = () => { play(); root.onUnmount = () => cancelAnimationFrame(frame); };
    return root;
  };

  CG.views.new = (id) => (id && CG.state.live ? liveProgress(id) : setup());
})();
