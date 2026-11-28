/* The map: every file as a dot. Switch how they are grouped and coloured; dots travel to their new place. */
(() => {
  const SIZE = 1000;
  /* zones used by this repository's modules, in Frontend → API → Logic → Data order (#41) */
  const zonesIn = (repo) => (repo.zones ? [...new Set(repo.modules.map((m) => m.zone))].sort((a, b) => a - b) : []);
  const layouts = (repo) => [...(zonesIn(repo).length >= 2 ? [["zone", "Zones"]] : []), ["module", "Modules"], ["community", "Import communities"], ...(repo.files.cluster ? [["topic", "Topics"], ["meaning", "Meaning map"]] : []), ...(repo.files.layer.some((l) => l !== "unknown") ? [["layer", "Layers"]] : [])];

  const groupOf = (repo, layout, i) => {
    const f = repo.files;
    return layout === "module" ? f.mod[i] : layout === "community" ? f.community[i] : layout === "topic" ? f.cluster[i] : f.layer[i];
  };
  const groupName = (repo, layout, g, members) => {
    if (layout === "module") return repo.modules[g].name;
    if (layout === "topic") return g < 0 ? "not embedded" : repo.topics[g];
    if (layout === "layer") return g;
    const count = new Map();
    for (const i of members) count.set(repo.files.mod[i], (count.get(repo.files.mod[i]) || 0) + 1);
    const [m, n] = [...count].sort((a, b) => b[1] - a[1])[0];
    return `${repo.modules[m].name} ${Math.round((100 * n) / members.length)}%`;
  };

  const heat = (v) => (v <= 0 ? "--cx" : v < 0.34 ? "--c1" : v < 0.67 ? "--watch-fill" : "--bad");
  const colourings = (repo) => {
    const f = repo.files, p = repo.meta.options;
    const cats = (values, label, legendName) => {
      const colors = CG.colors(values);
      return { label, of: (i) => colors.of(values[i]), legend: colors.ordered.map(([v, n]) => [v, legendName(v), colors.of(v), n]), value: (i) => values[i] };
    };
    const scale = (label, level, legend) => ({ label, of: (i) => level(i), legend: legend.map(([token, text]) => [token, text, token]), value: (i) => level(i) });
    const maxChurn = d3.quantile(f.churn.filter((c) => c > 0).sort(d3.ascending), 0.95) || 1;
    return {
      module: cats(f.mod, "Module", (v) => repo.modules[v].name),
      language: cats(f.lang, "File type", (v) => v),
      layer: cats(f.layer, "Layer", (v) => v),
      ...(f.cluster ? { topic: cats(f.cluster, "Topic", (v) => repo.topics[v]) } : {}),
      community: cats(f.community, "Import community", (v) => "community " + (v + 1)),
      risk: scale("Risk", (i) => (f.churn[i] >= p.hotChurn && f.cog[i] > p.cognitiveLimit ? "--bad" : f.cog[i] > p.cognitiveLimit ? "--watch-fill" : "--cx"), [["--bad", "complex and busy"], ["--watch-fill", "complex"], ["--cx", "fine"]]),
      churn: scale("Changes", (i) => heat(f.churn[i] / maxChurn), [["--bad", "changes constantly"], ["--watch-fill", "often"], ["--c1", "sometimes"], ["--cx", "never"]]),
      tests: scale("Tests", (i) => (!f.testable[i] ? "--cx" : f.test[i] ? "--good" : "--bad"), [["--good", "a test uses it"], ["--bad", "no test"], ["--cx", "nothing to test"]]),
      docs: scale("Docs", (i) => (!(f.declares ?? f.testable)[i] ? "--cx" : f.doc[i] ? "--good" : "--bad"), [["--good", "has a describing comment"], ["--bad", "no description"], ["--cx", "nothing to describe"]]),
      loops: scale("Loops", (i) => (f.cycle[i] === 1 ? "--bad" : f.cycle[i] ? "--watch-fill" : "--cx"), [["--bad", "in the biggest loop"], ["--watch-fill", "in a smaller loop"], ["--cx", "no loop"]]),
    };
  };

  /* Deterministic positions: circle packing for groups, projected embeddings for the meaning map. */
  const place = (repo, layout, sizeBy) => {
    const f = repo.files, n = f.path.length;
    const value = (i) => (sizeBy === "dep" ? 8 + f.dep[i] : sizeBy === "churn" ? 1 + f.churn[i] * 6 : Math.max(12, f.loc[i]));
    const radius = (i, k) => Math.sqrt(value(i)) * k;
    const pos = new Float32Array(n * 3), groups = [], subgroups = [];
    if (layout === "meaning") {
      const embedded = [];
      for (let i = 0; i < n; i++) if (f.x[i] !== null) embedded.push(i);
      const m = embedded.length;
      const sx = embedded.map((i) => f.x[i]).sort(d3.ascending);
      const sy = embedded.map((i) => f.y[i]).sort(d3.ascending);
      const x0 = d3.quantile(sx, 0.02) ?? 0, x1 = d3.quantile(sx, 0.98) ?? 1;
      const y0 = d3.quantile(sy, 0.02) ?? 0, y1 = d3.quantile(sy, 0.98) ?? 1;
      const span = SIZE - 160;
      const norm = (v, a, b) => clamp((v - a) / Math.max(1e-6, b - a), -0.06, 1.06);
      /* Standardize bubble scale to point density, sized relative to median so one giant file never shrinks the rest to specks. */
      const spacing = span / Math.sqrt(Math.max(1, m));
      const baseR = clamp(spacing * 0.22, 3.0, 20);
      const roots = embedded.map((i) => Math.sqrt(value(i))).sort(d3.ascending);
      const med = Math.max(1e-6, d3.quantile(roots, 0.5) ?? 1);
      const targets = new Float32Array(n * 2);
      const members = new Map();
      for (let i = 0; i < n; i++) {
        if (f.x[i] === null) { pos.set([-999, -999, 0], i * 3); continue; }
        const px = 80 + norm(f.x[i], x0, x1) * span;
        const py = 80 + norm(f.y[i], y0, y1) * span;
        const r = baseR * clamp(Math.sqrt(value(i)) / med, 0.48, 2.35);
        pos.set([px, py, r], i * 3);
        targets[i * 2] = px; targets[i * 2 + 1] = py;
        (members.get(f.cluster[i]) || members.set(f.cluster[i], []).get(f.cluster[i])).push(i);
      }
      /* Gentle deterministic overlap relaxation so bubbles stay readable while preserving semantic distances. */
      if (m > 1 && m <= 1500) {
        const pad = Math.max(2, baseR * 0.18);
        for (let iter = 0; iter < 10; iter++) {
          for (let a = 0; a < m; a++) {
            const ia = embedded[a], ax = pos[ia * 3], ay = pos[ia * 3 + 1], ra = pos[ia * 3 + 2];
            for (let b = a + 1; b < m; b++) {
              const ib = embedded[b];
              let dx = pos[ib * 3] - ax, dy = pos[ib * 3 + 1] - ay;
              const minD = ra + pos[ib * 3 + 2] + pad;
              const d2 = dx * dx + dy * dy;
              if (d2 >= minD * minD) continue;
              const d = Math.sqrt(d2) || 0.01;
              if (d2 < 1e-4) { dx = Math.cos(a * 2.39996); dy = Math.sin(a * 2.39996); }
              const push = (minD - d) * 0.5;
              const ux = (dx / d) * push, uy = (dy / d) * push;
              pos[ia * 3] -= ux; pos[ia * 3 + 1] -= uy;
              pos[ib * 3] += ux; pos[ib * 3 + 1] += uy;
            }
          }
          for (let a = 0; a < m; a++) {
            const i = embedded[a];
            pos[i * 3] += (targets[i * 2] - pos[i * 3]) * 0.12;
            pos[i * 3 + 1] += (targets[i * 2 + 1] - pos[i * 3 + 1]) * 0.12;
          }
        }
      }
      for (const [g, ids] of members) {
        const gx = d3.median(ids, (i) => pos[i * 3]);
        const gy = d3.median(ids, (i) => pos[i * 3 + 1]);
        const dists = ids.map((i) => Math.hypot(pos[i * 3] - gx, pos[i * 3 + 1] - gy) + pos[i * 3 + 2]).sort(d3.ascending);
        const gr = clamp((d3.quantile(dists, 0.82) ?? baseR * 2) + 10, baseR * 2.2, 230);
        groups.push({ g, ids, name: repo.topics[g], x: gx, y: gy, r: gr });
      }
    } else if (layout === "zone") {
      /* zones hold modules, modules hold files: one pack, so zooming into a zone shows its modules in place */
      const tree = d3.group(d3.range(n), (i) => repo.modules[f.mod[i]].zone, (i) => f.mod[i]);
      const root = d3.hierarchy({ children: [...tree].map(([z, mods]) => ({ z, children: [...mods].map(([m, ids]) => ({ m, ids, children: ids.map((i) => ({ i })) })) })) })
        .sum((d) => (d.i === undefined ? 0 : value(d.i))).sort((a, b) => b.value - a.value);
      d3.pack().size([SIZE, SIZE]).padding((d) => (d.depth === 0 ? 28 : d.depth === 1 ? 7 : 0.6))(root);
      for (const z of root.children || []) {
        groups.push({ g: z.data.z, ids: z.leaves().map((l) => l.data.i), name: repo.zones[z.data.z], x: z.x, y: z.y, r: z.r });
        for (const m of z.children) {
          subgroups.push({ g: m.data.m, zone: z.data.z, ids: m.data.ids, name: repo.modules[m.data.m].name, x: m.x, y: m.y, r: m.r });
          for (const leaf of m.children) pos.set([leaf.x, leaf.y, leaf.r], leaf.data.i * 3);
        }
      }
    } else {
      const by = d3.group(d3.range(n), (i) => groupOf(repo, layout, i));
      const root = d3.hierarchy({ children: [...by].map(([g, ids]) => ({ g, ids, children: ids.map((i) => ({ i })) })) }).sum((d) => (d.i === undefined ? 0 : value(d.i))).sort((a, b) => b.value - a.value);
      d3.pack().size([SIZE, SIZE]).padding((d) => (d.depth === 0 ? 8 : 0.6))(root);
      for (const g of root.children || []) {
        groups.push({ g: g.data.g, ids: g.data.ids, name: groupName(repo, layout, g.data.g, g.data.ids), x: g.x, y: g.y, r: g.r });
        for (const leaf of g.children) pos.set([leaf.x, leaf.y, leaf.r], leaf.data.i * 3);
      }
    }
    groups.sort((a, b) => b.ids.length - a.ids.length);
    return { pos, groups, subgroups };
  };

  /* Drawing helpers of the map canvas, one frame at zoom `k`: curved lines, arrow heads, labels, dots, links and circles. */
  const pen = (ctx, k) => ({
    line(a, b, color, width, alpha, bend = 0.12, dashed = false) {
      const mx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, my = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend;
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.quadraticCurveTo(mx, my, b[0], b[1]);
      ctx.strokeStyle = color; ctx.lineWidth = width / k; ctx.globalAlpha = alpha; ctx.setLineDash(dashed ? [6 / k, 4 / k] : []); ctx.stroke(); ctx.globalAlpha = 1; ctx.setLineDash([]);
      return [mx, my];
    },
    ring(x, y, r, color, width) {
      ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.strokeStyle = color; ctx.lineWidth = width / k; ctx.stroke();
    },
    arrow(from, to, color, size) {
      const a = Math.atan2(to[1] - from[1], to[0] - from[0]), s_ = size / k;
      ctx.beginPath(); ctx.moveTo(to[0], to[1]); ctx.lineTo(to[0] - s_ * Math.cos(a - 0.45), to[1] - s_ * Math.sin(a - 0.45)); ctx.lineTo(to[0] - s_ * Math.cos(a + 0.45), to[1] - s_ * Math.sin(a + 0.45)); ctx.fillStyle = color; ctx.fill();
    },
  });

  /* A label is drawn only when it fits inside the frame and overlaps neither an overlay nor an earlier label of this frame. */
  const labeller = (ctx, view, frame, overlays, font, tone) => {
    const placed = [];
    return (text, x, y, size) => {
      ctx.font = `600 ${size / view.k}px ${font}`;
      const w = ctx.measureText(text).width * view.k;
      const cx = frame.left + x * view.k + view.x, cy = frame.top + y * view.k + view.y;
      const box = { left: cx - w / 2 - 3, right: cx + w / 2 + 3, top: cy - size / 2 - 3, bottom: cy + size / 2 + 3 };
      if (box.left < frame.left || box.right > frame.right || box.top < frame.top || box.bottom > frame.bottom) return;
      const intersects = (other) => box.left < other.right && other.left < box.right && box.top < other.bottom && other.top < box.bottom;
      if (overlays.some(intersects) || placed.some(intersects)) return;
      placed.push(box);
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.lineWidth = 4 / view.k; ctx.lineJoin = "round"; ctx.strokeStyle = tone("--panel"); ctx.strokeText(text, x, y);
      ctx.fillStyle = tone("--ink"); ctx.fillText(text, x, y);
    };
  };

  /* Module view: the intended rules as arrows (forbidden ones dashed red) and the strongest actual links between modules. */
  const drawModuleLinks = (repo, state, groups, tone, p) => {
    const by = new Map(groups.map((g) => [g.g, g]));
    if (state.intended && repo.intendedEdges?.length) {
      for (const [a, b, kind] of repo.intendedEdges) {
        const A = by.get(a), B = by.get(b);
        if (!A || !B) continue;
        const forbidden = kind === "forbidden" || kind === "restricted";
        const mid = p.line([A.x, A.y], [B.x, B.y], tone(forbidden ? "--bad" : "--good"), forbidden ? 2.6 : 2, forbidden ? 0.72 : 0.55, 0.16, forbidden);
        p.arrow(mid, [B.x, B.y], tone(forbidden ? "--bad" : "--good"), 10);
      }
    }
    if (!state.links) return;
    const strong = [...repo.medges].sort((a, b) => b[2] - a[2]).slice(0, 140);
    const max = strong[0]?.[2] || 1;
    for (const [a, b, w, bad] of strong) {
      const A = by.get(a), B = by.get(b);
      if (A && B) p.line([A.x, A.y], [B.x, B.y], tone(bad ? "--bad" : "--muted"), 0.6 + 5 * Math.sqrt(w / max), bad ? 0.75 : (state.intended ? 0.08 : 0.16));
    }
  };

  /* Zone view: arrows between the zones (thicker for more imports), rings around the open zones' modules and the links between those (#41). */
  const drawZoneLinks = (repo, state, layout, zoneLinks, zoneMax, medgeMax, tone, p) => {
    const byZone = new Map(layout.groups.map((g) => [g.g, g])), byModule = new Map(layout.subgroups.map((s) => [s.g, s]));
    const towards = (A, B) => { const d = Math.hypot(B.x - A.x, B.y - A.y) || 1; return [A.x + ((B.x - A.x) / d) * A.r, A.y + ((B.y - A.y) / d) * A.r]; };
    for (const [key, w] of zoneLinks) {
      const [a, b] = key.split(">").map(Number), A = byZone.get(a), B = byZone.get(b);
      if (!A || !B) continue;
      const faded = state.open.length && !state.open.includes(a) && !state.open.includes(b);
      const end = towards(B, A), mid = p.line(towards(A, B), end, tone("--muted"), 1.2 + 7 * Math.sqrt(w / zoneMax), faded ? 0.15 : 0.6, 0.18);
      p.arrow(mid, end, tone("--muted"), 13);
    }
    for (const s of layout.subgroups) {
      if (!state.open.includes(s.zone)) continue;
      p.ring(s.x, s.y, s.r + 1, tone("--line"), 1.5);
    }
    for (const [a, b, w, bad] of repo.medges) {
      const A = byModule.get(a), B = byModule.get(b);
      if (A && B && state.open.includes(A.zone) && state.open.includes(B.zone))
        p.line([A.x, A.y], [B.x, B.y], tone(bad ? "--bad" : "--muted"), 0.6 + 3 * Math.sqrt(w / medgeMax), bad ? 0.75 : 0.35);
    }
  };

  /* Every file as a dot; with a focus (`lit`) the files outside it fade and the ones inside grow a little. */
  const drawDots = (ctx, current, n, lit, colourOf, tone, recede = null) => {
    for (let i = 0; i < n; i++) {
      const x = current[i * 3], y = current[i * 3 + 1], r = current[i * 3 + 2];
      if (r <= 0) continue;
      const on = !lit || lit.set.has(i);
      ctx.beginPath(); ctx.arc(x, y, Math.max(0.8, r * (on && lit ? 1.12 : 1)), 0, 7);
      ctx.fillStyle = tone(on && lit?.color ? lit.color(i) : colourOf(i));
      ctx.globalAlpha = (on ? 0.92 : 0.08) * (recede ? recede(i) : 1); ctx.fill();
    }
    ctx.globalAlpha = 1;
  };

  /* The selected file: arrows to what it imports, lines from what imports it (at most 300), and a ring around it. */
  const drawSelection = (ctx, repo, selected, at, placed, radius, k, tone, p) => {
    const me = at(selected);
    for (const [j] of repo.out[selected].filter(([j]) => placed(j))) { p.line(me, at(j), tone("--accent"), 1.4, 0.7); p.arrow(me, at(j), tone("--accent"), 7); }
    for (const [j] of repo.in[selected].filter(([j]) => placed(j)).slice(0, 300)) p.line(at(j), me, tone("--watch-fill"), 1.1, repo.in[selected].length > 60 ? 0.25 : 0.65);
    ctx.beginPath(); ctx.arc(me[0], me[1], radius + 4 / k, 0, 7); ctx.strokeStyle = tone("--ink"); ctx.lineWidth = 2.5 / k; ctx.stroke();
  };

  /* A circle of a finding: an arrow per hop, the import to cut dashed red, and a label at every stop. */
  const drawLoop = (loop, findingId, centre, tone, p, label) => {
    const points = loop.hops.map((x) => centre(x.from));
    loop.hops.forEach((x, k) => {
      const a = points[k], b = points[(k + 1) % points.length];
      const cut = loop.cut ? x.from === loop.cut[0] && x.to === loop.cut[1] : findingId === `cycles:${x.from}>${x.to}`;
      const mid = p.line(a, b, tone(cut ? "--bad" : "--accent"), cut ? 4.5 : 3, 0.95, 0.2, cut);
      p.arrow(mid, b, tone(cut ? "--bad" : "--accent"), 14);
    });
    loop.hops.forEach((x, k) => label(loop.level === "module" ? CG.moduleById(x.from) : base(x.from), points[k][0], points[k][1], 13));
  };

  CG.views.map = (arg) => {
    const repo = CG.state.repo, f = repo.files, n = f.path.length;
    const state = { layout: zonesIn(repo).length >= 2 ? "zone" : "module", open: [], zoneNotice: null, color: "module", size: "loc", links: true, intended: false, selected: null, blast: false, isolate: null, query: "", finding: null, hover: null, hits: null };
    const [kind, ...restParts] = (arg || "").split(":");
    const rest = restParts.join(":");
    /* hash arguments come from the address bar: ignore anything this repository cannot show */
    if (kind === "layout" && layouts(repo).some(([id]) => id === rest)) state.layout = rest;
    if (kind === "loops") state.color = "loops";
    if (kind === "file" && /^\d+$/.test(rest) && Number(rest) < n) state.selected = Number(rest);
    if (kind === "finding") state.finding = CG.findings(repo).all.find((x) => x.id === rest) || null;
    if (state.finding) state.selected = null;
    if (kind === "zone") {  /* map/zone:API,Data opens those zones; an unknown name is explained, not ignored */
      const names = rest.split(",").filter(Boolean);
      const known = names.map((name) => (repo.zones || []).indexOf(name)).filter((z) => zonesIn(repo).includes(z));
      state.open = known.slice(-2);
      if (known.length < names.length) state.zoneNotice = `${names.filter((name) => !(repo.zones || []).includes(name)).join(", ") || "That zone"} is not a zone of this repository; showing all zones.`;
    }
    if (state.layout === "zone" && (kind === "file" || kind === "finding" || kind === "loops")) state.layout = "module";

    const colour = colourings(repo);
    let layout = place(repo, state.layout, state.size);
    let current = Float32Array.from(layout.pos), anim = 0, settle = 0;
    const canvas = h("canvas", { "aria-label": "Map of all files. Use the file list for a text version." });
    const legend = h("div", { class: "overlay left small" });
    const side = h("div", { class: "overlay right stack", hidden: true });
    const wrap = h("div", { class: "mapwrap" }, canvas, side);
    const frame = h("div", { class: "mapframe" }, wrap, legend);
    const view = { k: 1, x: 0, y: 0 };
    /* imports between zones, summed from module links; module counts per zone (#41) */
    const zoneOfModule = (m) => repo.modules[m].zone;
    const zoneLinks = new Map(), zoneModules = new Map();
    for (const m of repo.modules) zoneModules.set(m.zone, (zoneModules.get(m.zone) || 0) + 1);
    for (const [a, b, w] of repo.medges) {
      const za = zoneOfModule(a), zb = zoneOfModule(b);
      if (za !== zb) zoneLinks.set(`${za}>${zb}`, (zoneLinks.get(`${za}>${zb}`) || 0) + w);
    }
    const zoneMax = Math.max(1, ...zoneLinks.values()), medgeMax = Math.max(1, ...repo.medges.map((e) => e[2]));
    let W = 800, H = 600, fitted = false;

    const fit = () => {
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      for (let i = 0; i < n; i++) {
        const r = layout.pos[i * 3 + 2];
        if (r <= 0) continue;
        const x = layout.pos[i * 3], y = layout.pos[i * 3 + 1];
        if (x - r < minX) minX = x - r;
        if (x + r > maxX) maxX = x + r;
        if (y - r < minY) minY = y - r;
        if (y + r > maxY) maxY = y + r;
      }
      if (!Number.isFinite(minX)) { minX = 0; maxX = SIZE; minY = 0; maxY = SIZE; }
      const bw = Math.max(120, maxX - minX + 48), bh = Math.max(120, maxY - minY + 48);
      view.k = Math.min(W / bw, H / bh) * 0.92;
      view.x = W / 2 - ((minX + maxX) / 2) * view.k;
      view.y = H / 2 - ((minY + maxY) / 2) * view.k;
    };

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

    /* files without a vector sit off the meaning map at -999: draw no line to them */
    const placed = (i) => current[i * 3] > -900;

    const draw = () => {
      const ctx = canvas.getContext("2d"), ratio = window.devicePixelRatio || 1;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, W, H);
      ctx.translate(view.x, view.y);
      ctx.scale(view.k, view.k);
      const tokens = new Map(), tone = (name) => tokens.get(name) || tokens.set(name, css(name)).get(name);
      const overlays = [legend, side].map((el) => el.getBoundingClientRect()).filter((box) => box.width && box.height);
      const label = labeller(ctx, view, canvas.getBoundingClientRect(), overlays, css("--sans"), tone);
      const p = pen(ctx, view.k);
      const grouped = state.layout !== "meaning";
      for (const g of layout.groups) {
        if (g.r <= 0) continue;
        ctx.beginPath(); ctx.arc(g.x, g.y, g.r + 2, 0, 7);
        ctx.fillStyle = tone("--soft"); ctx.globalAlpha = grouped ? 0.55 : 0.24; ctx.fill(); ctx.globalAlpha = 1;
      }
      if (state.layout === "zone" && state.selected === null && !state.finding) drawZoneLinks(repo, state, layout, zoneLinks, zoneMax, medgeMax, tone, p);
      if (grouped && state.layout === "module" && state.selected === null && !state.finding) drawModuleLinks(repo, state, layout.groups, tone, p);
      const recede = state.layout === "zone" ? (i) => (state.open.includes(repo.modules[f.mod[i]].zone) ? 1 : state.open.length ? 0.15 : 0.35) : null;
      drawDots(ctx, current, n, focus(), (i) => colour[state.color].of(i), tone, recede);
      const at = (i) => [current[i * 3], current[i * 3 + 1]];
      if (state.selected !== null && placed(state.selected)) drawSelection(ctx, repo, state.selected, at, placed, current[state.selected * 3 + 2], view.k, tone, p);
      const loop = state.finding?.loop;
      if (loop) {
        const centre = (id) => {
          if (loop.level === "file") return at(repo.byPath.get(id));
          const ids = d3.range(n).filter((i) => repo.modules[f.mod[i]].id === id);
          return [d3.mean(ids, (i) => current[i * 3]), d3.mean(ids, (i) => current[i * 3 + 1])];
        };
        drawLoop(loop, state.finding.id, centre, tone, p, label);
      }
      if (state.finding?.pair) {
        const [a, b] = state.finding.pair;
        p.line(at(a), at(b), tone("--watch-fill"), 3, 1, 0.2, true);
        for (const i of [a, b]) label(base(f.path[i]), current[i * 3], current[i * 3 + 1], 12);
      }
      if (state.selected !== null) label(base(f.path[state.selected]), current[state.selected * 3], current[state.selected * 3 + 1] - current[state.selected * 3 + 2] - 12 / view.k, 13);
      if (!loop && !state.finding?.pair && state.layout === "zone") {
        for (const g of layout.groups) label(`${g.name} · ${plural(zoneModules.get(g.g) || 0, "module")}`, g.x, g.y - g.r * 0.84, clamp((g.r * view.k) / 9, 12, 18));
        for (const s of layout.subgroups) if (state.open.includes(s.zone) && s.r * view.k >= 18) label(s.name, s.x, s.y - s.r * 0.7, clamp((s.r * view.k) / 6, 10, 14));
      } else if (!loop && !state.finding?.pair) {
        for (const g of layout.groups) {
          if (grouped && g.r * view.k < 22) continue;
          label(g.name, g.x, grouped ? g.y - g.r * 0.72 : g.y, clamp(grouped ? g.r * view.k / 6 : 12, 10, 14));
        }
      }
    };
    const moveTo = (target) => {
      cancelAnimationFrame(anim); clearTimeout(settle);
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
      settle = setTimeout(() => { if (layout.pos === target) { current.set(target); draw(); } }, 900);
    };

    const drawLegend = (focusZone = null) => {
      if (state.layout === "zone") {
        const items = zonesIn(repo).map((z) => {
          const open = state.open.includes(z);
          const toggle = h("button", { class: "row zone-toggle", style: "gap:7px;flex-wrap:nowrap", "aria-pressed": String(open), onclick: (e) => toggleZone(z, e.detail === 0) },
            h("span", { class: "dot", style: `background:var(--zone-${z})` }), h("span", { class: "wrap" }, repo.zones[z]), h("span", { class: "muted num" }, fmt(zoneModules.get(z) || 0)));
          const modules = open ? layout.subgroups.filter((s) => s.zone === z).sort((a, b) => b.ids.length - a.ids.length).slice(0, 12) : [];
          return [toggle, modules.length ? h("div", { class: "stack zone-modules", role: "group", "data-zone": z, "aria-label": `Modules in ${repo.zones[z]}` },
            modules.map((s) => h("button", { class: "row", style: "gap:7px;flex-wrap:nowrap", onclick: () => zoomToCircles([s]) }, h("span", { class: "wrap" }, s.name), h("span", { class: "muted num" }, fmt(s.ids.length))))) : null];
        });
        CG.replace(legend, state.zoneNotice ? h("p", { class: "note-line", role: "status" }, state.zoneNotice) : null, h("b", {}, "Zones"),
          h("div", { class: "stack", style: "gap:2px;margin-top:6px" }, items),
          h("p", { class: "muted", style: "margin-top:6px" }, "Arrows are imports between zones. Open up to two zones, then click a module to zoom in."));
        if (focusZone !== null) legend.querySelector(`.zone-modules[data-zone="${focusZone}"] button`)?.focus();
        return;
      }
      const c = colour[state.color];
      const buttons = c.legend.map(([value, text, token, count]) =>
        h("button", { class: "row", style: "gap:7px;flex-wrap:nowrap", onclick: () => { state.isolate = state.isolate === value ? null : value; update(); draw(); } },
          h("span", { class: "dot", style: `background:var(${token})` }), h("span", { class: "wrap" }, text), count ? h("span", { class: "muted num" }, fmt(count)) : null));
      const update = () => buttons.forEach((button, index) => {
        const selected = state.isolate === c.legend[index][0];
        button.setAttribute("aria-pressed", String(selected));
        button.style.opacity = state.isolate === null || selected ? "1" : "0.4";
      });
      update();
      CG.replace(legend, h("b", {}, c.label), h("div", { class: "stack", style: "gap:2px;margin-top:6px" }, buttons),
        h("p", { class: "muted", style: "margin-top:6px" }, state.layout === "meaning" ? "Close dots read alike." : "Click a colour to isolate it. Scroll to zoom."));
    };

    const drawSide = () => {
      const i = state.selected;
      if (i !== null) {
        const d = state.blast ? blastSet(i) : null;
        CG.replace(side, h("div", { class: "row between" }, h("b", { style: "overflow-wrap:anywhere" }, base(f.path[i])), h("button", { class: "chip", "aria-label": "Close", onclick: () => { state.selected = null; state.blast = false; drawSide(); draw(); } }, "✕")),
          h("p", { class: "small muted" }, CG.moduleName(i)),
          CG.facts([["Needs", repo.out[i].length], ["Used by", repo.in[i].length], ["Affects", f.dep[i]]]),
          h("button", { class: "chip", "aria-pressed": String(state.blast), onclick: () => { state.blast = !state.blast; drawSide(); draw(); } }, "Show blast radius"),
          d ? h("p", { class: "small" }, `Red: direct users (${fmt([...d.values()].filter((x) => x === 1).length)}). Amber: one step further (${fmt([...d.values()].filter((x) => x === 2).length)}). Yellow: the rest.`) : h("p", { class: "small muted" }, "Blue lines: what it needs. Amber: who needs it."),
          h("div", { class: "row" }, CG.flags(i).map((x) => h("span", { class: "chip " + x.kind }, x.text))),
          h("a", { class: "btn sm", href: CG.fileHref(i) }, "Inspect file →"));
      } else if (state.finding) {
        const x = state.finding;
        CG.replace(side, h("div", { class: "row between" }, h("span", { class: "chip " + x.crit.status }, x.crit.title), h("button", { class: "chip", "aria-label": "Close", onclick: () => { state.finding = null; drawSide(); draw(); } }, "✕")),
          h("b", {}, x.title), h("p", { class: "small" }, x.why),
          x.loop ? h("p", { class: "small muted" }, "Arrows follow the imports around the loop. The dashed red one is the link to cut.") : null,
          h("a", { class: "btn sm", href: CG.href("fix", x.id) }, "How to fix →"));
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
    /* what is under the pointer: a file, or the circle around a group of files */
    const describe = (mx, my) => {
      const i = pick(mx, my);
      if (i !== null) return { key: "f" + i, card: () => CG.fileCard(i, { hint: "Click to see its imports" }) };
      if (state.layout === "meaning") return null;
      const x = (mx - view.x) / view.k, y = (my - view.y) / view.k;
      if (state.layout === "zone") {
        const s = layout.subgroups.find((q) => state.open.includes(q.zone) && Math.hypot(q.x - x, q.y - y) <= q.r);
        if (s) return { key: "m" + s.g, card: () => CG.moduleCard(repo.modules[s.g], { hint: "Click to zoom in" }) };
        const z = layout.groups.find((q) => Math.hypot(q.x - x, q.y - y) <= q.r);
        return z ? { key: "z" + z.g, card: () => ({ title: z.name, text: [`${plural(zoneModules.get(z.g) || 0, "module")}, ${plural(z.ids.length, "file")}`], hint: state.open.includes(z.g) ? "" : "Click to open" }) } : null;
      }
      const g = layout.groups.find((q) => Math.hypot(q.x - x, q.y - y) <= q.r);
      return g ? { key: "g" + g.g, card: () => (state.layout === "module" ? CG.moduleCard(repo.modules[g.g], { hint: "" }) : { title: String(g.name), text: [plural(g.ids.length, "file")] }) } : null;
    };
    let drag = null, hovered = null;
    const leave = () => { CG.card.hide(); hovered = null; };
    canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false }; canvas.setPointerCapture(e.pointerId); leave(); });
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
      if (!found) return leave();
      if (hovered !== found.key) { hovered = found.key; CG.card.show(canvas, found.card(), e.clientX, e.clientY); } else CG.card.move(canvas, e.clientX, e.clientY);
    });
    canvas.addEventListener("pointerup", (e) => {
      const box = canvas.getBoundingClientRect();
      if (drag && !drag.moved && state.layout === "zone") {
        const x = e.clientX - box.left, y = e.clientY - box.top, zx = (x - view.x) / view.k, zy = (y - view.y) / view.k;
        const zone = layout.groups.find((q) => Math.hypot(q.x - zx, q.y - zy) <= q.r);
        const sub = pick(x, y) === null && layout.subgroups.find((s) => state.open.includes(s.zone) && Math.hypot(s.x - zx, s.y - zy) <= s.r);
        if (zone && !state.open.includes(zone.g)) { drag = null; return toggleZone(zone.g); }
        if (sub) { drag = null; return zoomToCircles([sub]); }
      }
      if (drag && !drag.moved) {
        const x = e.clientX - box.left, y = e.clientY - box.top;
        state.selected = pick(x, y);
        state.blast = false;
        state.finding = null;
        drawSide();
        draw();
        if (e.pointerType === "touch" && state.selected === null) {
          const group = describe(x, y);
          if (group) CG.card.show(canvas, group.card(), e.clientX, e.clientY, "touch");
        }
      }
      drag = null;
    });
    canvas.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") leave(); });
    canvas.addEventListener("pointercancel", () => { drag = null; leave(); });
    canvas.addEventListener("dblclick", () => { if (state.selected !== null) CG.openFile(state.selected); });
    const zoom = (factor, mx = W / 2, my = H / 2) => {
      const k = clamp(view.k * factor, 0.2, 30);
      view.x = mx - ((mx - view.x) / view.k) * k; view.y = my - ((my - view.y) / view.k) * k; view.k = k; draw();
    };
    canvas.addEventListener("wheel", (e) => { e.preventDefault(); const box = canvas.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * 0.0016), e.clientX - box.left, e.clientY - box.top); }, { passive: false });

    /* zooming between zones and modules moves the camera; with reduced motion it cuts with a short fade */
    let viewAnim = 0;
    const viewFor = (circles) => {
      const minX = Math.min(...circles.map((c) => c.x - c.r)), maxX = Math.max(...circles.map((c) => c.x + c.r));
      const minY = Math.min(...circles.map((c) => c.y - c.r)), maxY = Math.max(...circles.map((c) => c.y + c.r));
      const k = Math.min(W / Math.max(120, maxX - minX + 48), H / Math.max(120, maxY - minY + 48)) * 0.92;
      return { k, x: W / 2 - ((minX + maxX) / 2) * k, y: H / 2 - ((minY + maxY) / 2) * k };
    };
    const zoomToCircles = (circles) => {
      if (!circles.length) return;
      const target = viewFor(circles);
      cancelAnimationFrame(viewAnim);
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
        canvas.animate?.([{ opacity: 0.3 }, { opacity: 1 }], { duration: 180 });
        Object.assign(view, target); draw(); return;
      }
      const from = { ...view }, start = performance.now();
      const step = (now) => {
        const t = Math.min(1, (now - start) / 450), e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
        for (const key of ["k", "x", "y"]) view[key] = from[key] + (target[key] - from[key]) * e;
        draw();
        if (t < 1) viewAnim = requestAnimationFrame(step);
      };
      viewAnim = requestAnimationFrame(step);
    };
    const openCircles = () => (state.open.length ? layout.groups.filter((g) => state.open.includes(g.g)) : layout.groups);
    /* at most two zones open; the address keeps them, so reload and back return here */
    const toggleZone = (z, fromKeyboard = false) => {
      state.open = state.open.includes(z) ? state.open.filter((x) => x !== z) : [...state.open, z].slice(-2);
      state.zoneNotice = null;
      history.pushState(null, "", CG.href("map", state.open.length ? "zone:" + state.open.map((x) => repo.zones[x]).join(",") : "layout:zone"));
      zoomToCircles(openCircles());
      drawLegend(fromKeyboard && state.open.includes(z) ? z : null);
      draw();
    };
    const relayout = (refit = false) => { layout = place(repo, state.layout, state.size); if (refit) fit(); moveTo(layout.pos); };
    const search = h("input", { type: "search", placeholder: "Highlight files…", "aria-label": "Highlight files" });
    search.addEventListener("input", () => { const q = search.value.trim().toLowerCase(); state.hits = q ? new Set(d3.range(n).filter((i) => f.path[i].toLowerCase().includes(q))) : null; state.selected = null; state.finding = null; drawSide(); draw(); });
    search.addEventListener("keydown", (e) => { if (e.key === "Enter" && state.hits?.size) { state.selected = [...state.hits].sort((a, b) => f.rank[b] - f.rank[a])[0]; state.hits = null; drawSide(); draw(); } });
    const pickColor = h("select", { class: "pick", "aria-label": "Colour by" }, Object.entries(colour).map(([id, c]) => h("option", { value: id }, "Colour: " + c.label)));
    pickColor.value = state.color;
    pickColor.addEventListener("change", () => { state.color = pickColor.value; state.isolate = null; drawLegend(); draw(); });
    const pickSize = h("select", { class: "pick", "aria-label": "Dot size" }, [["loc", "Size: lines"], ["dep", "Size: affected files"], ["churn", "Size: changes"]].map(([v, t]) => h("option", { value: v }, t)));
    pickSize.addEventListener("change", () => { state.size = pickSize.value; relayout(); });
    const links = h("button", { class: "chip", "aria-pressed": "true", onclick: () => { state.links = !state.links; links.setAttribute("aria-pressed", String(state.links)); draw(); } }, "Actual links");
    const intendedBtn = repo.intendedEdges?.length ? h("button", { class: "chip", "aria-pressed": "false", onclick: () => { state.intended = !state.intended; intendedBtn.setAttribute("aria-pressed", String(state.intended)); draw(); } }, "Intended rules") : null;
    const toolbar = h("div", { class: "row between" },
      CG.segment(layouts(repo), state.layout, (id) => { state.layout = id; links.hidden = id !== "module"; if (intendedBtn) intendedBtn.hidden = id !== "module"; relayout(true); drawLegend(); }),
      h("div", { class: "row" }, h("div", { class: "field" }, search), pickColor, pickSize, links, intendedBtn,
        h("button", { class: "chip", "aria-label": "Zoom in", onclick: () => zoom(1.4) }, "+"), h("button", { class: "chip", "aria-label": "Zoom out", onclick: () => zoom(0.7) }, "−"), h("button", { class: "chip", onclick: () => { fit(); draw(); } }, "Fit")));
    links.hidden = state.layout !== "module";
    if (intendedBtn) intendedBtn.hidden = state.layout !== "module";

    const root = h("div", { class: "view", style: "gap:12px" }, toolbar, frame);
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
      root.onUnmount = () => { observer.disconnect(); unwatch(); cancelAnimationFrame(anim); cancelAnimationFrame(viewAnim); clearTimeout(settle); CG.card.hide(); };
      drawLegend(); drawSide(); resize();
      if (state.layout === "zone" && state.open.length) { Object.assign(view, viewFor(openCircles())); draw(); }
      /* entrance: dots fly out from their group centres */
      for (const g of layout.groups) for (const i of g.ids) if (current[i * 3] > -900) current.set([g.x, g.y, current[i * 3 + 2]], i * 3);
      moveTo(layout.pos);
    };
    return root;
  };
})();
