/* Start an analysis: paste a link, choose what runs, watch it happen. */
(() => {
  const COMMAND = ".venv/bin/python -m studio.server";

  const costNote = (index, o) => {
    const runs = index.repos.filter((r) => r.usage?.fullUsd && r.files);
    if (!o.ai && !o.meaning) return "No API calls: this run is free.";
    if (!runs.length) return "Cost appears live during the run.";
    const per = (pick) => sum(runs.map((r) => sum(r.usage.rows.filter(pick).map((x) => x.fullUsd || 0)))) / sum(runs.map((r) => r.files));
    const meaning = o.meaning ? per((x) => x.model.includes("embed")) * 1000 : 0;
    const written = runs.map((r) => sum(r.usage.rows.filter((x) => !x.model.includes("embed")).map((x) => x.fullUsd || 0))).filter(Boolean);
    const parts = [o.meaning ? `about ${money(meaning)} per 1,000 files to compare meaning` : null,
      o.ai ? (written.length ? `about ${money(sum(written) / written.length)} for AI explanations` : "a few cents at most for AI explanations (shown live during the run)") : null];
    return `Expected cost: ${parts.filter(Boolean).join(", plus ")}. Based on list prices and earlier runs here.`;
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
    const models = live?.embeddingModels?.length ? live.embeddingModels : Object.keys(index.prices.usdPerMillion).filter((m) => m.includes("embed"));
    const model = h("select", {}, models.map((m) => h("option", { value: m }, `${m}${index.prices.usdPerMillion[m] ? ` · $${index.prices.usdPerMillion[m].input}/M tokens` : ""}`)));
    model.value = o.embeddingModel;
    model.addEventListener("change", () => { o.embeddingModel = model.value; });
    const dims = h("select", {}, [128, 256, 512, 1024].map((v) => h("option", { value: v }, v + " dimensions")));
    dims.value = String(o.embeddingDim);
    dims.addEventListener("change", () => { o.embeddingDim = Number(dims.value); });
    const exclude = h("textarea", { rows: 3, placeholder: "one pattern per line, e.g.\n*/generated/*\napps/docs/*" }, (o.exclude || []).join("\n"));
    exclude.addEventListener("change", () => { o.exclude = exclude.value.split("\n").map((x) => x.trim()).filter(Boolean); });
    const known = live?.languages || [];
    const languages = known.map((x) => x.id);
    const chips = h("div", { class: "row" }, known.map(({ id: lang, title }) => h("button", { type: "button", class: "chip", "aria-pressed": String(!o.embedLanguages.length || o.embedLanguages.includes(lang)), onclick: (e) => {
      const on = new Set(o.embedLanguages.length ? o.embedLanguages : languages);
      on.has(lang) ? on.delete(lang) : on.add(lang);
      o.embedLanguages = on.size === languages.length ? [] : [...on];
      e.currentTarget.setAttribute("aria-pressed", String(on.has(lang)));
    } }, title)));
    const flag = (key, text) => { const input = h("input", { type: "checkbox", checked: o[key] }); input.addEventListener("change", () => { o[key] = input.checked; }); return h("label", { class: "switch small" }, input, text); };
    const url = h("input", { class: "url", type: "url", required: true, placeholder: "https://github.com/owner/repository", "aria-label": "GitHub repository link", value: store.get("url", "") });
    const error = h("p", { class: "note-line", role: "alert", hidden: true });
    const submit = h("button", { class: "btn", type: "submit", disabled: !live }, "Analyse repository");
    const form = h("form", { class: "view", onsubmit: async (e) => {
      e.preventDefault();
      error.hidden = true; submit.disabled = true;
      store.set("url", url.value);
      store.set("options", Object.fromEntries(Object.entries(o).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify((live.defaults || {})[k]))));
      try { const job = await CG.api("/api/runs", { url: url.value, options: o }); location.hash = "#/new/" + job.id; }
      catch (err) { error.textContent = err.message; error.hidden = false; submit.disabled = false; }
    } },
      h("div", {}, h("h1", {}, "Analyse a repository"), h("p", { class: "muted" }, "Paste a GitHub link. It is cloned to this computer, read, and scored. The code is never run.")),
      live ? null : h("div", { class: "card stack" }, h("b", {}, "This published page is a snapshot and cannot run analyses."), h("p", { class: "muted" }, "Start the local server in the project folder, then open the address it prints:"), h("div", { class: "code" }, h("pre", {}, h("div", { class: "ln" }, h("i", {}, "1"), h("span", {}, COMMAND))))),
      h("div", { class: "row", style: "flex-wrap:nowrap" }, h("div", { class: "grow" }, url), submit), error,
      live?.running ? h("a", { class: "chip blue", href: "#/new/" + live.running.id }, "A run is in progress: watch it →") : null,
      h("div", { class: "grid2" },
        toggle("meaning", "Compare meaning (embeddings)", "Needed to find look-alike files, topics, code in the wrong place and missing docs, and to search in your own words. Cheap, and unchanged files are never paid twice."),
        toggle("ai", "AI explanations", `${live?.llm || index.llm} describes the modules, drafts missing comments and gives a second opinion on the top actions. Scores and rankings never come from AI.`)),
      note,
      h("details", { class: "card" }, h("summary", {}, h("b", {}, "Choose which files are read"), h("span", { class: "muted small" }, " · optional, the defaults suit most repositories")), h("div", { class: "stack", style: "margin-top:12px" },
        known.length ? h("div", { class: "stack" }, h("h3", {}, "File types whose meaning is compared"), chips) : null,
        h("div", { class: "grid3" }, number("minLoc", "Skip files shorter than (lines)"), number("maxEmbeddedFiles", "Read at most (files)"), h("label", { class: "field" }, "Embedding model", model), h("label", { class: "field" }, "Vector size", dims)),
        h("div", { class: "row", style: "gap:20px" }, flag("embedDocs", "Include Markdown docs"), flag("embedBoilerplate", "Include barrel and constant files")),
        h("label", { class: "field" }, "Leave these paths out of the whole analysis", exclude))),
      h("details", { class: "card" }, h("summary", {}, h("b", {}, "Change the limits"), h("span", { class: "muted small" }, " · when is a file too long, a method too hard")), h("div", { class: "grid3", style: "margin-top:12px" },
        number("maxCommits", "Commits to read", { min: 20 }), number("cloneDepth", "Clone depth", { min: 2 }), number("cognitiveLimit", "Complexity limit per method"), number("longFile", "A file is long above (lines)"),
        number("longMethod", "A method is long above (lines)"), number("blastShare", "Wide ripple effect from (% of files)"), number("hotChurn", "Changed often from (commits)"), number("aiFindings", "Actions reviewed by AI")),
        h("button", { type: "button", class: "btn ghost sm", style: "margin-top:12px", onclick: () => { store.set("options", {}); CG.render(); } }, "Back to defaults")),
      h("p", { class: "small muted" }, "Source excerpts are sent to the API configured in .env when embeddings or AI are on. Prices: ", h("a", { href: index.prices.source, target: "_blank", rel: "noopener" }, "list prices"), ` of ${index.prices.date}; your provider may bill differently.`));
    update();
    return form;
  };

  const progress = (id) => {
    const stages = CG.state.live?.stages || CG.state.index.stages;
    const bar = h("i", { style: "width:0%" }), percent = h("b", { class: "num", style: "font-size:40px;letter-spacing:-.03em" }, "0%"), title = h("h1", {}, "Starting…");
    const detail = h("p", { class: "muted" }), spent = h("span", { class: "chip ai" }, "AI cost $0"), clock = h("span", { class: "chip" }, "0 s");
    const rows = stages.map(([key, name]) => {
      const mark = h("span", { class: "mark" }, "•"), text = h("span", { class: "small muted ellipsis detail" }), time = h("span", { class: "small muted num" });
      return { key, name, mark, text, time, el: h("div", { class: "stage" }, mark, h("b", {}, name), text, time) };
    });
    const end = h("div", { class: "row" });
    const cancel = h("button", { class: "btn ghost", onclick: () => CG.api(`/api/runs/${id}/cancel`, {}).catch(() => {}) }, "Cancel");
    end.append(cancel);
    const root = h("div", { class: "view" }, h("div", { class: "card stack" }, h("div", { class: "row between" }, h("div", {}, title, detail), percent), h("div", { class: "bigbar" }, bar), h("div", { class: "row" }, clock, spent)),
      h("div", { class: "card" }, rows.map((r) => r.el)), end);
    let timer = null, alive = true;
    const poll = async () => {
      let job;
      try { job = await CG.api(`/api/runs/${id}`); }
      catch (e) { title.textContent = "This run is not available"; detail.textContent = e.message; end.replaceChildren(h("a", { class: "btn", href: "#/new" }, "Start a new one")); return; }
      if (!alive) return;
      const at = rows.findIndex((r) => r.key === job.stage);
      let total = 0;
      rows.forEach((r, k) => {
        const done = job.done[r.key] || (job.state === "done");
        const on = !done && k === at && job.state === "running";
        r.el.className = "stage" + (done ? " done" : on ? " on" : "");
        r.mark.textContent = done ? "✓" : on ? "" : "•";
        r.text.textContent = job.done[r.key]?.detail || (on ? job.detail : "");
        r.time.textContent = job.done[r.key] ? job.done[r.key].at + " s" : "";
        total += done ? 1 : on ? job.fraction : 0;
      });
      const share = job.state === "done" ? 100 : Math.round((100 * total) / rows.length);
      bar.style.width = share + "%"; percent.textContent = share + "%";
      title.textContent = job.state === "running" ? `${rows[at]?.name || "Working"}…` : job.state === "done" ? "Done" : job.state === "cancelled" ? "Cancelled" : "The run failed";
      detail.textContent = job.state === "failed" ? job.error : `${job.url} ${job.state === "running" ? "· " + job.detail : ""}`;
      clock.textContent = job.elapsed + " s";
      if (job.usage) spent.textContent = `AI cost ${money(job.usage.usd)}${job.usage.fullUsd > job.usage.usd * 1.01 ? ` (${money(job.usage.fullUsd)} without cache)` : ""}`;
      if (job.state === "running") { timer = setTimeout(poll, 600); return; }
      if (job.state === "done") {
        CG.state.index = await CG.json("data/index.json");
        delete CG.state.repos[job.slug]; delete CG.state.detail[job.slug];
        const row = CG.state.index.repos.find((r) => r.slug === job.slug);
        CG.header();
        end.replaceChildren(CG.ring(row.score, 96, 9), h("div", { class: "stack" }, h("h2", {}, `${row.name} scores ${row.score}`), h("a", { class: "btn", href: `#/${job.slug}/overview` }, "Open the report →")));
      } else end.replaceChildren(h("a", { class: "btn", href: "#/new" }, "Back"));
    };
    root.onMount = () => { poll(); root.onUnmount = () => { alive = false; clearTimeout(timer); }; };
    return root;
  };

  CG.views.new = (id) => (id && CG.state.live ? progress(id) : setup());
})();
