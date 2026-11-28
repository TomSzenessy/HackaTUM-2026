/* Reading code inside the page: excerpts, whole files with shaded lines, and two files side by side. */
(() => {
  /* A short excerpt. `marks` are [from, to, label] line ranges to shade. */
  CG.code = (snippet, opts = {}) => {
    const marks = snippet.marks || [];
    const first = marks.length ? Math.min(...marks.map((m) => m[0])) : snippet.from;
    const last = marks.length ? Math.max(...marks.map((m) => m[1])) : first;
    const known = CG.state.repo.byPath.has(snippet.file);
    return h("div", { class: "code" },
      h("header", {}, h("span", { class: "ellipsis" }, h("b", {}, base(snippet.file)), ` · line ${first}`),
        h("a", { href: CG.codeHref(snippet.file, first, last) }, known ? "Read the whole file →" : "Open →")),
      h("pre", { style: opts.height ? `max-height:${opts.height}px` : null }, snippet.lines.map((line, k) => {
        const no = snippet.from + k, mark = marks.find((m) => no >= m[0] && no <= m[1]);
        return [mark && mark[2] && no === mark[0] ? h("div", { class: "note" }, mark[2]) : null, h("div", { class: "ln" + (mark ? " mark" : "") }, h("i", {}, no), h("span", {}, line || " "))];
      })), snippet.more ? h("footer", {}, `${fmt(snippet.more)} more lines in the whole file`) : null);
  };

  const lineLabels = { import: "Import", use: "Uses an imported name", declared: "Declaration", same: "Identical passage",
    alike: "Same structure", focus: "Selected lines", problem: "Finding evidence" };
  const lineColor = (kind) => kind === "focus" ? "var(--accent-soft)" : kind === "problem" ? "var(--watch-soft)" : `var(--k-${kind})`;

  /* All ranges covering a line stay visible, even where their labels overlap. */
  CG.viewer = (path, text, ranges = [], opts = {}) => {
    const lines = text.split("\n");
    if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
    const kinds = [], notes = new Map();
    for (const r of ranges) {
      for (let n = r.from; n <= Math.min(r.to, lines.length); n++) (kinds[n] ??= new Set()).add(r.kind);
      const held = notes.get(r.from) || [];
      if (r.label && r.from <= lines.length && !held.some((x) => x.label === r.label)) notes.set(r.from, [...held, r]);
    }
    const rows = [];
    const pre = h("pre", { style: `max-height:${opts.height || "70vh"}`, tabindex: 0, "aria-label": `Source of ${path}` }, lines.map((line, k) => {
      const no = k + 1;
      const marks = [...(kinds[no] || [])];
      const bands = marks.map((kind, i) => `${lineColor(kind)} ${100 * i / marks.length}% ${100 * (i + 1) / marks.length}%`);
      const label = marks.map((kind) => lineLabels[kind]).join(", ");
      const row = h("div", { class: ["ln", ...marks.map((kind) => "k-" + kind)].join(" "),
        style: marks.length > 1 ? `background:linear-gradient(to bottom,${bands.join(",")})` : null },
      h("i", { "aria-label": label ? `Line ${no}, ${label}` : null, title: label || null }, no), h("span", {}, line || " "));
      rows[no] = row;
      return [(notes.get(no) || []).map((r) => h("div", { class: "note k-" + r.kind }, r.label)), row];
    }));
    const github = CG.github(path);
    const el = h("div", { class: "code full" },
      h("header", {}, h("span", { class: "ellipsis" }, h("b", {}, base(path)), ` · ${fmt(lines.length)} lines`), github ? h("a", { href: github, target: "_blank", rel: "noopener" }, "GitHub ↗") : null), pre);
    const show = (from, to = from, smooth = true) => {
      const first = rows[clamp(from, 1, lines.length)];
      if (!first) return;
      pre.scrollTo({ top: Math.max(0, first.offsetTop - pre.offsetTop - 56), behavior: smooth ? "smooth" : "auto" });
      pre.querySelectorAll(".flash").forEach((x) => x.classList.remove("flash"));
      requestAnimationFrame(() => { for (let n = from; n <= Math.min(to, from + 400, lines.length); n++) rows[n].classList.add("flash"); });
    };
    return { el, show };
  };
  CG.noSource = (path) => {
    const github = CG.github(path);
    return h("div", { class: "card stack" }, h("p", {}, `This copy of the report does not hold the text of ${base(path)}. Start the local server to read every file here.`), github ? h("a", { class: "btn sm", href: github, target: "_blank", rel: "noopener" }, "Read it on GitHub ↗") : null);
  };

  /* Every place of a file that an action talks about. */
  const spotsOf = (path) => {
    const spots = [];
    for (const f of CG.findings(CG.state.repo).all) {
      for (const mark of f.sourceMarks || []) if (mark.file === path) spots.push({ ...mark, finding: f });
      for (const block of f.code) {
        if (block.file !== path) continue;
        const marks = block.marks.length || f.sourceMarks || !block.lines.length
          ? block.marks : [[block.from, block.from + block.lines.length - 1, f.crit.title]];
        for (const [from, to, label] of marks) spots.push({ from, to, label: label || f.crit.title, finding: f });
      }
    }
    /* two actions about the same lines are one place */
    return spots.sort((a, b) => a.from - b.from).filter((x, k, all) => !all.slice(0, k).some((y) => y.from === x.from && y.to === x.to && y.label === x.label));
  };

  /* Address of one symbol in a file: `code/<path>:@<name>`; back and direct links land on it (#37). */
  CG.symbolHref = (path, name) => CG.href("code", `${path}:@${name}`);

  /* repo › module › file › symbol: where this code sits, each step a link back up (#37) */
  const breadcrumb = (repo, path, i, symbol) => {
    const steps = [h("a", { href: CG.href("overview") }, repo.meta.name || repo.meta.slug)];
    if (i !== undefined) {
      const module = repo.modules[repo.files.mod[i]];
      steps.push(h("a", { href: CG.href("files", "module:" + module.id) }, CG.moduleName(i)));
      steps.push(symbol ? h("a", { href: CG.href("code", path) }, base(path)) : h("span", { "aria-current": "page" }, base(path)));
    } else steps.push(h("a", { href: CG.href("files") }, "All files"), h("span", { "aria-current": symbol ? null : "page" }, base(path)));
    if (symbol) steps.push(h("span", { "aria-current": "page" }, symbol));
    const items = steps.flatMap((step, k) => (k ? [h("span", { class: "sep", "aria-hidden": "true" }, "›"), step] : [step]));
    return h("nav", { class: "crumbs small", "aria-label": "Breadcrumb" }, items,
      i !== undefined ? h("a", { class: "crumbs-about", href: CG.fileHref(i) }, `About ${base(path)} →`) : null);
  };

  CG.views.code = async (arg) => {
    const repo = CG.state.repo;
    const m = /^(.*?)(?::@(.+?))?(?::L(\d+)-(\d+))?$/.exec(arg || "");
    const path = m[1], i = repo.byPath.get(path);
    const [text, detail] = await Promise.all([CG.fileText(path), CG.loadDetail(repo.meta.slug)]);
    const symbols = i === undefined ? [] : detail.symbols[i] || [];
    const symbol = m[2] ? symbols.find(([name]) => name === m[2]) : null;
    /* a symbol spans its own lines; an unknown one falls back to the whole file with a notice */
    const from = symbol ? symbol[1] : m[3] ? Number(m[3]) : null;
    const to = symbol ? symbol[4] ?? symbol[1] + Math.max(1, symbol[2]) - 1 : m[4] ? Number(m[4]) : null;  // older reports have no end line
    const back = breadcrumb(repo, path, i, symbol ? symbol[0] : null);
    if (text === null) return h("div", { class: "view" }, back, CG.noSource(path));
    const spots = spotsOf(path);
    const ranges = [...(from ? [{ from, to, kind: "focus" }] : []), ...spots.map((x) => ({ from: x.from, to: x.to, kind: "problem", label: x.label }))];
    const viewer = CG.viewer(path, text, ranges, { height: "calc(100vh - 210px)" });
    const missing = m[2] && !symbol ? h("p", { class: "note-line", role: "status" }, `${m[2]} is not in this version of ${base(path)}; showing the whole file.`) : null;
    const jump = (line, end, title, sub) => h("button", { class: "item jump", onclick: () => viewer.show(line, end) }, h("span", { class: "stack tight" }, h("span", { class: "strong" }, title), h("span", { class: "small muted" }, sub)));
    const rail = h("div", { class: "stack" },
      spots.length ? h("div", { class: "card stack" }, h("h2", {}, plural(spots.length, "marked place")),
        h("div", { class: "list rail" }, spots.map((x) => h("div", { class: "spot" }, jump(x.from, x.to, x.label, `line ${x.from}${x.to > x.from ? "–" + x.to : ""}`), h("a", { class: "small", href: CG.href("fix", x.finding.id) }, x.finding.title + " →"))))) : null,
      symbols.length ? h("div", { class: "card stack" }, h("h2", {}, "Jump to"), h("div", { class: "list rail" }, symbols.map(([name, line, , cog]) =>
        /* a link, not a button: it gets its own address, so back and shared links return to this symbol */
        h("a", { class: "item jump", href: CG.symbolHref(path, name), "aria-current": name === symbol?.[0] ? "true" : null },
          h("span", { class: "stack tight" }, h("span", { class: "strong" }, name), h("span", { class: "small muted" }, cog === null ? `type · line ${line}` : `line ${line} · difficulty ${cog}`)))))) : null);
    const root = h("div", { class: "view" }, back, h("h1", { class: "path" }, symbol ? `${path} · ${symbol[0]}` : path), missing, h("div", { class: "codepage" }, viewer.el, rail));
    root.onMount = () => { const target = from || spots[0]?.from; if (target) viewer.show(target, to || target, false); };
    return root;
  };

  /* ---------- two whole files side by side, shaded where they connect or repeat each other ---------- */
  CG.comparison = async (a, b) => {
    const repo = CG.state.repo, f = repo.files;
    const data = await CG.compareFiles(a, b);
    if (!data) {
      const paths = [f.path[a], f.path[b]], texts = await Promise.all(paths.map(CG.fileText));
      return [
        h("p", { class: "card muted" }, "This copy does not include comparison highlights for this pair."),
        h("div", { class: "grid2 sidebyside" }, paths.map((path, i) =>
          texts[i] === null ? CG.noSource(path) : CG.viewer(path, texts[i]).el)),
      ];
    }
    const names = [base(f.path[a]), base(f.path[b])];
    if (names[0] === names[1]) { names[0] = f.path[a]; names[1] = f.path[b]; }
    const ranges = [[], []], connections = [];
    for (const [side, key] of [[0, "a"], [1, "b"]]) {
      const link = data.links[key];
      if (!link) continue;
      const other = 1 - side;
      ranges[side].push({ from: link.line, to: link.line, kind: "import", label: `uses ${names[other]}` });
      connections.push({ kind: "import", title: `${names[side]} uses ${names[other]}`, sub: `line ${link.line}`, jump: [[side, link.line, link.line]] });
      for (const use of link.uses) {
        ranges[other].push({ from: use.decl[0], to: use.decl[1], kind: "declared", label: `${use.name}: used by ${names[side]}` });
        for (const line of use.lines) ranges[side].push({ from: line, to: line, kind: "use" });
        connections.push({ kind: "declared", title: use.name, sub: `declared in ${names[other]} line ${use.decl[0]}${use.lines.length ? ` · used ${plural(use.lines.length, "more time", "more times")} in ${names[side]}` : ""}`,
          jump: [[other, use.decl[0], use.decl[1]], ...(use.lines.length ? [[side, use.lines[0], use.lines[0]]] : [])] });
      }
    }
    data.same.forEach((p, k) => {
      const kind = p.kind === "identical" ? "same" : "alike";
      const label = (span, name) => `${p.kind === "identical" ? "identical to" : "same structure as"} ${name} lines ${span[0]}–${span[1]}`;
      ranges[0].unshift({ from: p.a[0], to: p.a[1], kind, label: label(p.b, names[1]) });
      ranges[1].unshift({ from: p.b[0], to: p.b[1], kind, label: label(p.a, names[0]) });
      connections.push({ kind, title: `Shared passage ${k + 1} · ${p.kind === "identical" ? "identical" : "same structure"}`, sub: `lines ${p.a[0]}–${p.a[1]} and ${p.b[0]}–${p.b[1]}`, jump: [[0, p.a[0], p.a[1]], [1, p.b[0], p.b[1]]] });
    });
    const viewers = [CG.viewer(f.path[a], data.text.a, ranges[0]), CG.viewer(f.path[b], data.text.b, ranges[1])];
    const columns = h("div", { class: "grid2 sidebyside" }, viewers.map((v) => v.el));
    const kinds = new Set(ranges.flat().map((r) => r.kind));
    const legend = [["import", "link to the other file"], ["use", "use of its names"], ["declared", "where it is declared"], ["same", "identical passage"], ["alike", "same structure"]].filter(([k]) => kinds.has(k));
    const jump = (c) => h("button", { class: "item jump", onclick: () => { c.jump.forEach(([side, x, y]) => viewers[side].show(x, y)); columns.scrollIntoView({ behavior: "smooth", block: "nearest" }); } },
      h("i", { class: "swatch k-" + c.kind }), h("span", { class: "stack tight" }, h("span", { class: "strong" }, c.title), h("span", { class: "small muted" }, c.sub)));
    const link = h("div", { class: "card stack" }, h("div", { class: "row between" }, h("h2", {}, connections.length ? "What connects them" : "Nothing connects them in the code"),
        legend.length ? CG.legend(legend.map(([k, text]) => [`var(--k-${k})`, text])) : null),
      data.same.length ? h("p", { class: "small muted" }, `Repeated: ${data.share[0]}% of ${names[0]}, ${data.share[1]}% of ${names[1]}.`) : null,
      connections.length ? h("div", { class: "list connections" }, connections.map(jump)) : null);
    columns.onShown = () => connections[0]?.jump.forEach(([side, x, y]) => viewers[side].show(x, y, false));
    return [link, columns];
  };
})();
