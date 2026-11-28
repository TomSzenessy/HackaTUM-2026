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

  /* A whole file. `ranges` are {from, to, kind, label}; the first range that covers a line colours it, a label is printed above its first line. */
  CG.viewer = (path, text, ranges = [], opts = {}) => {
    const lines = text.split("\n");
    if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
    const kinds = Array.from({ length: lines.length + 1 }, () => null), notes = new Map();
    for (const r of ranges) {
      for (let n = r.from; n <= Math.min(r.to, lines.length); n++) kinds[n] ||= r.kind;
      if (r.label && r.from <= lines.length) notes.set(r.from, [...(notes.get(r.from) || []), r]);
    }
    const rows = [];
    const pre = h("pre", { style: `max-height:${opts.height || "70vh"}`, tabindex: 0, "aria-label": `Source of ${path}` }, lines.map((line, k) => {
      const no = k + 1;
      const row = h("div", { class: "ln" + (kinds[no] ? " k-" + kinds[no] : "") }, h("i", {}, no), h("span", {}, line || " "));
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
    for (const f of CG.findings(CG.state.repo).all) for (const block of f.code) if (block.file === path) {
      for (const [from, to, label] of block.marks) spots.push({ from, to, label: label || f.crit.title, finding: f });
    }
    return spots.sort((a, b) => a.from - b.from);
  };

  CG.views.code = async (arg) => {
    const repo = CG.state.repo;
    const m = /^(.*?)(?::L(\d+)-(\d+))?$/.exec(arg || "");
    const path = m[1], from = m[2] ? Number(m[2]) : null, to = m[3] ? Number(m[3]) : null;
    const i = repo.byPath.get(path);
    const [text, detail] = await Promise.all([CG.fileText(path), CG.loadDetail(repo.meta.slug)]);
    const back = h("a", { href: i === undefined ? CG.href("files") : CG.fileHref(i) }, i === undefined ? "← All files" : `← About ${base(path)}`);
    if (text === null) return h("div", { class: "view" }, back, CG.noSource(path));
    const spots = spotsOf(path);
    const ranges = [...(from ? [{ from, to, kind: "focus" }] : []), ...spots.map((x) => ({ from: x.from, to: x.to, kind: "problem", label: x.label }))];
    const viewer = CG.viewer(path, text, ranges, { height: "calc(100vh - 210px)" });
    const symbols = i === undefined ? [] : detail.symbols[i];
    const jump = (line, end, title, sub) => h("button", { class: "item jump", onclick: () => viewer.show(line, end) }, h("span", { class: "stack tight" }, h("span", { class: "strong" }, title), h("span", { class: "small muted" }, sub)));
    const rail = h("div", { class: "stack" },
      CG.panel(spots.length ? `${plural(spots.length, "marked place")}` : "No marked places", spots.length ? "Shaded lines are named by an action. Click to jump." : "No action points at a line of this file.",
        h("div", { class: "list rail" }, spots.map((x) => h("div", { class: "spot" }, jump(x.from, x.to, x.label, `line ${x.from}${x.to > x.from ? "–" + x.to : ""}`), h("a", { class: "small", href: CG.href("fix", x.finding.id) }, x.finding.title + " →"))))),
      symbols.length ? CG.panel("Jump to", null, h("div", { class: "list rail" }, symbols.map(([name, line, , cog]) => jump(line, line, name, cog === null ? `type · line ${line}` : `line ${line} · difficulty ${cog}`)))) : null);
    const root = h("div", { class: "view" }, back, h("h1", { class: "path" }, path), h("div", { class: "codepage" }, viewer.el, rail));
    root.onMount = () => { const target = from || spots[0]?.from; if (target) viewer.show(target, to || target, false); };
    return root;
  };

  /* ---------- two files side by side ---------- */
  const picker = (label, current, onpick) => {
    const repo = CG.state.repo, f = repo.files;
    const input = h("input", { type: "search", placeholder: "Type part of a file name…", value: current === null ? "" : base(f.path[current]), "aria-label": label });
    const options = h("div", { class: "list suggestions" });
    input.addEventListener("input", () => {
      const q = input.value.toLowerCase();
      const hits = q.length < 2 ? [] : f.path.map((_, i) => i).filter((i) => f.path[i].toLowerCase().includes(q)).sort((a, b) => f.rank[b] - f.rank[a]).slice(0, 8);
      options.replaceChildren(...hits.map((i) => h("button", { class: "item", onclick: () => onpick(i) }, CG.moduleDot(i), h("span", { class: "stack tight" }, h("span", { class: "strong ellipsis" }, base(f.path[i])), h("span", { class: "small muted ellipsis" }, f.path[i])))));
    });
    return h("div", { class: "stack" }, h("label", { class: "field" }, label, input), options);
  };

  CG.views.compare = async (arg) => {
    const repo = CG.state.repo, f = repo.files;
    const [a, b] = (arg || "").split("-").map((v) => (v !== "" && f.path[Number(v)] ? Number(v) : null)).concat([null, null]);
    const go = (x, y) => CG.go("compare", `${x ?? ""}-${y ?? ""}`);
    const pickers = h("div", { class: "grid2" }, h("div", { class: "card" }, picker("First file", a, (i) => go(i, b))), h("div", { class: "card" }, picker("Second file", b, (i) => go(a, i))));
    const intro = CG.intro("Compare two files", "Shows both files in full and shades what connects them and what they have in common.");
    if (a === null || b === null || a === b) {
      const mutual = repo.edges.filter(([x, y]) => x < y && repo.out[y].some(([k]) => k === x)).slice(0, 8);
      const pairs = [...mutual.map(([x, y]) => [x, y, "import each other"]), ...repo.findings.filter((x) => x.pair).map((x) => [x.pair[0], x.pair[1], x.c === "hidden" ? "change together without an import" : "share a name"])].slice(0, 12);
      return h("div", { class: "view" }, intro, pickers, pairs.length ? CG.panel("Pairs worth a look", "Click one to compare it.", h("div", { class: "list" }, pairs.map(([x, y, why]) => h("a", { class: "item jump", href: CG.compareHref(x, y) }, CG.moduleDot(x), h("span", { class: "stack tight" }, h("span", { class: "strong wrap" }, `${base(f.path[x])} and ${base(f.path[y])}`), h("span", { class: "small muted" }, why)))))) : null);
    }
    const data = await CG.compareFiles(a, b);
    if (!data) return h("div", { class: "view" }, intro, pickers, CG.noSource(f.path[a]), CG.noSource(f.path[b]));
    const names = [base(f.path[a]), base(f.path[b])];
    if (names[0] === names[1]) { names[0] = f.path[a]; names[1] = f.path[b]; }
    const ranges = [[], []], connections = [];
    for (const [side, key] of [[0, "a"], [1, "b"]]) {
      const link = data.links[key];
      if (!link) continue;
      const other = 1 - side;
      ranges[side].push({ from: link.line, to: link.line, kind: "import", label: `imports ${names[other]}` });
      connections.push({ kind: "import", title: `${names[side]} imports ${names[other]}`, sub: `line ${link.line}`, jump: [[side, link.line, link.line]] });
      for (const use of link.uses) {
        ranges[other].push({ from: use.decl[0], to: use.decl[1], kind: "declared", label: `${use.name}: declared here, used by ${names[side]}` });
        for (const line of use.lines) ranges[side].push({ from: line, to: line, kind: "use" });
        connections.push({ kind: "declared", title: use.name, sub: `declared in ${names[other]} line ${use.decl[0]} · used ${plural(use.lines.length, "time")} in ${names[side]}${use.lines.length ? " (line " + use.lines.slice(0, 5).join(", ") + (use.lines.length > 5 ? "…" : "") + ")" : ""}`,
          jump: [[other, use.decl[0], use.decl[1]], ...(use.lines.length ? [[side, use.lines[0], use.lines[0]]] : [])] });
      }
    }
    data.same.forEach((p, k) => {
      const kind = p.kind === "identical" ? "same" : "alike";
      const label = (otherSpan, otherName) => `${p.kind === "identical" ? "identical to" : "same structure as"} ${otherName} lines ${otherSpan[0]}–${otherSpan[1]}`;
      ranges[0].unshift({ from: p.a[0], to: p.a[1], kind, label: label(p.b, names[1]) });
      ranges[1].unshift({ from: p.b[0], to: p.b[1], kind, label: label(p.a, names[0]) });
      connections.push({ kind, title: `Shared passage ${k + 1}: ${p.kind === "identical" ? "identical" : "same structure, other names"}`, sub: `lines ${p.a[0]}–${p.a[1]} and ${p.b[0]}–${p.b[1]}`, jump: [[0, p.a[0], p.a[1]], [1, p.b[0], p.b[1]]] });
    });
    const viewers = [CG.viewer(f.path[a], data.text.a, ranges[0]), CG.viewer(f.path[b], data.text.b, ranges[1])];
    const linked = data.links.a && data.links.b ? "They import each other, so neither works without the other." : data.links.a ? `${names[0]} depends on ${names[1]}.` : data.links.b ? `${names[1]} depends on ${names[0]}.` : "Neither file imports the other.";
    const change = repo.cochange.find(([x, y]) => (x === a && y === b) || (x === b && y === a));
    const shared = data.same.length ? `${data.share[0]}% of ${names[0]} and ${data.share[1]}% of ${names[1]} is repeated in the other.` : "They share no passage of code.";
    const jump = (c) => h("button", { class: "item jump", onclick: () => { c.jump.forEach(([side, x, y]) => viewers[side].show(x, y)); columns.scrollIntoView({ behavior: "smooth", block: "nearest" }); } },
      h("i", { class: "swatch k-" + c.kind }), h("span", { class: "stack tight" }, h("span", { class: "strong" }, c.title), h("span", { class: "small muted" }, c.sub)));
    const columns = h("div", { class: "grid2 sidebyside" }, viewers.map((v) => v.el));
    const root = h("div", { class: "view" }, intro, pickers,
      CG.panel(`${names[0]} and ${names[1]}`, `${linked} ${shared}${change ? ` They changed in the same commit ${change[2]} times ${repo.window.phrase}.` : ""}`,
        CG.legend([["var(--k-import)", "import line"], ["var(--k-use)", "uses of an imported name"], ["var(--k-declared)", "where that name is declared"], ["var(--k-same)", "identical passage"], ["var(--k-alike)", "same structure"]]),
        connections.length ? h("div", { class: "list connections" }, connections.map(jump)) : CG.empty("Nothing connects these two files in the code.")),
      columns);
    root.onMount = () => connections[0]?.jump.forEach(([side, x, y]) => viewers[side].show(x, y, false));
    return root;
  };
})();
