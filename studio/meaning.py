"""Everything the analysis learns from embeddings: neighbours, the meaning map and its topics, bridges between
modules, misplaced files, methods that do not fit their class, and which documentation describes which file.

`meaning()` is the one entry point; it returns None when too few files pass the embedding filters.
"""
import re
from collections import Counter, defaultdict

import numpy as np

from studio import api, measure

MIN_EMBEDDED = 20       # below this a meaning map says nothing
NOISE = re.compile(r"^\s*(import\s|package\s|export\s+\*\s+from|\}\s*from\s|from\s+[\w.]+\s+import\s|#include\s|using\s+[\w.]+;|require(_relative)?\s)")
WEB = frozenset({"typescript", "tsx", "javascript", "vue", "svelte"})

base = lambda p: p.rsplit("/", 1)[-1]
stem = lambda p: base(p).split(".")[0]


def file_text(unit, limit):
    """What a file means: names, comments and code. Path and module are left out on purpose,
    so that 'similar meaning' is not just 'same folder'."""
    parsed = unit.parsed
    raw = parsed.source.abs_path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"\A\s*/\*(?!\*).*?\*/", "", raw, flags=re.S)
    body = " ".join(l.strip() for l in raw.splitlines() if l.strip() and not NOISE.match(l))
    names = " ".join([c.name for c in parsed.classes[:6]] + [m.method_name for m in parsed.methods[:14]])
    return f"title: {stem(unit.path)} | text: {names}. {body}"[:limit]


def _chosen_files(units, paths, fg, run, boiler):
    """Indexes of the files to embed: long enough, of a wanted language, and the best-connected ones when there are too many."""
    chosen = [i for i, p in enumerate(paths)
              if units[p].parsed.loc >= run["minLoc"] and (not run["embedLanguages"] or units[p].language in run["embedLanguages"])
              and (run["embedBoilerplate"] or not boiler.match(base(p)))]
    if len(chosen) > run["maxEmbeddedFiles"]:
        degree = {i: fg.degree(paths[i]) for i in chosen}
        chosen = sorted(sorted(chosen, key=lambda i: (-degree[i], i))[:run["maxEmbeddedFiles"]])
    return chosen


def _picked_methods(units, paths, method_classes):
    """Methods of the largest classes with at least six real methods (constructors left out), at most 30 per class."""
    per_class = defaultdict(list)
    sizes = {(p, c.name): c.loc for p in paths for c in units[p].parsed.classes}
    for p in paths:
        for row in units[p].fns:
            if row["loc"] >= 5 and row["name"] not in ("constructor", "__init__", "initialize", "init", row["cls"]) and (p, row["cls"]) in sizes:
                per_class[(p, row["cls"])].append(row)
    classes = sorted((k for k, v in per_class.items() if len(v) >= 6), key=lambda k: (-sizes[k], k))[:method_classes]
    return [r for k in classes for r in per_class[k][:30]]


def _embed_all(groups, emb, model, dim, usage, progress):
    """One vector matrix per (label, texts) group, with progress counted over all of them."""
    total = sum(len(texts) for _, texts in groups)
    offset, vectors = 0, []
    for what, texts in groups:
        vectors.append(api.embed(texts, emb, model, dim, usage,
                                 lambda done, _, o=offset, w=what: progress("meaning", .85 * (o + done) / max(1, total), f"{o + done:,} / {total:,} · {w}")))
        offset += len(texts)
    return vectors


def _neighbours(V, chosen, languages, k):
    """The k most similar files of each embedded file (nn, ns), and per language its four most similar files when there are several."""
    m = len(chosen)
    nn = np.zeros((m, k), dtype=np.int32)
    ns = np.zeros((m, k), dtype=np.float32)
    langs = np.array(languages)
    by_lang = {lang: np.where(langs == lang)[0] for lang in sorted(set(langs))}
    typed = [{} for _ in range(m)]
    for at in range(0, m, 800):
        S = V[at:at + 800] @ V.T
        for row in range(S.shape[0]):
            S[row, at + row] = -2
        part = np.argpartition(-S, k - 1, axis=1)[:, :k]
        for row in range(S.shape[0]):
            best = sorted(part[row], key=lambda j: (-S[row, j], j))
            nn[at + row] = best
            ns[at + row] = S[row, best]
            if len(by_lang) > 1:
                for lang, members in by_lang.items():
                    scores = S[row, members]
                    top = members[np.argsort(-scores, kind="stable")[:4]]
                    typed[at + row][str(lang)] = [[chosen[j], round(float(S[row, j]), 3)] for j in top if S[row, j] > -1]
    return nn, ns, typed


def _meaning_map(V, chosen, paths, n, generic_words):
    """2-D positions, a cluster per file and a two-word name per cluster, from the file names inside it."""
    from sklearn.cluster import KMeans
    from sklearn.manifold import TSNE

    m = len(chosen)
    xy = TSNE(n_components=2, init="pca", perplexity=min(35, max(5, (m - 1) // 4)), random_state=0, max_iter=750).fit_transform(V)
    xy = (xy - xy.min(0)) / np.maximum(1e-9, xy.max(0) - xy.min(0))
    K = min(14, max(3, m // 300), m // 3)
    km = KMeans(n_clusters=K, random_state=0, n_init=4).fit(V)
    word = re.compile(r"[A-Z]?[a-z]{3,}")
    generic = re.compile(generic_words)
    file_words = [{w for w in (x.lower() for x in word.findall(stem(paths[i]))) if not generic.fullmatch(w)} for i in chosen]
    all_words = Counter(w for ws in file_words for w in ws)
    topic_names = []
    for c in range(K):
        inside = Counter(w for local, ws in enumerate(file_words) if km.labels_[local] == c for w in ws)
        top = sorted(inside, key=lambda w: (-inside[w] * inside[w] / (all_words[w] + 5), w))[:2]
        topic_names.append(" · ".join(top) or f"topic {c + 1}")
    xs, ys, cluster = [None] * n, [None] * n, [-1] * n
    for local, i in enumerate(chosen):
        xs[i], ys[i], cluster[i] = round(float(xy[local, 0]), 4), round(float(xy[local, 1]), 4), int(km.labels_[local])
    return xs, ys, cluster, topic_names


def _misplaced(local, i, paths, chosen, nn, same, module_of, fg, boiler, par):
    """The file as a misplaced-file finding, or None: its neighbours and most of its imports sit in one other module."""
    p, own = paths[i], module_of[paths[i]]
    other, hits = Counter(module_of[paths[chosen[j]]] for j in nn[local]).most_common(1)[0]
    if boiler.match(base(p)) or other == own or hits < par["misplacedVotes"] or same[local] > 0.1:
        return None
    links = [module_of[t] for t in fg.successors(p)] + [module_of[s] for s in fg.predecessors(p)]
    if links.count(other) <= links.count(own):
        return None
    return {"file": i, "to": other, "similar": int(hits), "links": [links.count(other), links.count(own)], "near": [chosen[j] for j in nn[local]]}


def _bridge(i, o, s, units, paths, module_of, fg, boiler, par):
    """Two similar files in different modules that nothing connects, as a bridge, or None."""
    p, q = paths[i], paths[o]
    kinds = {units[p].language, units[q].language}
    cross_lang = len(kinds) > 1 and not kinds <= WEB
    threshold = par["bridgeSimilarity"] - (0.12 if cross_lang else 0)
    if s < threshold or module_of[p] == module_of[q] or fg.has_edge(p, q) or fg.has_edge(q, p) \
            or boiler.match(base(p)) or boiler.match(base(q)) or units[p].parsed.loc < 20 or units[q].parsed.loc < 20:
        return None
    kind = "Same idea, two languages" if cross_lang else "Near copy" if s >= par["twinSimilarity"] else "Related across modules"
    return {"a": min(i, o), "b": max(i, o), "sim": round(float(s), 3), "kind": kind}


def _bridges_and_misplaced(units, paths, chosen, nn, ns, same, module_of, fg, boiler, par):
    misplaced, bridges, seen = [], [], set()
    for local, i in enumerate(chosen):
        moved = _misplaced(local, i, paths, chosen, nn, same, module_of, fg, boiler, par)
        if moved:
            misplaced.append(moved)
        for j, s in zip(nn[local], ns[local]):
            o = chosen[j]
            pair = (min(i, o), max(i, o))
            if pair not in seen and (bridge := _bridge(i, o, s, units, paths, module_of, fg, boiler, par)):
                seen.add(pair)
                bridges.append(bridge)
    misplaced.sort(key=lambda x: (-(x["links"][0] - x["links"][1]), x["file"]))
    bridges.sort(key=lambda b: (-b["sim"], b["a"], b["b"]))
    capped, count = [], Counter()
    for b in bridges:
        if count[b["kind"]] < 60:
            count[b["kind"]] += 1
            capped.append(b)
    return misplaced, capped


# Fewer methods than this give no stable spread: two standard deviations of five distances flag ordinary siblings (#93).
MIN_CLASS_METHODS = 8


def _method_outliers(picked, MV, par):
    """Methods far from the centre of their own class (by more than `outlierSigma` SD and `outlierDistance`), with the class they are closest to."""
    groups = defaultdict(list)
    for row, vec in zip(picked, MV):
        groups[(row["file"], row["cls"])].append((row, vec))
    centres = {}
    for key, items in groups.items():
        total_vector = np.stack([v for _, v in items]).sum(0)
        centres[key] = total_vector / max(1e-9, np.linalg.norm(total_vector))
    outliers, checked = [], 0
    for key, items in sorted(groups.items()):
        if len(items) < MIN_CLASS_METHODS:
            continue
        M = np.stack([v for _, v in items])
        dist = []
        for i in range(len(items)):
            centre = (M.sum(0) - M[i]) / (len(items) - 1)
            dist.append(1 - float(M[i] @ centre / max(1e-9, np.linalg.norm(centre))))
        checked += len(items)
        mean, sd = float(np.mean(dist)), float(np.std(dist))
        for (row, vec), d in zip(items, dist):
            if sd and d > mean + par["outlierSigma"] * sd and d > par["outlierDistance"]:
                others = [(float(vec @ c), k_) for k_, c in centres.items() if k_ != key]
                best = max(others, default=None)
                outliers.append({"file": row["file"], "cls": row["cls"], "name": row["name"], "start": row["start"], "end": row["end"],
                                 "dist": round(d, 3), "typical": round(mean, 3), "siblings": len(items) - 1,
                                 "closest": [best[1][0], best[1][1]] if best and best[0] > 1 - d + 0.03 else None})
    outliers.sort(key=lambda o: (-(o["dist"] - o["typical"]), o["file"], o["start"]))
    return outliers, checked


def _related_docs(chunks, V, DV, chosen, paths, n):
    """Per file the documentation sections that name it or mean the same: [[chunk, similarity, named], ...]."""
    related = [[] for _ in range(n)]
    mention = defaultdict(list)
    for c, chunk in enumerate(chunks):
        for w in set(re.findall(r"[A-Za-z][A-Za-z0-9_-]{5,}", chunk["text"] + " " + chunk["heading"])):
            if len(mention[w]) < 6:
                mention[w].append(c)
    if len(chunks):
        S = V @ DV.T
        for local, i in enumerate(chosen):
            named = mention.get(stem(paths[i]), [])
            best = np.argsort(-S[local], kind="stable")[:3]
            order = list(dict.fromkeys([*named[:2], *[int(b) for b in best]]))[:4]
            related[i] = [[c, round(float(S[local, c]), 3), int(c in named)] for c in order]
    return related


def meaning(units, paths, module_of, fg, docs, src, cfg, usage, progress):
    """Everything that needs embeddings: neighbours, map, topics, bridges, misplaced files, method fit, docs."""
    run, par, emb = cfg["run"], cfg["params"], cfg["embedding"]
    boiler = re.compile(cfg["patterns"]["boilerplate"])
    n = len(paths)
    chosen = _chosen_files(units, paths, fg, run, boiler)
    if len(chosen) < MIN_EMBEDDED:
        return None
    m = len(chosen)
    chunks = measure.doc_chunks(docs, emb["maxDocChunks"], emb["docChars"]) if run["embedDocs"] else []
    picked = _picked_methods(units, paths, par["methodClasses"])
    method_texts = [f"title: {r['name']} | text: {' '.join(l.strip() for l in src.lines(r['file'])[r['start'] - 1:r['end']])}"[:emb["methodChars"]] for r in picked]
    file_texts = [file_text(units[paths[i]], emb["fileChars"]) for i in chosen]
    doc_texts = [f"title: {c['heading']} | text: {c['text']}"[:emb["docChars"]] for c in chunks]
    V, MV, DV = _embed_all((("files", file_texts), ("methods", method_texts), ("doc sections", doc_texts)),
                           emb, run["embeddingModel"], run["embeddingDim"], usage, progress)

    progress("meaning", .87, "finding neighbours")
    k = min(par["neighbours"], m - 1)
    nn, ns, typed = _neighbours(V, chosen, [units[paths[i]].language for i in chosen], k)
    near = [[] for _ in range(n)]
    near_type = [{} for _ in range(n)]
    for local, i in enumerate(chosen):
        near[i] = [[chosen[j], round(float(s), 3)] for j, s in zip(nn[local], ns[local])]
        near_type[i] = typed[local]
    same = np.array([sum(module_of[paths[chosen[j]]] == module_of[paths[i]] for j in nn[local]) / k for local, i in enumerate(chosen)])

    progress("meaning", .9, "drawing the meaning map")
    xs, ys, cluster, topic_names = _meaning_map(V, chosen, paths, n, cfg["patterns"]["genericWords"])

    progress("meaning", .95, "bridges and misplaced files")
    misplaced, bridges = _bridges_and_misplaced(units, paths, chosen, nn, ns, same, module_of, fg, boiler, par)
    outliers, checked = _method_outliers(picked, MV, par)

    progress("meaning", .98, "matching documentation")
    related = _related_docs(chunks, V, DV, chosen, paths, n)
    return {"near": near, "nearType": near_type, "same": {i: float(same[local]) for local, i in enumerate(chosen)}, "x": xs, "y": ys, "cluster": cluster,
            "topicNames": topic_names, "misplaced": misplaced, "bridges": bridges, "outliers": outliers, "checked": checked,
            "chunks": chunks, "related": related, "embedded": m, "embeddedMethods": len(picked), "vectors": (chosen, V)}
