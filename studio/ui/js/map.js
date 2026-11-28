/* The map: every file as a dot. Switch how they are grouped and coloured; dots travel to their new place. */
(() => {
  const SIZE = 1000;
  /* id, button, what a position on the map means */
  const layouts = (repo) => [
    ["module", "Folders", "Each large circle is a module (a folder). Lines between circles are imports between them; thicker means more."],
    ["community", "Import groups", "Files that import each other a lot are put in one circle, whatever folder they are in."],
    ...(repo.files.cluster ? [["topic", "Topics", "Files about the same subject are put in one circle, according to AI."], ["meaning", "By meaning", "Files that AI reads as similar sit close together. Distance, not circles, carries the meaning."]] : []),
    ...(repo.files.layer.some((l) => l !== "unknown") ? [["layer", "Layers", "Files are grouped by the technical layer their folder names suggest."]] : []),
  ];

  const layerName = (v) => (v === "unknown" ? "no layer found" : v);
  const groupOf = (repo, layout, i) => {
    const f = repo.files;
    return layout === "module" ? f.mod[i] : layout === "community" ? f.community[i] : layout === "topic" ? f.cluster[i] : f.layer[i];
  };
  const groupName = (repo, layout, g, members) => {
    if (layout === "module") return repo.modules[g].name;
    if (layout === "topic") return g < 0 ? "not read by AI" : repo.topics[g];
    if (layout === "layer") return layerName(g);
    const count = new Map();
    for (const i of members) count.set(repo.files.mod[i], (count.get(repo.files.mod[i]) || 0) + 1);
    const [m, n] = [...count].sort((a, b) => b[1] - a[1])[0];
    return `${repo.modules[m].name} ${Math.round((100 * n) / members.length)}%`;
  };

  const heat = (v) => (v <= 0 ? "--cx" : v < 0.34 ? "--c1" : v < 0.67 ? "--watch-fill" : "--bad");
  const colourings = (repo) => {
    const f = repo.files, p = repo.meta.options;
    const cats = (label, values, name) => { const c = CG.colors(values); return { label, of: (i) => c.of(values[i]), legend: c.ordered.slice(0, 12).map(([v, n]) => [v, name(v), c.of(v), n]), value: (i) => values[i] }; };
    const scale = (label, level, legend) => ({ label, of: level, legend: legend.map(([token, text]) => [token, text, token]), value: level });
    const maxChurn = d3.quantile(f.churn.filter((c) => c > 0).sort(d3.ascending), 0.95) || 1;
    return {
      module: cats("Folder", f.mod, (v) => repo.modules[v].name),
      risk: scale("Bug risk", (i) => (f.churn[i] >= p.hotChurn && f.cog[i] > p.cognitiveLimit ? "--bad" : f.cog[i] > p.cognitiveLimit ? "--watch-fill" : "--cx"), [["--bad", "hard to read and changed often"], ["--watch-fill", "hard to read"], ["--cx", "fine"]]),
      loops: scale("Circles", (i) => (f.cycle[i] === 1 ? "--bad" : f.cycle[i] ? "--watch-fill" : "--cx"), [["--bad", "in the largest circle of imports"], ["--watch-fill", "in a smaller circle"], ["--cx", "in no circle"]]),
      tests: scale("Tests", (i) => (!f.testable[i] ? "--cx" : f.test[i] ? "--good" : "--bad"), [["--good", "a test uses it"], ["--bad", "no test"], ["--cx", "nothing to test"]]),
      docs: scale("Descriptions", (i) => (!(f.declares ?? f.testable)[i] ? "--cx" : f.doc[i] ? "--good" : "--bad"), [["--good", "has a describing comment"], ["--bad", "no description"], ["--cx", "nothing to describe"]]),
      churn: scale("How often changed", (i) => heat(f.churn[i] / maxChurn), [["--bad", "constantly"], ["--watch-fill", "often"], ["--c1", "sometimes"], ["--cx", "never"]]),
      language: cats("File type", f.lang, (v) => v),
      ...(f.cluster ? { topic: cats("Topic", f.cluster, (v) => repo.topics[v] || "not read by AI") } : {}),
      community: cats("Import group", f.community, (v) => "group " + (v + 1)),
      layer: cats("Layer", f.layer, layerName),
    };
  };

  /* Deterministic positions: circle packing for groups, projected embeddings for the meaning map. */
  const place = (repo, layout, sizeBy) => {
    const f = repo.files, n = f.path.length;
    const value = (i) => (sizeBy === "dep" ? 8 + f.dep[i] : sizeBy === "churn" ? 1 + f.churn[i] * 6 : Math.max(12, f.loc[i]));
    const radius = (i, k) => Math.sqrt(value(i)) * k;
    const pos = new Float32Array(n * 3), groups = [];
    if (layout === "meaning") {
      const k = 2.6 / Math.sqrt(d3.mean(d3.range(n), value));
      const members = new Map();
      for (let i = 0; i < n; i++) {
        const has = f.x[i] !== null;
        pos.set(has ? [40 + f.x[i] * (SIZE - 80), 40 + f.y[i] * (SIZE - 80), radius(i, k)] : [-999, -999, 0], i * 3);
        if (has) (members.get(f.cluster[i]) || members.set(f.cluster[i], []).get(f.cluster[i])).push(i);
      }
      for (const [g, ids] of members) groups.push({ g, ids, name: repo.topics[g], x: d3.median(ids, (i) => pos[i * 3]), y: d3.median(ids, (i) => pos[i * 3 + 1]), r: 0 });
    } else {
      const by = d3.group(d3.range(n), (i) => groupOf(repo, layout, i));
      const root = d3.hierarchy({ children: [...by].map(([g, ids]) => ({ g, ids, children: ids.map((i) => ({ i })) })) }).sum((d) => (d.i === undefined ? 0 : value(d.i))).sort((a, b) => b.value - a.value);
      d3.pack().size([SIZE, SIZE]).padding((d) => (d.depth === 0 ? 8 : 0.6))(root);
      for (const g of root.children) {
        groups.push({ g: g.data.g, ids: g.data.ids, name: groupName(repo, layout, g.data.g, g.data.ids), x: g.x, y: g.y, r: g.r });
        for (const leaf of g.children) pos.set([leaf.x, leaf.y, leaf.r], leaf.data.i * 3);
      }
    }
    groups.sort((a, b) => b.ids.length - a.ids.length);
    return { pos, groups };
  };

  CG.views.map = (arg) => {
    const repo = CG.state.repo, f = repo.files, n = f.path.length;
    const state = { layout: "module", color: "module", size: "loc", links: true, selected: null, blast: false, isolate: null, finding: null, hits: null };
    const [kind, ...restParts] = (arg || "").split(":");
    const rest = restParts.join(":");
    if (kind === "layout") state.layout = rest;
    if (kind === "loops") state.color = "loops";
    if (kind === "file" && f.path[Number(rest)]) state.selected = Number(rest);
    if (kind === "finding") state.finding = CG.findings(repo).all.find((x) => x.id === rest) || null;

    const shapes = layouts(repo);
    if (!shapes.some(([id]) => id === state.layout)) state.layout = "module";
    const colour = colourings(repo);
    let layout = place(repo, state.layout, state.size);
    let current = Float32Array.from(layout.pos), anim = 0;
    const canvas = h("canvas", { role: "img", "aria-label": "Map of all files. The Files page lists the same files as text." });
    const legend = h("details", { class: "overlay left small", open: !matchMedia("(max-width: 700px)").matches });
    const side = h("div", { class: "overlay right stack", hidden: true });
    const wrap = h("div", { class: "mapwrap" }, canvas, legend, side);
    const reading = h("p", { class: "how" });
    const view = { k: 1, x: 0, y: 0 };
    let W = 800, H = 600, fitted = false;

    const fit = () => { view.k = Math.min(W, H) / SIZE * 0.96; view.x = (W - SIZE * view.k) / 2; view.y = (H - SIZE * view.k) / 2; };

    const blastSet = (i) => {
      const depth = new Map([[i, 0]]);
      let frontier = [i];
      for (let d = 1; frontier.length; d++) {
        const next = [];
        for (const a of frontier) for (const [b] of repo.in[a]) if (!depth.has(b)) { depth.set(b, d); next.push(b); }
        frontier = next;
      }
      return depth;
    };

    const focus = () => {
      if (state.selected !== null) {
        if (state.blast) { const d = blastSet(state.selected); return { set: new Set(d.keys()), color: (i) => (d.get(i) === 0 ? "--ink" : d.get(i) === 1 ? "--bad" : d.get(i) === 2 ? "--watch-fill" : "--c3") }; }
        return { set: new Set([state.selected, ...repo.out[state.selected].map((e) => e[0]), ...repo.in[state.selected].map((e) => e[0])]) };
      }
      if (state.finding) {
        const set = new Set(state.finding.files);
        const loopModules = state.finding.loop?.level === "module" ? new Set(state.finding.loop.hops.map((x) => x.from)) : null;
        if (loopModules) for (let i = 0; i < n; i++) if (loopModules.has(repo.modules[f.mod[i]].id)) set.add(i);
        return { set };
      }
      if (state.hits) return { set: state.hits };
      if (state.isolate !== null) return { set: new Set(d3.range(n).filter((i) => colour[state.color].value(i) === state.isolate)) };
      return null;
    };

    const label = (ctx, text, x, y, tone, size) => {
      ctx.font = `600 ${size / view.k}px Inter, sans-serif`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.lineWidth = 4 / view.k; ctx.lineJoin = "round"; ctx.strokeStyle = tone("--panel"); ctx.strokeText(text, x, y); ctx.fillStyle = tone("--ink"); ctx.fillText(text, x, y);
    };

    const draw = () => {
      const ctx = canvas.getContext("2d"), ratio = window.devicePixelRatio || 1;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, W, H);
      ctx.translate(view.x, view.y);
      ctx.scale(view.k, view.k);
      const tokens = new Map(), tone = (name) => tokens.get(name) || tokens.set(name, css(name)).get(name);
      const grouped = state.layout !== "meaning";
      const lit = focus();
      if (grouped) for (const g of layout.groups) {
        ctx.beginPath(); ctx.arc(g.x, g.y, g.r + 2, 0, 7);
        ctx.fillStyle = tone("--soft"); ctx.globalAlpha = 0.55; ctx.fill(); ctx.globalAlpha = 1;
      }
      const line = (a, b, color, width, alpha, bend = 0.12, dashed = false) => {
        const mx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, my = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend;
        ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.quadraticCurveTo(mx, my, b[0], b[1]);
        ctx.strokeStyle = color; ctx.lineWidth = width / view.k; ctx.globalAlpha = alpha; ctx.setLineDash(dashed ? [6 / view.k, 4 / view.k] : []); ctx.stroke(); ctx.globalAlpha = 1; ctx.setLineDash([]);
        return [mx, my];
      };
      const arrow = (from, to, color, size) => {
        const a = Math.atan2(to[1] - from[1], to[0] - from[0]), len = size / view.k;
        ctx.beginPath(); ctx.moveTo(to[0], to[1]); ctx.lineTo(to[0] - len * Math.cos(a - 0.45), to[1] - len * Math.sin(a - 0.45)); ctx.lineTo(to[0] - len * Math.cos(a + 0.45), to[1] - len * Math.sin(a + 0.45)); ctx.fillStyle = color; ctx.fill();
      };
      if (grouped && state.links && state.layout === "module" && state.selected === null && !state.finding) {
        const by = new Map(layout.groups.map((g) => [g.g, g]));
        const strong = [...repo.medges].sort((a, b) => (b[3] > 0) - (a[3] > 0) || b[2] - a[2]).slice(0, 140);
        const max = Math.max(1, ...strong.map((e) => e[2]));
        for (const [a, b, w, bad] of strong) { const A = by.get(a), B = by.get(b); if (A && B) line([A.x, A.y], [B.x, B.y], tone(bad ? "--bad" : "--muted"), 0.6 + 5 * Math.sqrt(w / max), bad ? 0.6 : 0.16); }
      }
      for (let i = 0; i < n; i++) {
        const x = current[i * 3], y = current[i * 3 + 1], r = current[i * 3 + 2];
        if (r <= 0) continue;
        const on = !lit || lit.set.has(i);
        ctx.beginPath(); ctx.arc(x, y, Math.max(0.8, r * (on && lit ? 1.12 : 1)), 0, 7);
        ctx.fillStyle = tone(on && lit?.color ? lit.color(i) : colour[state.color].of(i));
        ctx.globalAlpha = on ? 0.92 : 0.08; ctx.fill();
      }
      ctx.globalAlpha = 1;
      const at = (i) => [current[i * 3], current[i * 3 + 1]];
      if (state.selected !== null) {
        const me = at(state.selected);
        for (const [j] of repo.out[state.selected]) { line(me, at(j), tone("--accent"), 1.4, 0.7); arrow(me, at(j), tone("--accent"), 7); }
        for (const [j] of repo.in[state.selected].slice(0, 300)) line(at(j), me, tone("--watch-fill"), 1.1, repo.in[state.selected].length > 60 ? 0.25 : 0.65);
        ctx.beginPath(); ctx.arc(me[0], me[1], current[state.selected * 3 + 2] + 4 / view.k, 0, 7); ctx.strokeStyle = tone("--ink"); ctx.lineWidth = 2.5 / view.k; ctx.stroke();
      }
      const loop = state.finding?.loop;
      if (loop) {
        const centre = (id) => {
          if (loop.level === "file") return at(repo.byPath.get(id));
          const ids = d3.range(n).filter((i) => repo.modules[f.mod[i]].id === id);
          return [d3.mean(ids, (i) => current[i * 3]), d3.mean(ids, (i) => current[i * 3 + 1])];
        };
        const points = loop.hops.map((x) => centre(x.from));
        loop.hops.forEach((x, k) => {
          const a = points[k], b = points[(k + 1) % points.length], cut = state.finding.id === `cycles:${x.from}>${x.to}`;
          const mid = line(a, b, tone(cut ? "--bad" : "--accent"), cut ? 4.5 : 3, 0.95, 0.2, cut);
          arrow(mid, b, tone(cut ? "--bad" : "--accent"), 14);
        });
        loop.hops.forEach((x, k) => label(ctx, loop.level === "module" ? CG.moduleById(x.from) : base(x.from), points[k][0], points[k][1], tone, 13));
      }
      if (state.finding?.pair) {
        const [a, b] = state.finding.pair;
        line(at(a), at(b), tone("--watch-fill"), 3, 1, 0.2, true);
        for (const i of [a, b]) label(ctx, base(f.path[i]), current[i * 3], current[i * 3 + 1], tone, 12);
      }
      if (!loop && !state.finding?.pair) {
        const placed = [];
        for (const g of layout.groups) {
          if (grouped && g.r * view.k < 22) continue;
          const size = clamp(grouped ? g.r * view.k / 6 : 12, 10, 14);
          const sx = g.x * view.k + view.x, sy = (grouped ? g.y - g.r * 0.72 : g.y) * view.k + view.y, w = CG.textWidth(g.name || "", size, 600);
          if (placed.some((q) => Math.abs(q[0] - sx) < (q[2] + w) / 2 + 4 && Math.abs(q[1] - sy) < size + 4)) continue;
          placed.push([sx, sy, w]);
          label(ctx, g.name || "", g.x, grouped ? g.y - g.r * 0.72 : g.y, tone, size);
        }
      }
      if (state.selected !== null) label(ctx, base(f.path[state.selected]), current[state.selected * 3], current[state.selected * 3 + 1] - current[state.selected * 3 + 2] - 12 / view.k, tone, 13);
    };

    const moveTo = (target) => {
      cancelAnimationFrame(anim);
      const from = Float32Array.from(current), start = performance.now(), still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      const step = (now) => {
        const t = still ? 1 : Math.min(1, (now - start) / 750), e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
        for (let k = 0; k < current.length; k++) {
          const a = from[k] <= -900 ? target[k] : from[k];
          current[k] = target[k] <= -900 ? target[k] : a + (target[k] - a) * e;
        }
        draw();
        if (t < 1) anim = requestAnimationFrame(step);
      };
      anim = requestAnimationFrame(step);
      /* a hidden tab stops animation frames: still end in the right place */
      setTimeout(() => { if (layout.pos === target) { current.set(target); draw(); } }, 900);
    };

    /* The key: what position, size, lines and colours mean right now. */
    const drawLegend = () => {
      const c = colour[state.color];
      const sizeText = { loc: "more lines of code", dep: "more files depend on it", churn: "changed more often" }[state.size];
      const lines = [["●", `One dot is one file. Bigger: ${sizeText}.`]];
      if (state.layout === "module" && state.links) lines.push(["―", "Grey line: imports between two folders."], ...(repo.medges.some((e) => e[3]) ? [["―", "Red line: some of these imports break a rule.", "var(--bad)"]] : []));
      legend.replaceChildren(h("summary", {}, h("b", {}, "Key")), h("div", { class: "stack tight", style: "margin-top:8px" },
        lines.map(([mark, text, color]) => h("span", { class: "keyline" }, h("i", { style: color ? `color:${color}` : null }, mark), text)),
        h("b", { style: "margin-top:6px" }, `Colour: ${c.label.toLowerCase()}`),
        c.legend.map(([value, text, token, count]) => h("button", { class: "row nowrap keyline", "aria-pressed": String(state.isolate === value), style: `opacity:${state.isolate === null || state.isolate === value ? 1 : 0.4}`, onclick: () => { state.isolate = state.isolate === value ? null : value; drawLegend(); draw(); } },
          h("span", { class: "dot", style: `background:var(${token})` }), h("span", { class: "ellipsis" }, text), count ? h("span", { class: "muted num" }, fmt(count)) : null)),
        h("span", { class: "muted" }, "Click a colour to show only those files.")));
      reading.textContent = `${shapes.find(([id]) => id === state.layout)[2]} Hover a dot to see what it is, click it to see its imports. Drag to move, scroll to zoom.`;
    };

    const close = () => h("button", { class: "chip", "aria-label": "Close", onclick: () => { state.selected = null; state.blast = false; state.finding = null; drawSide(); draw(); } }, "✕");
    const drawSide = () => {
      const i = state.selected;
      if (i !== null) {
        const d = state.blast ? blastSet(i) : null;
        const count = (level) => fmt([...d.values()].filter((x) => x === level).length);
        const flags = CG.flags(i);
        side.replaceChildren(h("div", { class: "row between nowrap" }, h("b", { class: "wrap" }, base(f.path[i])), close()),
          h("p", { class: "small muted" }, `in ${CG.moduleName(i)}`),
          CG.facts([["It imports", repo.out[i].length], ["Imported by", repo.in[i].length], ["Could affect", f.dep[i]]]),
          d ? h("p", { class: "small" }, `Red: ${count(1)} files import it directly. Amber: ${count(2)} are one step further. Yellow: the rest that could be affected.`) : h("p", { class: "small muted" }, "Blue lines go to files it imports. Amber lines come from files that import it."),
          h("button", { class: "chip", "aria-pressed": String(state.blast), onclick: () => { state.blast = !state.blast; drawSide(); draw(); } }, "Show everything a change could affect"),
          flags.length ? h("div", { class: "row" }, flags.map((x) => h("span", { class: "chip " + x.kind }, x.text))) : null,
          h("a", { class: "btn sm", href: CG.fileHref(i) }, "Open this file →"));
      } else if (state.finding) {
        const x = state.finding;
        side.replaceChildren(h("div", { class: "row between nowrap" }, h("span", { class: "chip " + x.crit.status }, x.crit.title), close()),
          h("b", { class: "wrap" }, x.title), h("p", { class: "small" }, x.why),
          x.loop ? h("p", { class: "small muted" }, "Arrows follow the imports around the circle. The dashed red one is the import to remove.") : x.pair ? h("p", { class: "small muted" }, "The dashed line joins the two files this is about.") : h("p", { class: "small muted" }, "The files this is about are highlighted."),
          h("a", { class: "btn sm", href: CG.href("fix", x.id) }, "How to fix it →"));
      }
      side.hidden = i === null && !state.finding;
    };

    const pick = (mx, my) => {
      const x = (mx - view.x) / view.k, y = (my - view.y) / view.k;
      let best = null, dist = Infinity;
      for (let i = 0; i < n; i++) {
        const dx = current[i * 3] - x, dy = current[i * 3 + 1] - y, d = Math.hypot(dx, dy) - current[i * 3 + 2];
        if (current[i * 3 + 2] > 0 && d < dist) { dist = d; best = i; }
      }
      return dist * view.k < 6 ? best : null;
    };
    const pickGroup = (mx, my) => {
      if (state.layout === "meaning") return null;
      const x = (mx - view.x) / view.k, y = (my - view.y) / view.k;
      return layout.groups.find((g) => Math.hypot(g.x - x, g.y - y) <= g.r) || null;
    };
    const describe = (mx, my) => {
      const i = pick(mx, my);
      if (i !== null) return { key: "f" + i, card: () => CG.fileCard(i, { hint: "Click to see its imports" }) };
      const g = pickGroup(mx, my);
      if (!g) return null;
      return { key: "g" + g.g, card: () => (state.layout === "module" ? CG.moduleCard(repo.modules[g.g], { hint: "" }) : { title: g.name, text: [plural(g.ids.length, "file")] }) };
    };

    let drag = null, hovered = null;
    canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false }; canvas.setPointerCapture(e.pointerId); CG.card.hide(); hovered = null; });
    canvas.addEventListener("pointermove", (e) => {
      const box = canvas.getBoundingClientRect(), mx = e.clientX - box.left, my = e.clientY - box.top;
      if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
        if (drag.moved) { view.x = drag.vx + dx; view.y = drag.vy + dy; draw(); }
        return;
      }
      const found = describe(mx, my);
      canvas.style.cursor = found?.key[0] === "f" ? "pointer" : "grab";
      if (!found) { CG.card.hide(); hovered = null; return; }
      if (hovered !== found.key) { hovered = found.key; CG.card.show(canvas, found.card(), e.clientX, e.clientY); } else CG.card.move(canvas, e.clientX, e.clientY);
    });
    canvas.addEventListener("pointerup", (e) => {
      const box = canvas.getBoundingClientRect();
      if (drag && !drag.moved) { state.selected = pick(e.clientX - box.left, e.clientY - box.top); state.blast = false; state.finding = null; drawSide(); draw(); }
      drag = null;
    });
    canvas.addEventListener("pointerleave", () => { CG.card.hide(); hovered = null; });
    canvas.addEventListener("dblclick", () => { if (state.selected !== null) CG.openFile(state.selected); });
    const zoom = (factor, mx = W / 2, my = H / 2) => {
      const k = clamp(view.k * factor, 0.2, 30);
      view.x = mx - ((mx - view.x) / view.k) * k; view.y = my - ((my - view.y) / view.k) * k; view.k = k; draw();
    };
    canvas.addEventListener("wheel", (e) => { e.preventDefault(); const box = canvas.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * 0.0016), e.clientX - box.left, e.clientY - box.top); }, { passive: false });

    const relayout = () => { layout = place(repo, state.layout, state.size); drawLegend(); moveTo(layout.pos); };
    const search = h("input", { type: "search", placeholder: "Highlight files by name…", "aria-label": "Highlight files by name" });
    search.addEventListener("input", () => { const q = search.value.trim().toLowerCase(); state.hits = q ? new Set(d3.range(n).filter((i) => f.path[i].toLowerCase().includes(q))) : null; state.selected = null; state.finding = null; drawSide(); draw(); });
    search.addEventListener("keydown", (e) => { if (e.key === "Enter" && state.hits?.size) { state.selected = [...state.hits].sort((a, b) => f.rank[b] - f.rank[a])[0]; state.hits = null; drawSide(); draw(); } });
    const pickColor = h("select", { class: "pick", "aria-label": "Colour by" }, Object.entries(colour).map(([id, c]) => h("option", { value: id }, "Colour: " + c.label)));
    pickColor.value = state.color;
    pickColor.addEventListener("change", () => { state.color = pickColor.value; state.isolate = null; drawLegend(); draw(); });
    const pickSize = h("select", { class: "pick", "aria-label": "Dot size" }, [["loc", "Size: lines"], ["dep", "Size: files affected"], ["churn", "Size: changes"]].map(([v, t]) => h("option", { value: v }, t)));
    pickSize.addEventListener("change", () => { state.size = pickSize.value; relayout(); });
    const links = h("button", { class: "chip", "aria-pressed": "true", onclick: () => { state.links = !state.links; links.setAttribute("aria-pressed", String(state.links)); drawLegend(); draw(); } }, "Folder links");
    const toolbar = h("div", { class: "row between" },
      h("div", { class: "row" }, h("span", { class: "small muted" }, "Group by"), CG.segment(shapes, state.layout, (id) => { state.layout = id; links.hidden = id !== "module"; relayout(); })),
      h("div", { class: "row" }, h("div", { class: "field" }, search), pickColor, pickSize, links,
        h("button", { class: "chip", "aria-label": "Zoom in", onclick: () => zoom(1.4) }, "+"), h("button", { class: "chip", "aria-label": "Zoom out", onclick: () => zoom(0.7) }, "−"), h("button", { class: "chip", onclick: () => { fit(); draw(); } }, "Fit")));
    links.hidden = state.layout !== "module";

    const root = h("div", { class: "view mapview" }, CG.intro("Map of the code", "The whole repository in one picture: which parts exist, how large they are and how they connect."), toolbar, reading, wrap);
    root.onMount = () => {
      const resize = () => {
        const box = wrap.getBoundingClientRect(), ratio = window.devicePixelRatio || 1;
        if (!box.width) return;
        W = box.width; H = box.height; canvas.width = W * ratio; canvas.height = H * ratio;
        if (!fitted) { fit(); fitted = true; }
        draw();
      };
      const observer = new ResizeObserver(resize); observer.observe(wrap);
      const unwatch = CG.onTheme(draw);
      root.onUnmount = () => { observer.disconnect(); unwatch(); cancelAnimationFrame(anim); CG.card.hide(); };
      drawLegend(); drawSide(); resize();
      /* entrance: dots fly out from their group centres */
      for (const g of layout.groups) for (const i of g.ids) if (current[i * 3] > -900) current.set([g.x, g.y, current[i * 3 + 2]], i * 3);
      moveTo(layout.pos);
    };
    return root;
  };
})();
