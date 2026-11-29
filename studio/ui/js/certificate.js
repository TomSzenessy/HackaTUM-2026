/* Certificate: the Overview scorecard as one printable quality certificate (SVG, PNG, PDF via print), #95.
   build() and svg() are pure (no DOM, no CG) so studio/tests/certificate.cjs can run them in Node.
   The page always scores with the configured default thresholds, never with ones changed in this browser. */
(function () {
  /* Highest first. Gold also needs every measured check at 50 or more, so one failing area cannot hide behind the rest. */
  const LEVELS = [
    { id: "gold", title: "Gold", min: 80, floor: 50, color: "#a8770a", soft: "#f6ecd2" },
    { id: "silver", title: "Silver", min: 65, floor: null, color: "#6b7280", soft: "#eceef1" },
    { id: "bronze", title: "Bronze", min: 50, floor: null, color: "#9a5a2c", soft: "#f3e5da" },
  ];
  const NONE = { id: "none", title: "Not certified", min: null, floor: null, color: "#5f6368", soft: "#eef0f2" };
  /* a level also needs at least this share of the checks measured: one good number is not a certificate */
  const COVERAGE = 0.5;
  const STATUS = { good: "Good", watch: "Could be better", improve: "Needs work", none: "Not measured" };
  const COLOR = { good: "#1e8e3e", watch: "#c77c02", improve: "#d93025", none: "#9aa0a6" };
  const INK = "#1b2333", MUTED = "#5f6673", LINE = "#d9dce3", NAVY = "#1b2a4a", PAPER = "#fdfcf9";
  const SANS = "Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif", MONO = "'JetBrains Mono', Menlo, Consolas, monospace";

  const str = (v) => (v === null || v === undefined ? "" : String(v));
  const num = (v) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
  const fmt = (v) => (num(v) === null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 1 }));
  const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e4 ? Math.round(v / 1e3) + "k" : fmt(v));
  const statusOf = (score) => (score === null ? "none" : score >= 80 ? "good" : score >= 50 ? "watch" : "improve");
  const day = (iso) => (str(iso).match(/^\d{4}-\d{2}-\d{2}/) || [""])[0];

  /* ---------- SHA-256 over UTF-8, synchronous so the builder stays pure and Python can check it with hashlib ---------- */
  const K = [0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
    0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
  function sha256(text) {
    const bytes = new TextEncoder().encode(text);
    const bits = bytes.length * 8, padded = new Uint8Array((((bytes.length + 9) >> 6) + 1) << 6);
    padded.set(bytes); padded[bytes.length] = 0x80;
    const view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor(bits / 2 ** 32)); view.setUint32(padded.length - 4, bits >>> 0);
    const hv = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19], w = new Uint32Array(64);
    const rot = (x, n) => (x >>> n) | (x << (32 - n));
    for (let at = 0; at < padded.length; at += 64) {
      for (let i = 0; i < 16; i++) w[i] = view.getUint32(at + 4 * i);
      for (let i = 16; i < 64; i++) {
        const s0 = rot(w[i - 15], 7) ^ rot(w[i - 15], 18) ^ (w[i - 15] >>> 3), s1 = rot(w[i - 2], 17) ^ rot(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, h] = hv;
      for (let i = 0; i < 64; i++) {
        const t1 = (h + (rot(e, 6) ^ rot(e, 11) ^ rot(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
        const t2 = ((rot(a, 2) ^ rot(a, 13) ^ rot(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
        [h, g, f, e, d, c, b, a] = [g, f, e, (d + t1) >>> 0, c, b, a, (t1 + t2) >>> 0];
      }
      [a, b, c, d, e, f, g, h].forEach((v, i) => { hv[i] = (hv[i] + v) >>> 0; });
    }
    return hv.map((v) => v.toString(16).padStart(8, "0")).join("");
  }

  /* ---------- one resolved model ---------- */
  const weighted = (rows) => {
    const known = rows.filter((r) => r.raw !== null);
    const total = known.reduce((a, r) => a + Number(r.weight || 0), 0);
    return known.length && total ? Math.round(known.reduce((a, r) => a + r.weight * r.raw, 0) / total) : null;
  };
  /* criteria: already scored with the default thresholds ({key,title,group,weight,value,score,shortUnit,unit,good,watch}). */
  /* Status and the Gold floor use the unrounded score, as the Overview's colours do, so "Needs work" on the sheet always blocks Gold. */
  function level(overall, rows) {
    const known = rows.filter((r) => r.raw !== null);
    if (overall === null || known.length < COVERAGE * rows.length) return NONE;
    const lowest = Math.min(...known.map((r) => r.raw));
    return LEVELS.find((l) => overall >= l.min && (l.floor === null || lowest >= l.floor)) || NONE;
  }
  function build(input) {
    const { meta = {}, groups = [], criteria = [] } = input;
    const rows = criteria.map((c) => {
      /* weigh the unrounded scores, as CG.weighted on the Overview does, so both show the same numbers */
      const raw = num(c.score), score = raw === null ? null : Math.round(raw);
      return { raw, key: str(c.key), title: str(c.title), group: str(c.group), weight: Number(c.weight || 0), value: num(c.value), unit: str(c.shortUnit || c.unit),
        score, status: statusOf(raw), statusText: STATUS[statusOf(raw)], good: num(c.good), watch: num(c.watch), better: c.better || null };
    });
    const overall = weighted(rows);
    const lvl = level(overall, rows);
    const groupRows = groups.map((g) => ({ id: str(g.id), title: str(g.title), score: weighted(rows.filter((r) => r.group === g.id)) }))
      .filter((g) => rows.some((r) => r.group === g.id));
    const ordered = groups.flatMap((g) => rows.filter((r) => r.group === g.id)).concat(rows.filter((r) => !groups.some((g) => g.id === r.group)));
    const repository = { name: str(meta.name || meta.slug), slug: str(meta.slug), url: meta.url ? str(meta.url) : null, commit: meta.sha ? str(meta.sha) : null,
      branch: meta.branch ? str(meta.branch) : null, commitDate: day(meta.commitDate) || null, analysed: day(meta.generated) || null, run: meta.hash ? str(meta.hash) : null,
      files: num(meta.files), lines: num(meta.loc), modules: num(meta.modules), commits: num(meta.commits) };
    /* the fingerprint covers what the certificate claims: which code, when, and every score; re-running on the same commit with the same config gives the same one */
    const canonical = JSON.stringify({ v: 1, repository: repository.slug, commit: repository.commit, analysed: repository.analysed, overall, level: lvl.id,
      criteria: ordered.map((r) => [r.key, r.value, r.score, r.good, r.watch]) });
    const measured = rows.filter((r) => r.score !== null).length;
    const covered = measured >= COVERAGE * rows.length;
    return { repository, overall, level: { id: lvl.id, title: lvl.title, min: lvl.min, floor: lvl.floor }, groups: groupRows, criteria: ordered,
      measured, total: rows.length, covered, canonical, fingerprint: sha256(canonical) };
  }

  /* ---------- the certificate as one self-contained SVG (A4 landscape at 96 dpi) ---------- */
  const W = 1123, H = 794;
  /* XML 1.0 has no place for most control characters or lone surrogates */
  const esc = (v) => str(v).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]|[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "�")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");
  const clip = (v, n) => { const t = [...str(v)]; return t.length > n ? t.slice(0, n - 1).join("") + "…" : t.join(""); };
  const attrs = (a) => Object.entries(a).filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
  const text = (x, y, content, a = {}) => `<text${attrs({ x, y, ...a })}>${esc(content)}</text>`;
  /* a rough width (wide letters and CJK count as a full em) so long names are squeezed onto the line instead of leaving the page */
  const widthOf = (v, size, mono = false) => [...str(v)].reduce((a, ch) => a + (/[\u1100-\uFFFF]/.test(ch) || /[MW@%]/.test(ch) ? 1 : mono ? 0.6 : /[A-Z0-9]/.test(ch) ? 0.68 : 0.55), 0) * size;
  const fit = (v, size, max, mono = false) => (widthOf(v, size, mono) > max ? { textLength: max, lengthAdjust: "spacingAndGlyphs" } : {});
  const valueText = (r) => `${fmt(r.value)}${r.unit.startsWith("%") ? "" : " "}${r.unit}`;

  function svg(model) {
    const r = model.repository, lvl = LEVELS.find((l) => l.id === model.level.id) || NONE, out = [];
    const certified = lvl !== NONE;
    out.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="${esc(SANS)}" role="img" aria-labelledby="cert-title cert-desc">`);
    out.push(`<title id="cert-title">${esc(`checkGPT quality certificate: ${r.name}`)}</title>`);
    out.push(`<desc id="cert-desc">${esc(`${certified ? lvl.title + " level" : "Not certified"}, overall score ${model.overall ?? "not measured"} of 100 at commit ${str(r.commit).slice(0, 12) || "unknown"}, analysed ${r.analysed || "on an unknown date"}. Fingerprint ${model.fingerprint}.`)}</desc>`);
    /* the exact text the fingerprint hashes, so anyone can check it: sha256 of this text equals the fingerprint */
    out.push(`<metadata id="checkgpt-fingerprint" data-sha256="${model.fingerprint}">${esc(model.canonical)}</metadata>`);
    out.push(`<rect width="${W}" height="${H}" fill="${PAPER}"/>`);
    out.push(`<rect x="18" y="18" width="${W - 36}" height="${H - 36}" fill="none" stroke="${NAVY}" stroke-width="2.5"/>`);
    out.push(`<rect x="27" y="27" width="${W - 54}" height="${H - 54}" fill="none" stroke="${lvl.color}" stroke-width="0.8"/>`);

    /* header */
    out.push(text(60, 72, "check", { "font-size": 17, "font-weight": 700, fill: INK }) + text(110, 72, "GPT", { "font-size": 17, "font-weight": 800, fill: "#1a73e8" }));
    out.push(text(W - 60, 72, r.run ? `Run ${r.run}` : "", { "font-size": 11, "text-anchor": "end", fill: MUTED, "font-family": MONO }));
    out.push(text(W / 2, 104, certified ? "CERTIFICATE OF CODE QUALITY" : "CODE QUALITY ASSESSMENT", { "font-size": 26, "font-weight": 800, "letter-spacing": 5, "text-anchor": "middle", fill: NAVY }));
    out.push(text(W / 2, 128, "Architecture and code health · deterministic static analysis of source code and Git history", { "font-size": 12.5, "text-anchor": "middle", fill: MUTED }));
    out.push(`<line x1="60" y1="148" x2="${W - 60}" y2="148" stroke="${LINE}"/>`);

    /* who and what */
    const name = clip(r.name || "this repository", 44), nameSize = name.length > 30 ? 26 : name.length > 22 ? 30 : 34;
    out.push(text(60, 186, certified ? "This certifies that the repository" : "This records that the repository", { "font-size": 14, fill: MUTED }));
    out.push(text(60, 228, name, { "font-size": nameSize, "font-weight": 800, fill: INK, "letter-spacing": -0.5, ...fit(name, nameSize, 740) }));
    const where = [r.url ? clip(r.url.replace(/^https?:\/\//, ""), 52) : null, r.commit ? `@ ${r.commit.slice(0, 12)}` : null, r.branch ? `on ${clip(r.branch, 24)}` : null].filter(Boolean).join(" ");
    out.push(text(60, 256, where || "local repository", { "font-size": 12.5, fill: MUTED, "font-family": MONO, ...fit(where, 12.5, 740, true) }));
    /* two lines, both left of the seal (x < 820) whatever the outcome */
    const reached = model.overall === null ? "and could not be scored: no check was measured."
      : !model.covered ? `and scored ${model.overall} / 100 on too few checks for a level (needs half).`
        : `and reached an overall score of ${model.overall} / 100${certified ? `, level ${lvl.title}.` : ", below Bronze (50)."}`;
    out.push(text(60, 288, `was analysed${r.analysed ? ` on ${r.analysed}` : ""}${r.commitDate ? ` (commit of ${r.commitDate})` : ""}`, { "font-size": 14.5, fill: INK }));
    out.push(text(60, 310, reached, { "font-size": 14.5, fill: INK, ...fit(reached, 14.5, 740) }));
    const size = [r.files !== null ? `${short(r.files)} files` : null, r.lines !== null ? `${short(r.lines)} lines` : null, r.modules !== null ? `${fmt(r.modules)} modules` : null,
      r.commits !== null ? `${short(r.commits)} commits` : null, `${model.measured} of ${model.total} checks measured`].filter(Boolean).join("  ·  ");
    out.push(text(60, 338, size, { "font-size": 12.5, fill: MUTED }));

    /* the seal: ring with the overall score and the level */
    const cx = 930, cy = 252, rad = 78, len = 2 * Math.PI * rad, share = model.overall === null ? 0 : Math.max(0.01, model.overall / 100);
    out.push(`<circle cx="${cx}" cy="${cy}" r="${rad + 18}" fill="${lvl.soft}" stroke="${lvl.color}" stroke-width="1.5" stroke-dasharray="${certified ? "none" : "4 4"}"/>`);
    out.push(`<circle cx="${cx}" cy="${cy}" r="${rad}" fill="none" stroke="${LINE}" stroke-width="11"/>`);
    if (model.overall !== null) out.push(`<circle cx="${cx}" cy="${cy}" r="${rad}" fill="none" stroke="${COLOR[statusOf(model.overall)]}" stroke-width="11" stroke-linecap="round" stroke-dasharray="${(len * share).toFixed(2)} ${len.toFixed(2)}" transform="rotate(-90 ${cx} ${cy})"/>`);
    out.push(text(cx, cy + 14, model.overall === null ? "–" : model.overall, { "font-size": 54, "font-weight": 800, "text-anchor": "middle", fill: INK }));
    out.push(text(cx, cy + 38, "of 100", { "font-size": 12, "text-anchor": "middle", fill: MUTED }));
    out.push(`<rect x="${cx - 82}" y="${cy + rad + 4}" width="164" height="30" rx="15" fill="${lvl.color}"/>`);
    out.push(text(cx, cy + rad + 24, lvl.title.toUpperCase(), { "font-size": 13, "font-weight": 800, "letter-spacing": 2.5, "text-anchor": "middle", fill: "#ffffff" }));

    /* group scores */
    const gy = 388, gw = (W - 120) / Math.max(1, model.groups.length);
    model.groups.forEach((g, k) => {
      const x = 60 + k * gw, bar = gw - 56, st = statusOf(g.score);
      out.push(text(x, gy, clip(g.title, 22), { "font-size": 12.5, "font-weight": 650, fill: INK }));
      out.push(`<rect x="${x}" y="${gy + 10}" width="${bar.toFixed(1)}" height="7" rx="3.5" fill="${LINE}"/>`);
      if (g.score !== null) out.push(`<rect x="${x}" y="${gy + 10}" width="${Math.max(3, (bar * g.score) / 100).toFixed(1)}" height="7" rx="3.5" fill="${COLOR[st]}"/>`);
      out.push(text(x + bar + 10, gy + 18, g.score ?? "–", { "font-size": 14, "font-weight": 750, fill: INK }));
    });
    out.push(`<line x1="60" y1="422" x2="${W - 60}" y2="422" stroke="${LINE}"/>`);

    /* every check: three columns, filled top to bottom in group order */
    const perColumn = Math.max(1, Math.ceil(model.criteria.length / 3)), cw = (W - 120) / 3, rowH = Math.min(46, 230 / perColumn);
    model.criteria.forEach((c, k) => {
      const x = 60 + Math.floor(k / perColumn) * cw, y = 452 + (k % perColumn) * rowH;
      out.push(`<circle cx="${x + 5}" cy="${y - 4}" r="5" fill="${COLOR[c.status]}"/>`);
      out.push(text(x + 18, y, clip(c.title, 28), { "font-size": 13, "font-weight": 650, fill: INK }));
      out.push(text(x + cw - 24, y, c.score ?? "–", { "font-size": 13.5, "font-weight": 750, "text-anchor": "end", fill: INK }));
      out.push(text(x + 18, y + 17, c.value === null ? "Not measured · left out of the score" : `${c.statusText} · ${clip(valueText(c), 30)}`, { "font-size": 11, fill: MUTED }));
    });

    /* footer: fingerprint and what this is not */
    const fy = H - 104;
    out.push(`<line x1="60" y1="${fy - 20}" x2="${W - 60}" y2="${fy - 20}" stroke="${LINE}"/>`);
    out.push(text(60, fy, "SHA-256 fingerprint", { "font-size": 10.5, "font-weight": 650, fill: MUTED, "letter-spacing": 1 }));
    out.push(text(60, fy + 18, model.fingerprint.match(/.{8}/g).join(" "), { "font-size": 11.5, fill: INK, "font-family": MONO }));
    out.push(text(W - 60, fy, "Levels", { "font-size": 10.5, "font-weight": 650, fill: MUTED, "letter-spacing": 1, "text-anchor": "end" }));
    out.push(text(W - 60, fy + 18, "Gold ≥ 80 and no check “Needs work” · Silver ≥ 65 · Bronze ≥ 50", { "font-size": 11.5, fill: INK, "text-anchor": "end" }));
    out.push(text(W - 60, fy + 34, "A level needs at least half of the checks measured", { "font-size": 11.5, fill: INK, "text-anchor": "end" }));
    out.push(text(60, fy + 52, "Scored with checkGPT's default thresholds; checks that could not be measured are left out of the overall score. This is an automated assessment,", { "font-size": 10.5, fill: MUTED }));
    out.push(text(60, fy + 66, "not a security audit, a legal certification or a guarantee. The fingerprint changes when the code, the date or any score changes.", { "font-size": 10.5, fill: MUTED }));
    out.push("</svg>");
    return out.join("\n");
  }

  const filename = (slug, ext) => `${str(slug) || "repository"}-certificate.${ext}`;
  const api = { LEVELS, NONE, COVERAGE, build, svg, sha256, filename, level };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof CG === "undefined") return;
  CG.certificate = api;

  /* ---------- the page ---------- */
  const download = (blob, name) => {
    const a = h("a", { href: URL.createObjectURL(blob), download: name });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  /* PNG at twice the size, drawn from the same SVG so every format shows the same certificate */
  const png = (markup) => new Promise((resolve, reject) => {
    const url = URL.createObjectURL(new Blob([markup], { type: "image/svg+xml;charset=utf-8" })), img = new Image();
    img.onload = () => {
      const canvas = h("canvas", { width: W * 2, height: H * 2 }), ctx = canvas.getContext("2d");
      ctx.scale(2, 2); ctx.drawImage(img, 0, 0, W, H); URL.revokeObjectURL(url);
      canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("The browser could not draw the PNG."))), "image/png");
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("The browser could not read the certificate image.")); };
    img.src = url;
  });

  CG.views.certificate = () => {
    const repo = CG.state.repo, official = CG.criteria(repo, { official: true });
    const model = build({ meta: repo.meta, groups: CG.state.index.groups, criteria: official });
    const markup = svg(model);
    const own = CG.criteria(repo), changed = own.filter((c) => c.limits.good !== c.good || c.limits.watch !== c.watch);
    const shown = CG.weighted(own);
    const feedback = h("span", { class: "small muted", role: "status", "aria-live": "polite" });
    const button = (label, onclick, ghost = true) => h("button", { class: ghost ? "btn ghost" : "btn", type: "button", onclick }, label);
    const lvl = LEVELS.find((l) => l.id === model.level.id) || NONE;
    const sheet = h("img", { alt: `Quality certificate for ${model.repository.name}: ${model.level.title}, overall score ${model.overall ?? "not measured"} of 100, ${model.measured} of ${model.total} checks measured. The table below lists every check.`, width: W, height: H });
    const view = h("div", { class: "view" },
      h("div", { class: "stack cert-controls" }, h("a", { href: CG.href("overview") }, "← Overview"),
        h("div", { class: "row between" }, h("div", {}, h("h1", {}, "Quality certificate"),
            h("p", { class: "muted" }, "The Overview as one page to share or file: score, level, every check and a fingerprint of what was scored.")),
          h("div", { class: "row" },
            button("Download SVG", () => { download(new Blob([markup], { type: "image/svg+xml;charset=utf-8" }), filename(repo.meta.slug, "svg")); feedback.textContent = `Saved as ${filename(repo.meta.slug, "svg")}.`; }),
            button("Download PNG", async () => {
              try { download(await png(markup), filename(repo.meta.slug, "png")); feedback.textContent = `Saved as ${filename(repo.meta.slug, "png")}.`; }
              catch (e) { feedback.textContent = e.message; }
            }),
            button("Print or save as PDF", () => print(), false))),
        h("div", { class: "row" }, h("span", { class: "chip", style: `background:${lvl.soft};color:${lvl.id === "none" ? "var(--muted)" : lvl.color}` }, model.level.title),
          h("span", { class: "chip" }, `Overall ${model.overall ?? "–"} / 100`), h("span", { class: "chip" }, `${model.measured} of ${model.total} checks measured`),
          h("span", { class: "chip mono", title: model.fingerprint }, `SHA-256 ${model.fingerprint.slice(0, 16)}…`)),
        changed.length ? h("p", { class: "note-line" }, `You changed the thresholds of ${changed.map((c) => c.title).join(", ")} in this browser. The certificate ignores them and uses the defaults, so it shows ${model.overall ?? "–"} where the Overview shows ${shown ?? "–"}.`) : null,
        feedback),
      h("div", { class: "cert-sheet" }, sheet),
      h("details", { class: "card cert-controls" }, h("summary", {}, "The certificate as text"),
        h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Check", "Group", "Value", "Score", "Status"].map((x) => h("th", {}, x)))),
          h("tbody", {}, model.criteria.map((c) => h("tr", {}, h("td", {}, c.title), h("td", {}, model.groups.find((g) => g.id === c.group)?.title || c.group),
            h("td", { class: "num" }, c.value === null ? "–" : measure(c.value, c.unit)), h("td", { class: "num" }, c.score ?? "–"), h("td", {}, c.statusText)))))),
        h("p", { class: "small muted" }, "Fingerprint input (SHA-256 of exactly this text, also stored in the SVG):"), h("pre", { class: "small mono wrap", style: "white-space:pre-wrap" }, model.canonical)),
      h("p", { class: "small muted cert-controls" }, "Print uses A4 landscape; choose “Save as PDF” as the printer for a PDF. Same commit, same configuration, same fingerprint."));
    /* the image URL exists only while the page is shown, so a navigation that replaces it before it mounts leaks nothing */
    let url = null;
    view.onMount = () => { url = URL.createObjectURL(new Blob([markup], { type: "image/svg+xml;charset=utf-8" })); sheet.src = url; };
    view.onUnmount = () => { if (url) URL.revokeObjectURL(url); };
    return view;
  };
})();
