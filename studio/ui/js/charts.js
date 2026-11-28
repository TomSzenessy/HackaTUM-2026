/* Diagrams. Each one names what a mark is and shows a hover card; no label is ever cut in the middle. */
(() => {
  const arrowHead = (x, y, angle, color) => s("path", { d: `M${x + 9 * Math.cos(angle)},${y + 9 * Math.sin(angle)} L${x + 6 * Math.cos(angle + 2.4)},${y + 6 * Math.sin(angle + 2.4)} L${x + 6 * Math.cos(angle - 2.4)},${y + 6 * Math.sin(angle - 2.4)} Z`, style: `fill:${color}` });
  const fitName = (name, room, size, weight) => CG.textWidth(name, size, weight) <= room ? name : null;

  /* A circle of imports drawn as a ring: each arrow is an import, the dashed red one is the suggested cut. */
  CG.loopRing = (hops, level, cutFrom, cutTo, onpick) => CG.responsive((width) => {
    const repo = CG.state.repo, n = hops.length;
    const W = Math.min(660, width), name = (id) => (level === "module" ? CG.moduleById(id) : base(id));
    const column = n === 2 && W < 460;
    const H = column ? 300 : n === 2 ? 190 : n > 3 ? Math.max(340, n * 52) : 280, cx = W / 2, cy = H / 2;
    const boxes = hops.map((x) => Math.min(W * (n === 2 ? 0.46 : 0.34), CG.textWidth(name(x.from), 12, 600) + 28));
    const rx = Math.max(60, cx - Math.max(...boxes) / 2 - 8), ry = H / 2 - 40;
    const at = (k) => {
      if (column) return [cx, k ? H - 36 : 36];
      if (n === 2) return [cx + (k ? 1 : -1) * rx * 0.9, cy];
      const a = -Math.PI / 2 + (2 * Math.PI * k) / n; return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
    };
    const named = hops.findIndex((x) => x.from === cutFrom && x.to === cutTo);
    const cut = named >= 0 ? named : hops.reduce((best, x, k) => (x.n < hops[best].n ? k : best), 0);
    const edges = hops.map((hop, k) => {
      const [x1, y1] = at(k), [x2, y2] = at((k + 1) % n);
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, bend = n === 2 ? (column ? 90 : 74) : 20;
      const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy) || 1;
      const qx = mx + (dy / len) * bend, qy = my - (dx / len) * bend;
      /* start and stop where the line leaves the name boxes */
      const leave = (px, py, w) => { const vx = qx - px, vy = qy - py, t = Math.min(0.9, Math.min((w / 2 + 4) / Math.abs(vx || 1e-9), 21 / Math.abs(vy || 1e-9))); return [px + vx * t, py + vy * t]; };
      const [sx, sy] = leave(x1, y1, boxes[k]), [ex, ey] = leave(x2, y2, boxes[(k + 1) % n]);
      const color = k === cut ? "var(--bad)" : "var(--accent)";
      const text = level === "module" ? `${plural(hop.n, "import")}${k === cut ? " · remove" : ""}` : k === cut ? `remove line ${hop.line}` : `line ${hop.line}`;
      const g = s("g", { class: "clickable", "aria-label": `${name(hop.from)} imports ${name(hop.to)}`, onclick: () => onpick?.(k) },
        s("path", { d: `M${sx},${sy} Q${qx},${qy} ${ex},${ey}`, fill: "none", stroke: "transparent", "stroke-width": 18 }),
        s("path", { class: "flowline", d: `M${sx},${sy} Q${qx},${qy} ${ex},${ey}`, fill: "none", "stroke-width": k === cut ? 3 : 2, style: `stroke:${color}` }),
        arrowHead(ex, ey, Math.atan2(ey - qy, ex - qx), color),
        s("text", { class: "halo", x: (mx + qx) / 2, y: (my + qy) / 2 + 4, "text-anchor": "middle", "font-size": 11, "font-weight": 600, style: `fill:${color}` }, text));
      return CG.hover(g, () => ({ title: `${name(hop.from)} imports ${name(hop.to)}`, sub: `${repo.files.path[hop.file]}, line ${hop.line}`, text: [hop.code, k === cut ? "This is the cheapest import to remove: without it the circle is broken." : null], hint: "Click to show the line" }));
    });
    const nodes = hops.map((hop, k) => {
      const [x, y] = at(k), w = boxes[k];
      const text = fitName(name(hop.from), w - 16, 12, 600);
      const g = s("g", { class: level === "file" ? "clickable" : "", "aria-label": name(hop.from), onclick: level === "file" ? () => CG.openFile(repo.byPath.get(hop.from)) : null },
        s("rect", { x: x - w / 2, y: y - 17, width: w, height: 34, rx: 17, style: "fill:var(--panel);stroke:var(--ink);stroke-width:1.5" }),
        text ? s("text", { x, y: y + 4, "text-anchor": "middle", "font-size": 12, "font-weight": 600 }, text) : null);
      return CG.hover(g, () => (level === "file" ? CG.fileCard(repo.byPath.get(hop.from)) : CG.moduleCard(repo.modules.find((m) => m.id === hop.from), { hint: "" })));
    });
    return s("svg", { width: W, height: H, style: "display:block;margin:0 auto" }, edges, nodes);
  });
  /* The ring, one sentence that walks around it, and the import line behind the chosen arrow. */
  CG.loopStory = (hops, level, cutFrom, cutTo) => {
    const repo = CG.state.repo, name = (id) => (level === "module" ? CG.moduleById(id) : base(id));
    const proof = h("div", { class: "stack" });
    const show = (k) => {
      const x = hops[k];
      CG.replace(proof, h("div", { class: "row small" }, h("b", {}, `${name(x.from)} → ${name(x.to)}`), h("span", { class: "muted" }, level === "module" ? `${plural(x.n, "import")}, for example:` : "through this line:")),
        CG.code({ file: repo.files.path[x.file], from: x.line, marks: [[x.line, x.line]], lines: [x.code] }));
    };
    const cut = hops.findIndex((x) => x.from === cutFrom && x.to === cutTo);
    show(cut >= 0 ? cut : hops.reduce((best, x, k) => (x.n < hops[best].n ? k : best), 0));
    return h("div", { class: "stack" }, CG.loopRing(hops, level, cutFrom, cutTo, show),
      CG.legend([["var(--accent)", "A → B: A imports B"], ["var(--bad)", "import to remove"]]), proof);
  };

  /* Columns: how many methods or files fall into each range; red columns are over the limit. */
  /* every chart below gets an explicit empty state: d3 and Math.max misbehave on [] (#71) */
  CG.histogram = (bins, limit, what, measure) => !bins?.counts?.length ? CG.empty(`No ${what} to count.`) : CG.responsive((W) => {
    const n = bins.counts.length, bw = W / n, H = 190, max = Math.max(1, ...bins.counts);
    const range = (k) => (bins.edges[k + 1] === undefined ? `${bins.edges[k]}+` : bins.edges[k + 1] - 1 === bins.edges[k] ? `${bins.edges[k]}` : `${bins.edges[k]}–${bins.edges[k + 1] - 1}`);
    return s("svg", { width: W, height: H + 40 }, bins.counts.map((c, k) => {
      const over = bins.edges[k] > limit, height = c ? Math.max(3, (H - 22) * Math.sqrt(c / max)) : 0;
      const g = s("g", {}, s("rect", { x: k * bw, y: 0, width: bw, height: H, style: "fill:transparent" }),
        s("rect", { x: k * bw + 3, y: H - height, width: Math.max(2, bw - 6), height, rx: 5, style: `fill:${over ? "var(--bad)" : "var(--accent)"}` }),
        s("text", { x: k * bw + bw / 2, y: H - height - 6, "text-anchor": "middle", "font-size": 11, "font-weight": 600 }, short(c)),
        CG.textWidth(range(k), 11) < bw ? s("text", { class: "muted-t", x: k * bw + bw / 2, y: H + 16, "text-anchor": "middle", "font-size": 11 }, range(k)) : null);
      return CG.hover(g, () => ({ title: `${fmt(c)} ${what}`, text: [`${measure}: ${range(k)}.`, over ? `Over the limit of ${limit}.` : `Within the limit of ${limit}.`] }));
    }), s("text", { class: "muted-t", x: W / 2, y: H + 36, "text-anchor": "middle", "font-size": 11 }, `${measure} →`));
  });

  /* Modules as rectangles: area is lines of code, colour is a share from 0 to 100. */
  CG.treemap = (rows, value, text) => !rows?.length ? CG.empty("No module is large enough to show here.") : CG.responsive((W) => {
    const H = W < 560 ? 360 : 420;
    const root = d3.hierarchy({ children: rows }).sum((d) => d.loc || 0).sort((a, b) => b.value - a.value);
    d3.treemap().size([W, H]).paddingInner(3).round(true)(root);
    return s("svg", { width: W, height: H }, root.leaves().map((leaf) => {
      const m = leaf.data, v = value(m), w = leaf.x1 - leaf.x0, ht = leaf.y1 - leaf.y0;
      const color = v === null || v === undefined ? "var(--cx)" : `color-mix(in srgb, var(--good) ${v}%, var(--bad))`;
      const name = ht > 24 ? fitName(m.name, w - 16, 12, 600) : null;
      const note = name && ht > 40 && CG.textWidth(text(m), 11) <= w - 16 ? text(m) : null;
      if (w <= 0 || ht <= 0) return null;
      const g = s("g", { class: "clickable", "aria-label": m.name, onclick: () => CG.go("files", "module:" + m.id) },
        s("rect", { x: leaf.x0, y: leaf.y0, width: w, height: ht, rx: 6, style: `fill:${color};opacity:.85` }),
        name ? s("text", { x: leaf.x0 + 8, y: leaf.y0 + 17, "font-size": 12, "font-weight": 600, style: "fill:#fff" }, name) : null,
        note ? s("text", { x: leaf.x0 + 8, y: leaf.y0 + 32, "font-size": 11, style: "fill:#fff;opacity:.92" }, note) : null);
      return CG.hover(g, () => CG.moduleCard(m));
    }));
  });

  /* One dot per changed file: further right = changed more often, higher = harder to read. */
  CG.riskChart = (ids) => {
    const repo = CG.state.repo, f = repo.files, limit = repo.meta.options.cognitiveLimit, hot = repo.meta.options.hotChurn;
    const risky = (i) => f.churn[i] >= hot && f.cog[i] > limit;
    const priorities = ids.filter(risky).sort((a, b) => f.churn[b] * f.cog[b] - f.churn[a] * f.cog[a]);
    const chart = CG.responsive((W) => {
      const H = W < 560 ? 320 : 400, left = 44, bottom = 36, top = 8;
      const maxX = Math.max(hot * 2, d3.max(ids, (i) => f.churn[i]) || 1), maxY = 1.25 * Math.max(limit * 2, d3.max(ids, (i) => f.cog[i]) || 1);
      const x = d3.scaleSqrt([0, maxX], [left, W - 10]), y = d3.scaleSqrt([0, maxY], [H - bottom, top]);
      const corner = (text, cx, cy, anchor, strong) => s("text", { class: strong ? "" : "muted-t", x: cx, y: cy, "text-anchor": anchor, "font-size": 11, "font-weight": 600, style: strong ? "fill:var(--bad)" : "" }, text);
      /* two corner names share a line only when both fit; the red corner always keeps its name */
      const both = (a, b) => CG.textWidth(a, 11, 600) + CG.textWidth(b, 11, 600) + 40 < W - left;
      const placed = [];
      const names = priorities.slice(0, 8).map((i) => {
        const text = base(f.path[i]), w = CG.textWidth(text, 11, 600), px = x(f.churn[i]), py = y(f.cog[i]);
        const lx = px + w + 12 > W ? px - w - 9 : px + 9;
        if (lx < left || lx + w > W - 4 || py < top + 30 || py > H - bottom - 23) return null;
        if (placed.some((q) => lx < q[0] + q[2] && lx + w > q[0] && Math.abs(py - q[1]) < 14)) return null;
        placed.push([lx, py, w]);
        return s("text", { class: "halo", x: lx, y: py + 4, "font-size": 11, "font-weight": 600, style: "pointer-events:none" }, text);
      });
      return s("svg", { width: W, height: H },
        s("rect", { x: x(hot), y: top, width: W - 10 - x(hot), height: y(limit) - top, rx: 8, style: "fill:var(--bad-soft)" }),
        s("line", { x1: x(hot), x2: x(hot), y1: top, y2: H - bottom, style: "stroke:var(--line)", "stroke-dasharray": "4 4" }),
        s("line", { x1: left, x2: W - 10, y1: y(limit), y2: y(limit), style: "stroke:var(--line)", "stroke-dasharray": "4 4" }),
        x.ticks(W < 560 ? 5 : 8).map((t) => s("text", { class: "muted-t", x: x(t), y: H - bottom + 14, "text-anchor": "middle", "font-size": 10 }, t)),
        y.ticks(6).map((t) => s("text", { class: "muted-t", x: left - 6, y: y(t) + 3, "text-anchor": "end", "font-size": 10 }, t)),
        s("text", { class: "muted-t", x: (W + left) / 2, y: H - 4, "text-anchor": "middle", "font-size": 11 }, "how often the file was changed →"),
        s("text", { class: "muted-t", x: 11, y: (H - bottom) / 2, "text-anchor": "middle", "font-size": 11, transform: `rotate(-90 11 ${(H - bottom) / 2})` }, "how hard its hardest method is →"),
        ids.map((i) => {
          const bad = risky(i);
          /* Thousands of dots must not become thousands of Tab stops: they stay clickable and focusable by
             script, while the keyboard path is the "Files to inspect first" list below the chart. */
          const dot = CG.hover(s("circle", { class: "clickable", "aria-label": f.path[i], cx: x(f.churn[i]), cy: y(f.cog[i]), r: bad ? 5.5 : 3, style: `fill:${bad ? "var(--bad)" : "var(--accent)"};opacity:${bad ? 0.9 : 0.4}`, onclick: () => CG.openFile(i) }),
            () => CG.fileCard(i, { rows: [["Changed", `${fmt(f.churn[i])} times ${repo.window.phrase}`], ["Hardest method", `scores ${f.cog[i]} (limit ${limit})`], ["Meaning", bad ? "hard to read and changed often: simplify first" : f.cog[i] > limit ? "hard to read but rarely changed" : f.churn[i] >= hot ? "changed often but easy to read" : "calm and readable"]] }));
          dot.setAttribute("tabindex", "-1");
          return dot;
        }),
        corner("hard and busy: fix first", W - 18, top + 16, "end", true), both("hard, rarely changed", "hard and busy: fix first") ? corner("hard, rarely changed", left + 8, top + 16, "start") : null,
        corner("easy, changed often", W - 18, H - bottom - 8, "end"), both("easy and calm", "easy, changed often") ? corner("easy and calm", left + 8, H - bottom - 8, "start") : null, names);
    });
    return [
      h("p", { class: "small muted" }, `Each dot is one file. The chart compares how often it changed ${repo.window.phrase} with how hard its hardest method is to follow. The shaded area starts at ${plural(hot, "change")} and a difficulty score above ${fmt(limit)}.`),
      chart,
      priorities.length ? h("div", { class: "stack tight" },
        h("h3", {}, "Files to inspect first"),
        priorities.slice(0, 5).map((i) => h("div", { class: "row between" },
          h("a", { class: "wrap", href: CG.fileHref(i) }, f.path[i]),
          h("span", { class: "small muted" }, `${plural(f.churn[i], "change")} · difficulty ${fmt(f.cog[i])}`))))
        : CG.empty("No file meets both thresholds in this time window."),
    ];
  };

  /* Forbidden directions between two sets of names: the width is the number of imports. */
  CG.flowDiagram = (flows, onpick) => !flows?.length ? CG.empty("No import breaks an architecture rule.") : CG.responsive((width) => {
    const left = [...new Set(flows.map((f) => f.from))], right = [...new Set(flows.map((f) => f.to))];
    const W = Math.min(820, width), bw = Math.min(220, W * 0.34), row = 42, H = Math.max(left.length, right.length) * row + 34;
    const yl = (k) => 38 + k * row + (H - 34 - left.length * row) / 2, yr = (k) => 38 + k * row + (H - 34 - right.length * row) / 2;
    const max = Math.max(1, ...flows.map((f) => f.n));
    const box = (x, y, name) => {
      const text = fitName(name, bw - 12, 12, 600);
      return CG.hover(s("g", { "aria-label": name },
        s("rect", { x, y: y - 15, width: bw, height: 30, rx: 9, style: "fill:var(--soft)" }),
        text ? s("text", { x: x + bw / 2, y: y + 4, "text-anchor": "middle", "font-size": 12, "font-weight": 600 }, text) : null),
      () => ({ title: name, text: ["This module is part of the architecture rule."], hint: "Select a connecting line to inspect the imports." }));
    };
    return s("svg", { width: W, height: H, style: "display:block;margin:0 auto" },
      flows.map((f) => {
        const a = yl(left.indexOf(f.from)), b = yr(right.indexOf(f.to)), x1 = bw + 4, x2 = W - bw - 4, mid = (x1 + x2) / 2;
        return CG.hover(s("g", { class: "clickable", "aria-label": `${f.from} → ${f.to}`, onclick: () => onpick(f) }, s("path", { d: `M${x1},${a} C${mid},${a} ${mid},${b} ${x2},${b}`, fill: "none", "stroke-width": 3 + 11 * Math.sqrt(f.n / max), style: `stroke:${f.declared ? "var(--bad)" : "var(--watch-fill)"};opacity:.6` })),
          () => ({ title: `${f.from} → ${f.to}`, text: [f.message], rows: [["Imports that break it", fmt(f.n)], ["Rule from", f.declared ? "the repository itself" : "a common layering convention"]], hint: "Click to list them" }));
      }),
      left.map((t, k) => box(0, yl(k), t)), right.map((t, k) => box(W - bw, yr(k), t)),
      s("text", { class: "muted-t", x: bw / 2, y: 12, "text-anchor": "middle", "font-size": 10 }, "THIS PART"), s("text", { class: "muted-t", x: W - bw / 2, y: 12, "text-anchor": "middle", "font-size": 10 }, "SHOULD NOT USE"));
  });
})();
