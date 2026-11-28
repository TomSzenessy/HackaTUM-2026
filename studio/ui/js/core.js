/* Shared helpers, data model and charts. Repository text is only ever inserted as text nodes. */
const CG = { views: {}, state: { index: null, repo: null, detail: {}, repos: {}, live: null } };

CG.add = (el, kids) => {
  for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false) el.append(k instanceof Node ? k : String(k));
  return el;
};
CG.set = (el, attrs) => {
  for (const [key, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), v);
    else if (key === "class") el.setAttribute("class", v);
    else if (key === "style") el.style.cssText = v;
    else if (key === "value") el.value = v;
    else if (key === "checked") el.checked = !!v;
    else el.setAttribute(key, v === true ? "" : v);
  }
  return el;
};
const h = (tag, attrs, ...kids) => CG.add(CG.set(document.createElement(tag), attrs), kids);
const s = (tag, attrs, ...kids) => CG.add(CG.set(document.createElementNS("http://www.w3.org/2000/svg", tag), attrs), kids);

const fmt = (v) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 }));
const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e4 ? Math.round(v / 1e3) + "k" : fmt(v));
const money = (v) => (v === null || v === undefined ? "price unknown" : v === 0 ? "$0" : v < 0.0001 ? "<$0.0001" : v < 0.01 ? "$" + v.toFixed(4) : "$" + v.toFixed(v < 1 ? 3 : 2));
const base = (p) => p.slice(p.lastIndexOf("/") + 1);
const dir = (p) => p.slice(0, Math.max(0, p.lastIndexOf("/")));
const plural = (n, word) => `${fmt(n)} ${word}${n === 1 ? "" : "s"}`;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const sum = (a) => a.reduce((x, y) => x + y, 0);
const store = {
  get(key, fallback) { try { const v = localStorage.getItem("cg:" + key); return v ? JSON.parse(v) : fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem("cg:" + key, JSON.stringify(value)); } catch { /* private window */ } },
};
const PALETTE = ["--c1", "--c2", "--c3", "--c4", "--c5", "--c6", "--c7", "--c8", "--c9", "--c10", "--c11", "--c12"];
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* ---------- light and dark: follows the system until the viewer picks one ---------- */
const systemDark = matchMedia("(prefers-color-scheme: dark)");
CG.theme = () => document.documentElement.dataset.theme || (systemDark.matches ? "dark" : "light");
CG.setTheme = (theme) => { document.documentElement.dataset.theme = theme; store.set("theme", theme); };
/* Calls back whenever the colours change, whoever changed them. Returns the unsubscribe function. */
CG.onTheme = (callback) => {
  const observer = new MutationObserver(callback);
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  systemDark.addEventListener("change", callback);
  return () => { observer.disconnect(); systemDark.removeEventListener("change", callback); };
};
if (["light", "dark"].includes(store.get("theme", null))) document.documentElement.dataset.theme = store.get("theme", null);
/* The most frequent categories get their own colour, the rest share one. */
CG.colors = (values) => {
  const count = new Map();
  for (const v of values) if (v !== null && v !== undefined && v !== -1) count.set(v, (count.get(v) || 0) + 1);
  const ordered = [...count].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])));
  const map = new Map(ordered.map(([v], i) => [v, i < PALETTE.length ? PALETTE[i] : "--cx"]));
  return { of: (v) => map.get(v) || "--cx", ordered };
};
const STATUS = { good: "Good", watch: "Watch", improve: "Improve", none: "Not measured" };
const statusColor = (st) => ({ good: "var(--good)", watch: "var(--watch-fill)", improve: "var(--bad)", none: "var(--none)" })[st];
const statusOf = (score) => (score === null ? "none" : score >= 80 ? "good" : score >= 50 ? "watch" : "improve");

/* ---------- scoring: same formulas as lab/pipeline.py, so thresholds can be changed here ---------- */
CG.thresholds = (c) => ({ good: c.good, watch: c.watch, ...(store.get("limits", {})[c.key] || {}) });
CG.score = (c, value) => {
  if (value === null || value === undefined) return null;
  const { good, watch } = CG.thresholds(c);
  const eps = 1e-9;
  if (c.better === "high") {
    if (value >= good) return 80 + 20 * Math.min(1, (value - good) / Math.max(eps, 100 - good));
    if (value >= watch) return 50 + (30 * (value - watch)) / Math.max(eps, good - watch);
    return (50 * Math.max(0, value)) / Math.max(eps, watch);
  }
  if (value <= good) return 100 - (20 * value) / Math.max(eps, good);
  if (value <= watch) return 80 - (30 * (value - good)) / Math.max(eps, watch - good);
  return 50 * Math.max(0, 1 - (value - watch) / Math.max(eps, 3 * watch));
};
CG.criteria = (repo) => CG.state.index.criteria.filter((c) => repo.criteria[c.key]).map((c) => {
  const data = repo.criteria[c.key];
  const score = CG.score(c, data.value);
  const rule = c.rule.replace(/\{(\w+)\}/g, (_, k) => repo.meta.options[k] ?? k);
  return { ...c, ...data, rule, score, status: statusOf(score), limits: CG.thresholds(c) };
});
CG.weighted = (rows) => {
  const known = rows.filter((r) => r.score !== null);
  return known.length ? Math.round(sum(known.map((r) => r.weight * r.score)) / sum(known.map((r) => r.weight))) : null;
};
CG.priority = (weight, score, f) => weight * (0.35 + 0.65 * (1 - (score ?? 100) / 100)) * (0.3 + 0.7 * f.reach) * (0.3 + 0.7 * f.activity);
/* Ranked actions. The opening list holds at most two per criterion so one problem cannot hide the others. */
CG.findings = (repo) => {
  const by = new Map(CG.criteria(repo).map((c) => [c.key, c]));
  const all = repo.findings.filter((f) => by.has(f.c)).map((f) => ({ ...f, crit: by.get(f.c), priority: CG.priority(by.get(f.c).weight, by.get(f.c).score, f) }))
    .sort((a, b) => b.priority - a.priority || a.id.localeCompare(b.id));
  const per = new Map();
  const files = new Set();
  const top = all.filter((f) => {
    const key = f.c + ":" + (f.files[0] ?? f.id);
    if (f.crit.status === "good" || (per.get(f.c) || 0) >= 2 || files.has(key)) return false;
    per.set(f.c, (per.get(f.c) || 0) + 1);
    files.add(key);
    return true;
  });
  return { all, top };
};

/* ---------- loading ---------- */
CG.json = async (url) => {
  const r = await fetch(url, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${url} (${r.status})`);
  return r.json();
};
CG.api = async (path, body) => {
  const options = { headers: { "X-CheckGPT": "1" } };
  if (body !== undefined) Object.assign(options, { method: "POST", body: JSON.stringify(body), headers: { ...options.headers, "Content-Type": "application/json" } });
  const r = await fetch(path, options);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `request failed (${r.status})`);
  return data;
};
CG.loadRepo = async (slug) => {
  if (!CG.state.repos[slug]) {
    const repo = await CG.json(`data/${slug}.json`);
    const n = repo.files.path.length;
    repo.out = Array.from({ length: n }, () => []);
    repo.in = Array.from({ length: n }, () => []);
    for (const [a, b, line] of repo.edges) { repo.out[a].push([b, line]); repo.in[b].push([a, line]); }
    repo.byPath = new Map(repo.files.path.map((p, i) => [p, i]));
    repo.moduleColors = CG.colors(repo.files.mod);
    CG.state.repos[slug] = repo;
  }
  return CG.state.repos[slug];
};
CG.loadDetail = async (slug) => (CG.state.detail[slug] ||= await CG.json(`data/${slug}-files.json`));

/* ---------- navigation and common pieces ---------- */
CG.href = (...parts) => "#/" + [CG.state.repo?.meta.slug, ...parts].filter((p) => p !== undefined).map(encodeURIComponent).join("/");
CG.go = (...parts) => { location.hash = CG.href(...parts); };
CG.fileHref = (i) => CG.href("file", CG.state.repo.files.path[i]);
CG.openFile = (i) => { location.hash = CG.fileHref(i); };
CG.github = (path, line) => {
  const m = CG.state.repo.meta;
  return m.url ? `${m.url}/blob/${m.sha}/${path.split("/").map(encodeURIComponent).join("/")}${line ? "#L" + line : ""}` : null;
};
CG.moduleName = (i) => CG.state.repo.modules[CG.state.repo.files.mod[i]].name;
CG.moduleById = (id) => CG.state.repo.modules.find((m) => m.id === id)?.name || id;
CG.moduleDot = (i) => h("span", { class: "dot", style: `background:var(${CG.state.repo.moduleColors.of(CG.state.repo.files.mod[i])})` });
CG.fileChip = (i) => h("a", { class: "chip", href: CG.fileHref(i), title: CG.state.repo.files.path[i] }, CG.moduleDot(i), base(CG.state.repo.files.path[i]));

CG.ring = (score, size = 56, width = 6) => {
  const r = (size - width) / 2, len = 2 * Math.PI * r;
  const color = statusColor(statusOf(score));
  return h("div", { class: "ring", role: "img", "aria-label": score === null ? "not measured" : `score ${Math.round(score)} of 100` },
    s("svg", { width: size, height: size },
      s("circle", { cx: size / 2, cy: size / 2, r, "stroke-width": width, style: "stroke:var(--soft)" }),
      score === null ? null : s("circle", { class: "arc", cx: size / 2, cy: size / 2, r, "stroke-width": width, "stroke-dasharray": len, "stroke-dashoffset": len * (1 - Math.max(0.01, score / 100)), style: `stroke:${color};--len:${len}` })),
    h("span", { style: `font-size:${size * 0.3}px` }, score === null ? "–" : Math.round(score)));
};
CG.statusChip = (st) => h("span", { class: "chip " + st }, STATUS[st]);
CG.meter = (value, color = "var(--accent)") => h("div", { class: "meter" }, h("i", { style: `width:${clamp(value, 0, 100)}%;background:${color}` }));
CG.segment = (options, current, onpick) => h("div", { class: "segment", role: "group" },
  options.map(([id, text]) => h("button", { "aria-pressed": String(id === current), onclick: (e) => { [...e.target.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.target))); onpick(id); } }, text)));
/* [label, value, context]: the context says what the number is measured against or over which time. */
CG.facts = (pairs) => h("div", { class: "facts" }, pairs.map(([k, v, context]) => h("div", { class: "fact" }, h("b", {}, typeof v === "number" ? fmt(v) : v), h("span", {}, k), context ? h("small", {}, context) : null)));
CG.empty = (text) => h("div", { class: "empty" }, text);

/* A code excerpt. `marks` are [from, to, label] line ranges to shade. */
CG.code = (snippet, opts = {}) => {
  const marks = snippet.marks || [];
  const first = marks.length ? Math.min(...marks.map((m) => m[0])) : null;
  const link = CG.github(snippet.file, first);
  return h("div", { class: "code" },
    h("header", {}, h("a", { class: "ellipsis", href: CG.href("file", snippet.file), title: snippet.file }, `${base(snippet.file)}:${first ?? snippet.from}`),
      link ? h("a", { href: link, target: "_blank", rel: "noopener" }, "GitHub ↗") : null),
    h("pre", { style: opts.height ? `max-height:${opts.height}px` : null }, snippet.lines.map((line, k) => {
      const no = snippet.from + k;
      const mark = marks.find((m) => no >= m[0] && no <= m[1]);
      return h("div", { class: "ln" + (mark ? " mark" : "") }, h("i", {}, no), h("span", {}, line || " "), mark && mark[2] && no === mark[0] ? h("em", {}, mark[2]) : null);
    })), snippet.more ? h("footer", {}, `${fmt(snippet.more)} more lines`) : null);
};

/* ---------- diagrams ---------- */
/* A loop drawn as a ring: each arrow is an import, the dashed red one is the suggested cut. */
CG.loopRing = (hops, level, cutFrom, cutTo, onpick) => {
  const repo = CG.state.repo;
  const nodes = hops.map((x) => x.from);
  const n = nodes.length, W = 560, H = n > 3 ? 360 : 300, cx = W / 2, cy = H / 2, R = H / 2 - 46;
  const at = (k) => { const a = -Math.PI / 2 + (2 * Math.PI * k) / n; return [cx + R * 1.5 * Math.cos(a) * (n === 2 ? 0 : 1) + (n === 2 ? (k ? 150 : -150) : 0), cy + (n === 2 ? 0 : R * Math.sin(a))]; };
  const name = (id) => (level === "module" ? CG.moduleById(id) : base(id));
  const cut = Math.max(0, hops.findIndex((x) => x.from === cutFrom && x.to === cutTo) >= 0 ? hops.findIndex((x) => x.from === cutFrom && x.to === cutTo) : hops.reduce((best, x, k) => (x.n < hops[best].n ? k : best), 0));
  const edges = hops.map((hop, k) => {
    const [x1, y1] = at(k), [x2, y2] = at((k + 1) % n);
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    const bend = n === 2 ? 74 : 22;
    const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
    const qx = mx + (dy / len) * bend, qy = my - (dx / len) * bend;
    const trim = (px, py, tx, ty, d) => { const l = Math.hypot(tx - px, ty - py) || 1; return [px + ((tx - px) / l) * d, py + ((ty - py) / l) * d]; };
    const [sx, sy] = trim(x1, y1, qx, qy, 34), [ex, ey] = trim(x2, y2, qx, qy, 38);
    const color = k === cut ? "var(--bad)" : "var(--accent)";
    const ang = Math.atan2(ey - qy, ex - qx);
    return s("g", { class: "clickable", onclick: () => onpick?.(k) },
      s("path", { class: "flowline", d: `M${sx},${sy} Q${qx},${qy} ${ex},${ey}`, fill: "none", "stroke-width": k === cut ? 3 : 2, style: `stroke:${color}` }),
      s("path", { d: `M${ex + 9 * Math.cos(ang)},${ey + 9 * Math.sin(ang)} L${ex + 6 * Math.cos(ang + 2.4)},${ey + 6 * Math.sin(ang + 2.4)} L${ex + 6 * Math.cos(ang - 2.4)},${ey + 6 * Math.sin(ang - 2.4)} Z`, style: `fill:${color}` }),
      s("text", { x: (mx + qx) / 2, y: (my + qy) / 2 + 4, "text-anchor": "middle", "font-size": 11, "font-weight": 600, style: `fill:${color}; paint-order:stroke; stroke:var(--panel); stroke-width:5px` },
        level === "module" ? `${hop.n} import${hop.n === 1 ? "" : "s"}${k === cut ? " · cut here" : ""}` : k === cut ? "cut here" : `line ${hop.line}`),
      s("title", {}, `${name(hop.from)} imports ${name(hop.to)}\n${repo.files.path[hop.file]}:${hop.line}`));
  });
  const circles = nodes.map((id, k) => {
    const [x, y] = at(k);
    const text = name(id);
    const w = Math.max(64, Math.min(190, text.length * 7 + 22));
    return s("g", { class: level === "file" ? "clickable" : "", onclick: level === "file" ? () => CG.openFile(repo.byPath.get(id)) : null },
      s("rect", { x: x - w / 2, y: y - 17, width: w, height: 34, rx: 17, style: "fill:var(--panel);stroke:var(--ink);stroke-width:1.5" }),
      s("text", { x, y: y + 4, "text-anchor": "middle", "font-size": 12, "font-weight": 600 }, text.length > 25 ? "…" + text.slice(-24) : text), s("title", {}, id));
  });
  return s("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%", style: "max-width:640px;margin:0 auto;display:block" }, edges, circles);
};
/* Loop ring plus a plain-language walk through it and the import line behind each arrow. */
CG.loopStory = (hops, level, cutFrom, cutTo) => {
  const repo = CG.state.repo;
  const name = (id) => (level === "module" ? CG.moduleById(id) : base(id));
  const proof = h("div", { class: "stack" });
  const show = (k) => {
    const x = hops[k];
    proof.replaceChildren(h("div", { class: "row small" }, h("b", {}, `${name(x.from)} → ${name(x.to)}`), h("span", { class: "muted" }, level === "module" ? plural(x.n, "import") + ", for example:" : "this line:")),
      CG.code({ file: repo.files.path[x.file], from: x.line, marks: [[x.line, x.line]], lines: [x.code] }));
  };
  const cut = hops.findIndex((x) => x.from === cutFrom && x.to === cutTo);
  show(cut >= 0 ? cut : hops.reduce((best, x, k) => (x.n < hops[best].n ? k : best), 0));
  const sentence = hops.map((x, k) => `${k ? "which needs " : name(x.from) + " needs "}${name(x.to)}`).join(", ") + " again.";
  return h("div", { class: "stack" }, CG.loopRing(hops, level, cutFrom, cutTo, show),
    h("p", {}, sentence.replace(/ again\.$/, ". That closes the circle."), " ", h("span", { class: "muted" }, "None of them can be understood, built or changed on its own. Click an arrow to see its import.")), proof);
};

CG.histogram = (bins, limit, unit) => {
  const max = Math.max(1, ...bins.counts), W = 560, H = 200, n = bins.counts.length, bw = W / n;
  return s("svg", { viewBox: `0 0 ${W} ${H + 34}`, width: "100%" }, bins.counts.map((c, k) => {
    const lo = bins.edges[k], hi = bins.edges[k + 1];
    const over = lo > limit;
    const height = c ? Math.max(3, (H - 22) * Math.sqrt(c / max)) : 0;
    return s("g", {}, s("rect", { x: k * bw + 6, y: H - height, width: bw - 12, height, rx: 6, style: `fill:${over ? "var(--bad)" : "var(--accent)"};opacity:${over ? 1 : 0.75}` }),
      s("text", { x: k * bw + bw / 2, y: H - height - 6, "text-anchor": "middle", "font-size": 11, "font-weight": 600 }, short(c)),
      s("text", { class: "muted-t", x: k * bw + bw / 2, y: H + 16, "text-anchor": "middle", "font-size": 11 }, hi === undefined ? `${lo}+` : hi - 1 === lo ? `${lo}` : `${lo}–${hi - 1}`));
  }), s("text", { class: "muted-t", x: W / 2, y: H + 32, "text-anchor": "middle", "font-size": 10 }, unit + " · red is over the limit · bar height uses a square-root scale"));
};

/* Modules as rectangles sized by lines of code and coloured by a share between 0 and 100. */
CG.treemap = (rows, value, text) => {
  const W = 1000, H = 440;
  const root = d3.hierarchy({ children: rows }).sum((d) => d.loc || 0).sort((a, b) => b.value - a.value);
  d3.treemap().size([W, H]).paddingInner(3).round(true)(root);
  return s("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%" }, root.leaves().map((leaf) => {
    const m = leaf.data, v = value(m), w = leaf.x1 - leaf.x0, ht = leaf.y1 - leaf.y0;
    const color = v === null ? "var(--cx)" : `color-mix(in srgb, var(--good) ${v}%, var(--bad))`;
    return s("g", { class: "clickable", onclick: () => CG.go("files", "module:" + m.id) },
      s("rect", { x: leaf.x0, y: leaf.y0, width: w, height: ht, rx: 6, style: `fill:${color};opacity:.82` }),
      w > 70 && ht > 34 ? s("text", { x: leaf.x0 + 8, y: leaf.y0 + 17, "font-size": 12, "font-weight": 600, style: "fill:#fff" }, m.name.length > w / 7.5 ? "…" + m.name.slice(-Math.floor(w / 7.5)) : m.name) : null,
      w > 70 && ht > 34 ? s("text", { x: leaf.x0 + 8, y: leaf.y0 + 31, "font-size": 11, style: "fill:#fff;opacity:.9" }, text(m)) : null,
      s("title", {}, `${m.name}: ${text(m)} · ${fmt(m.loc)} lines`));
  }));
};

/* Churn against complexity: the top right corner is where to refactor. */
CG.scatter = () => {
  const repo = CG.state.repo, f = repo.files, limit = repo.meta.options.cognitiveLimit, hot = repo.meta.options.hotChurn;
  const W = 900, H = 420, pad = 40;
  const ids = f.path.map((_, i) => i).filter((i) => f.churn[i] > 0);
  const maxX = Math.max(hot * 2, d3.max(ids, (i) => f.churn[i]) || 1), maxY = Math.max(limit * 2, d3.max(ids, (i) => f.cog[i]) || 1);
  const x = d3.scaleSqrt([0, maxX], [pad, W - 10]), y = d3.scaleSqrt([0, maxY], [H - pad, 10]);
  return s("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%" },
    s("rect", { x: x(hot), y: 10, width: W - 10 - x(hot), height: y(limit) - 10, rx: 8, style: "fill:var(--bad-soft)" }),
    s("text", { x: W - 18, y: 28, "text-anchor": "end", "font-size": 12, "font-weight": 700, style: "fill:var(--bad)" }, "complex and busy: refactor first"),
    x.ticks(8).map((t) => s("text", { class: "muted-t", x: x(t), y: H - 22, "text-anchor": "middle", "font-size": 10 }, t)),
    y.ticks(8).map((t) => s("text", { class: "muted-t", x: pad - 8, y: y(t) + 3, "text-anchor": "end", "font-size": 10 }, t)),
    s("text", { class: "muted-t", x: W / 2, y: H - 4, "text-anchor": "middle", "font-size": 11 }, "times changed →"),
    s("text", { class: "muted-t", x: 12, y: H / 2, "text-anchor": "middle", "font-size": 11, transform: `rotate(-90 12 ${H / 2})` }, "hardest method →"),
    ids.map((i) => {
      const bad = f.churn[i] >= hot && f.cog[i] > limit;
      return s("circle", { class: "clickable", cx: x(f.churn[i]), cy: y(f.cog[i]), r: bad ? 5 : 2.6, style: `fill:${bad ? "var(--bad)" : "var(--accent)"};opacity:${bad ? 0.85 : 0.35}`, onclick: () => CG.openFile(i) },
        s("title", {}, `${f.path[i]}\nchanged ${f.churn[i]}×, hardest method ${f.cog[i]}`));
    }));
};

/* Directed flows between two sets of names (modules or layers): width is the number of imports. */
CG.flowDiagram = (flows, onpick) => {
  const left = [...new Set(flows.map((f) => f.from))], right = [...new Set(flows.map((f) => f.to))];
  const W = 760, row = 42, H = Math.max(left.length, right.length) * row + 34;
  const yl = (k) => 38 + k * row + ((H - 34 - left.length * row) / 2), yr = (k) => 38 + k * row + ((H - 34 - right.length * row) / 2);
  const max = Math.max(...flows.map((f) => f.n));
  const box = (x, y, text) => s("g", {}, s("rect", { x, y: y - 15, width: 190, height: 30, rx: 9, style: "fill:var(--soft)" }), s("text", { x: x + 95, y: y + 4, "text-anchor": "middle", "font-size": 12, "font-weight": 600 }, text.length > 26 ? "…" + text.slice(-25) : text));
  return s("svg", { viewBox: `0 0 ${W} ${H}`, width: "100%" },
    flows.map((f) => {
      const a = yl(left.indexOf(f.from)), b = yr(right.indexOf(f.to));
      return s("g", { class: "clickable", onclick: () => onpick(f) },
        s("path", { d: `M200,${a} C380,${a} 380,${b} 560,${b}`, fill: "none", "stroke-width": 2 + 12 * Math.sqrt(f.n / max), style: `stroke:${f.declared ? "var(--bad)" : "var(--watch-fill)"};opacity:.6` }),
        s("title", {}, `${f.from} → ${f.to}: ${f.n} imports break ${f.rule}`));
    }),
    left.map((t, k) => box(10, yl(k), t)), right.map((t, k) => box(560, yr(k), t)),
    s("text", { class: "muted-t", x: 105, y: 11, "text-anchor": "middle", "font-size": 10 }, "FROM"), s("text", { class: "muted-t", x: 655, y: 11, "text-anchor": "middle", "font-size": 10 }, "MUST NOT REACH"));
};

CG.bars = (rows) => h("div", { class: "list" }, rows.map((r) => h("button", { class: "item", onclick: r.onclick, style: "grid-template-columns:minmax(120px,1.2fr) minmax(80px,2fr) auto" },
  h("span", { class: "ellipsis", title: r.title || r.label }, r.label), CG.meter(r.share, r.color), h("span", { class: "small muted num" }, r.value))));
