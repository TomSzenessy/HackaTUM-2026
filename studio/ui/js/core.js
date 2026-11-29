/* Shared helpers, data model and charts. Repository text is only ever inserted as text nodes. */
const CG = { views: {}, state: { index: null, repo: null, detail: {}, repos: {}, code: {}, live: null } };

CG.add = (el, kids) => {
  for (const k of kids.flat(Infinity)) if (k !== null && k !== undefined && k !== false) el.append(k instanceof Node ? k : String(k));
  return el;
};
/* replaceChildren() would print a null child as the text "null"; this skips it like CG.add does. */
CG.replace = (el, ...kids) => { el.replaceChildren(); return CG.add(el, kids); };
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

const fmt = (v) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 1 }));
const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e4 ? Math.round(v / 1e3) + "k" : fmt(v));
const money = (v) => (v === null || v === undefined ? "price unknown" : v === 0 ? "$0" : v < 0.0001 ? "<$0.0001" : v < 0.01 ? "$" + v.toFixed(4) : "$" + v.toFixed(v < 1 ? 3 : 2));
const base = (p) => p.slice(p.lastIndexOf("/") + 1);
const dir = (p) => p.slice(0, Math.max(0, p.lastIndexOf("/")));
/* A value with its unit: no space before a percent sign. */
const measure = (v, unit) => `${fmt(v)}${unit.startsWith("%") ? "" : " "}${unit}`;
const plural = (n, word, many = word + "s") => `${fmt(n)} ${n === 1 ? word : many}`;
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
const STATUS = { good: "Good", watch: "Could be better", improve: "Needs work", none: "Not measured" };
const statusColor = (st) => ({ good: "var(--good)", watch: "var(--watch-fill)", improve: "var(--bad)", none: "var(--none)" })[st];
const statusOf = (score) => (score === null || score === undefined ? "none" : score >= 80 ? "good" : score >= 50 ? "watch" : "improve");

/* ---------- scoring: same formulas as score_of in pipeline.py, so thresholds can be changed here ---------- */
/* user limits come from local storage: ignore non-numbers and put an inverted pair back in order (#71) */
CG.thresholds = (c) => {
  const own = store.get("limits", {})[c.key] || {};
  const num = (v, fallback) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? fallback : Number(v));
  let good = num(own.good, c.good), watch = num(own.watch, c.watch);
  if (c.better === "high" ? watch > good : watch < good) [good, watch] = [watch, good];
  return { good, watch };
};
/* official: score with the configured defaults, ignoring thresholds changed in this browser (the certificate, #95) */
CG.score = (c, value, official = false) => {
  if (value === null || value === undefined) return null;
  const { good, watch } = official ? { good: c.good, watch: c.watch } : CG.thresholds(c);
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
CG.criteria = (repo, { official = false } = {}) => CG.state.index.criteria.filter((c) => repo.criteria[c.key]).map((c) => {
  const data = repo.criteria[c.key];
  const score = CG.score(c, data.value, official);
  const fill = (text) => (text || "").replace(/\{(\w+)\}/g, (_, k) => repo.meta.options[k] ?? k);
  return { ...c, ...data, unit: fill(c.unit), rule: fill(c.rule), score, status: statusOf(score), limits: official ? { good: c.good, watch: c.watch } : CG.thresholds(c) };
});
/* Plain-English breakdown of how a criterion's measured value maps to its 0-100 score. */
CG.scoreExplain = (c) => {
  const { good, watch } = c.limits;
  const u = c.shortUnit || "";
  const fmtU = (v) => (u.startsWith("%") ? `${fmt(v)}%` : `${fmt(v)}${u ? " " + u : ""}`);
  const score = c.score === null ? null : Math.round(c.score);
  if (c.better === "high") {
    const scale = `100${u.startsWith("%") ? "%" : ""} → 100 · Good ≥ ${fmtU(good)} → 80 · Watch ≥ ${fmtU(watch)} → 50 · 0 → 0`;
    if (c.value === null) return { scale, math: "Not measured — excluded from the overall score." };
    const v = c.value;
    const math = v >= good
      ? `${fmtU(v)} → 80 + 20 × (${fmt(v)} − ${fmt(good)}) / (${fmt(100 - good)}) = ${score} / 100`
      : v >= watch
        ? `${fmtU(v)} → 50 + 30 × (${fmt(v)} − ${fmt(watch)}) / (${fmt(good - watch)}) = ${score} / 100`
        : `${fmtU(v)} → 50 × ${fmt(v)} / ${fmt(watch)} = ${score} / 100`;
    return { scale, math };
  }
  const zeroAt = 4 * watch;
  const scale = `0 → 100 · Good ≤ ${fmtU(good)} → 80 · Watch ≤ ${fmtU(watch)} → 50 · ≥ ${fmtU(zeroAt)} → 0`;
  if (c.value === null) return { scale, math: "Not measured — excluded from the overall score." };
  const v = c.value;
  const math = v <= good
    ? `${fmtU(v)} → 100 − 20 × ${fmt(v)} / ${fmt(good)} = ${score} / 100`
    : v <= watch
      ? `${fmtU(v)} → 80 − 30 × (${fmt(v)} − ${fmt(good)}) / (${fmt(watch - good)}) = ${score} / 100`
      : v >= zeroAt
        ? `${fmtU(v)} ≥ ${fmtU(zeroAt)} (4× watch) → 0 / 100`
        : `${fmtU(v)} → 50 × (1 − (${fmt(v)} − ${fmt(watch)}) / ${fmt(3 * watch)}) = ${score} / 100`;
  return { scale, math };
};
/* Commit-topic divergent change assessment (#50), matching engine/web semantics. */
CG.assessCommitTopics = (data, windowSize) => {
  const byFile = new Map();
  let skipped = 0;
  for (const commit of (data?.commits || []).slice(0, windowSize)) {
    if (commit.topic === null || commit.topic === undefined || commit.skipped) { skipped += 1; continue; }
    for (const fid of new Set(commit.files)) {
      if (data.roles && data.roles[String(fid)] && data.roles[String(fid)] !== "logic") continue;
      let byTopic = byFile.get(fid);
      if (!byTopic) { byTopic = new Map(); byFile.set(fid, byTopic); }
      let rows = byTopic.get(commit.topic);
      if (!rows) { rows = []; byTopic.set(commit.topic, rows); }
      rows.push(commit);
    }
  }
  const files = [];
  for (const [fid, byTopic] of byFile) {
    const topics = [];
    let supportedCommits = 0, totalCommits = 0;
    for (const [id, commits] of byTopic) {
      totalCommits += commits.length;
      if (commits.length < 2) continue;
      supportedCommits += commits.length;
      topics.push({ id, commits });
    }
    if (topics.length < 2) continue;
    topics.sort((a, b) => b.commits.length - a.commits.length || a.id - b.id);
    files.push({ file: fid, totalCommits, supportedCommits, topics });
  }
  files.sort((a, b) => b.topics.length - a.topics.length || b.supportedCommits - a.supportedCommits || a.file - b.file);
  return { files, skipped };
};
CG.weighted = (rows) => {
  const known = rows.filter((r) => r.score !== null);
  return known.length ? Math.round(sum(known.map((r) => r.weight * r.score)) / sum(known.map((r) => r.weight))) : null;
};
CG.priority = (weight, score, f) => weight * (0.35 + 0.65 * (1 - (score ?? 100) / 100)) * (0.3 + 0.7 * f.reach) * (0.3 + 0.7 * f.activity);
/* Ranked actions. The opening list holds at most two per criterion so one problem cannot hide the others. */
CG.findings = (repo) => {
  const by = new Map(CG.criteria(repo).map((c) => [c.key, c]));
  /* An action that improves several checks is listed once, under the one that is furthest from its target. */
  const worst = (f) => {
    const after = { [f.c]: f.after, ...f.also };
    const keys = Object.keys(after).filter((k) => by.has(k)).sort((x, y) => (by.get(x).score ?? 101) - (by.get(y).score ?? 101));
    return keys.length ? { ...f, c: keys[0], after: after[keys[0]], checks: keys } : { ...f, checks: [] };
  };
  const all = repo.findings.map(worst).filter((f) => by.has(f.c)).map((f) => ({ ...f, crit: by.get(f.c), priority: CG.priority(by.get(f.c).weight, by.get(f.c).score, f) }))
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
/* One request per file and repository: callers that arrive while it loads share the same promise,
   and a failed request is not remembered, so the next call tries again (#77). */
const pending = {};
const cached = (bucket, slug, load) => {
  if (CG.state[bucket][slug]) return Promise.resolve(CG.state[bucket][slug]);
  const key = `${bucket}:${slug}`;
  return (pending[key] ||= load().then((value) => (CG.state[bucket][slug] = value)).finally(() => { delete pending[key]; }));
};
CG.loadRepo = (slug) => cached("repos", slug, async () => {
  const repo = await CG.json(`data/${slug}.json`);
  const n = repo.files.path.length;
  repo.out = Array.from({ length: n }, () => []);
  repo.in = Array.from({ length: n }, () => []);
  for (const [a, b, line] of repo.edges) { repo.out[a].push([b, line]); repo.in[b].push([a, line]); }
  repo.byPath = new Map(repo.files.path.map((p, i) => [p, i]));
  repo.moduleColors = CG.colors(repo.files.mod);
  CG.loadDetail(slug).catch(() => {});   // so hover cards can say what a file is for
  return repo;
});
CG.loadDetail = (slug) => cached("detail", slug, () => CG.json(`data/${slug}-files.json`));

/* Sources stored with the report, used when no local server can read them. A failed fetch gives an
   empty set for this call only. */
CG.loadCode = (slug) => cached("code", slug, () => CG.json(`data/${slug}-code.json`)).catch(() => ({ files: {}, compare: {} }));
const query = (params) => Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
/* The whole text of a file, or null when this copy of the report does not hold it. */
CG.fileText = async (path) => {
  const slug = CG.state.repo.meta.slug;
  if (CG.state.live) {
    try { return (await CG.api(`/api/file?${query({ repo: slug, path })}`)).text; } catch { /* the clone may be gone: use the stored copy */ }
  }
  return (await CG.loadCode(slug)).files[path] ?? null;
};
/* How two files connect and what they share, with both texts. Null when it cannot be computed here. */
CG.compareFiles = async (i, j) => {
  const repo = CG.state.repo, a = repo.files.path[i], b = repo.files.path[j];
  if (CG.state.live) {
    try { return await CG.api(`/api/compare?${query({ repo: repo.meta.slug, a, b })}`); } catch { /* fall back to the stored copy */ }
  }
  const code = await CG.loadCode(repo.meta.slug);
  const text = { a: code.files[a], b: code.files[b] };
  if (text.a === undefined || text.b === undefined) return null;
  const direct = code.compare[`${i}|${j}`];
  if (direct) return { ...direct, text };
  const swapped = code.compare[`${j}|${i}`];
  if (!swapped) return null;
  const flip = (o) => ({ ...(o.b ? { a: o.b } : {}), ...(o.a ? { b: o.a } : {}) });
  return { a, b, links: flip(swapped.links), same: swapped.same.map((p) => ({ ...p, a: p.b, b: p.a })), share: [...swapped.share].reverse(), text };
};

/* ---------- navigation and common pieces ---------- */
CG.href = (...parts) => "#/" + [CG.state.repo?.meta.slug, ...parts].filter((p) => p !== undefined).map(encodeURIComponent).join("/");
CG.go = (...parts) => { location.hash = CG.href(...parts); };
CG.fileHref = (i) => CG.href("file", CG.state.repo.files.path[i]);
CG.openFile = (i) => { location.hash = CG.fileHref(i); };
CG.codeHref = (path, from, to) => CG.href("code", from ? `${path}:L${from}-${to || from}` : path);
CG.compareHref = (i, j) => CG.href("similar", `compare:${i}:${j}`);
CG.github = (path, line) => {
  const m = CG.state.repo.meta;
  return m.url ? `${m.url}/blob/${m.sha}/${path.split("/").map(encodeURIComponent).join("/")}${line ? "#L" + line : ""}` : null;
};
CG.moduleName = (i) => CG.state.repo.modules[CG.state.repo.files.mod[i]].name;
CG.moduleById = (id) => CG.state.repo.modules.find((m) => m.id === id)?.name || id;
CG.moduleDot = (i) => h("span", { class: "dot", style: `background:var(${CG.state.repo.moduleColors.of(CG.state.repo.files.mod[i])})` });
/* ---------- hover cards: what something is, in words, wherever it is drawn ---------- */
CG.card = (() => {
  const box = h("div", { id: "graph-hovercard", class: "hovercard", role: "tooltip", hidden: true });
  let owner = null;
  let input = null;
  const hide = () => {
    owner?.removeAttribute("aria-describedby");
    box.hidden = true;
    owner = input = null;
  };
  const place = (x, y) => {
    const w = box.offsetWidth, ht = box.offsetHeight;
    box.style.left = clamp(x + 14 + w > innerWidth - 8 ? x - w - 14 : x + 14, 8, Math.max(8, innerWidth - w - 8)) + "px";
    box.style.top = clamp(y + 14 + ht > innerHeight - 8 ? y - ht - 14 : y + 14, 8, Math.max(8, innerHeight - ht - 8)) + "px";
  };
  const show = (el, data, x, y, source = "pointer") => {
    if (owner !== el) hide();
    if (!box.isConnected) document.body.append(box);
    owner = el;
    input = source;
    CG.replace(box);
    CG.add(box, [h("b", {}, data.title), data.sub ? h("span", { class: "sub" }, data.sub) : null,
      (data.text || []).filter(Boolean).map((t) => h("p", {}, t)),
      data.rows?.length ? h("dl", {}, data.rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])) : null,
      data.hint ? h("span", { class: "hint" }, data.hint) : null]);
    box.hidden = false;
    el.setAttribute("aria-describedby", box.id);
    place(x, y);
  };
  addEventListener("scroll", () => { if (input !== "keyboard") hide(); }, true);
  addEventListener("hashchange", hide);
  addEventListener("pointerdown", (e) => { if (owner && !owner.contains(e.target)) hide(); });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape" && owner) hide();
  });
  return {
    show, hide,
    isShown: (el, source) => owner === el && input === source,
    move: (el, x, y) => { if (owner === el && input === "pointer") place(x, y); },
  };
})();
/* `content` returns {title, sub, text: [], rows: [[label, value]], hint}; it is built only when shown. */
CG.hover = (el, content, previewOnTouch = el instanceof SVGElement) => {
  const svg = el instanceof SVGElement;
  const action = svg ? el.classList.contains("clickable") : el.matches("a[href], button");
  const anchored = (source) => {
    const { left, width, bottom } = el.getBoundingClientRect();
    CG.card.show(el, content(), left + width / 2, bottom, source);
  };
  el.addEventListener("pointerenter", (e) => {
    if (e.pointerType !== "touch" && !CG.card.isShown(el, "keyboard")) CG.card.show(el, content(), e.clientX, e.clientY);
  });
  el.addEventListener("pointermove", (e) => CG.card.move(el, e.clientX, e.clientY));
  el.addEventListener("pointerleave", () => { if (CG.card.isShown(el, "pointer")) CG.card.hide(); });
  el.addEventListener("focus", () => { if (el.matches(":focus-visible")) anchored("keyboard"); });
  el.addEventListener("blur", () => { if (CG.card.isShown(el, "keyboard")) CG.card.hide(); });
  if (!action || svg) el.setAttribute("tabindex", "0");
  if (svg && action) {
    el.setAttribute("role", "button");
    el.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      if (!e.repeat) el.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
  }
  if (previewOnTouch || !action) {
    el.addEventListener("click", (e) => {
      if (e.pointerType !== "touch") return;
      if (!action && e.target.closest("a[href], button, input, select, [role=button]")) return;
      if (action && CG.card.isShown(el, "touch")) { CG.card.hide(); return; }
      e.preventDefault();
      e.stopImmediatePropagation();
      anchored("touch");
    }, true);
  }
  return el;
};
CG.fileCard = (i, extra = {}) => {
  const repo = CG.state.repo, f = repo.files, about = CG.state.detail[repo.meta.slug]?.about?.[i];
  const problems = CG.flags ? CG.flags(i).map((x) => x.text) : [];
  return { title: base(f.path[i]), sub: dir(f.path[i]) || "top folder", text: [about || null],
    rows: [["Module", CG.moduleName(i)], ["Lines", fmt(f.loc[i])], ["It imports", plural(repo.out[i].length, "file")], ["Imported by", plural(repo.in[i].length, "file")],
      ["Changed", `${plural(f.churn[i], "time")} ${repo.window.phrase}`], ["Problems", problems.length ? problems.join(", ") : "none found"]],
    hint: "Click to open this file", ...extra };
};
CG.moduleCard = (m, extra = {}) => ({ title: m.name, sub: "a module: the files of one folder", text: [m.about || null],
  rows: [["Files", fmt(m.files)], ["Lines", fmt(m.loc)], ["Imports that stay inside", m.cohesion === null ? "no imports" : `${fmt(m.cohesion)}%`],
    ["Files with a test", m.tested === null || m.tested === undefined ? "–" : `${fmt(m.tested)}%`], ["Files explained", m.docs === null || m.docs === undefined ? "–" : `${fmt(m.docs)}%`]],
  hint: "Click to list its files", ...extra });

CG.fileChip = (i) => CG.hover(h("a", { class: "chip", href: CG.fileHref(i) }, CG.moduleDot(i), base(CG.state.repo.files.path[i])), () => CG.fileCard(i));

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
const EFFORT = { Small: "under an hour", Medium: "about a day", Large: "several days" };
CG.effortChip = (effort) => (effort ? CG.hover(h("span", { class: "chip effort" }, `${effort} change`), () => ({ title: `${effort} change`, text: [`A rough guess from how many files and lines are involved: ${EFFORT[effort] || effort}.`] })) : null);
CG.meter = (value, color = "var(--accent)") => h("div", { class: "meter" }, h("i", { style: `width:${clamp(value, 0, 100)}%;background:${color}` }));
CG.segment = (options, current, onpick) => h("div", { class: "segment", role: "group" },
  options.map(([id, text]) => h("button", { type: "button", "aria-pressed": String(id === current), onclick: (e) => { [...e.currentTarget.parentNode.children].forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); onpick(id); } }, text)));
/* [label, value, context]: the context says what the number is measured against or over which time. */
CG.facts = (pairs) => h("div", { class: "facts" }, pairs.map(([k, v, context]) => h("div", { class: "fact" }, h("b", {}, typeof v === "number" ? fmt(v) : v), h("span", {}, k), context ? h("small", {}, context) : null)));
CG.empty = (text) => h("div", { class: "empty" }, text);
CG.legend = (items) => h("div", { class: "legend" }, items.map(([color, text]) => h("span", {}, h("i", { style: `background:${color}` }), text)));

/* Rows with a bar: [{label, sub, share, value, color, onclick, card}] */
CG.bars = (rows) => h("div", { class: "list" }, rows.map((r) => {
  const row = h("button", { class: "item bar", onclick: r.onclick },
    h("span", { class: "stack tight" }, h("span", { class: "ellipsis strong" }, r.label), r.sub ? h("span", { class: "small muted ellipsis" }, r.sub) : null),
    CG.meter(r.share, r.color), h("span", { class: "small muted num" }, r.value));
  return r.card ? CG.hover(row, r.card) : row;
}));

/* Draws `draw(width)` at the real width of its box, so text keeps its size on every screen. */
CG.responsive = (draw) => {
  const box = h("div", { class: "responsive" });
  let last = 0;
  const redraw = () => {
    const w = Math.round(box.clientWidth);
    if (w && w !== last) { last = w; CG.replace(box, draw(w)); }
  };
  /* drawing changes the box, so do it after the observer has finished; a box taken out of the
     page reports a last resize, and then its observer lets go of it (#77) */
  const observer = new ResizeObserver(() => {
    if (!box.isConnected) { observer.disconnect(); return; }
    setTimeout(redraw);
  });
  observer.observe(box);
  document.fonts.ready.then(() => { last = 0; redraw(); });
  return box;
};
const ruler = document.createElement("canvas").getContext("2d");
CG.textWidth = (text, size, weight = 400) => { ruler.font = `${weight} ${size}px ${css("--sans")}`; return ruler.measureText(text).width; };
