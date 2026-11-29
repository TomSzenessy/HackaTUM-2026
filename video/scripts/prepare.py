"""Turn one real checkGPT report into the video's data: numbers, code excerpts and dot layouts.

    ../.venv/bin/python scripts/prepare.py      (from video/; needs studio/data/artemis.json and the Artemis clone)

Every dot in the video is one analysed file. Every number on screen comes from the report through `data.json`
(`story`), so a new analysis updates the film; the values computed here (blast-radius hops, circle layering, criterion
scores) and the facts the film states in words are checked against the report with asserts.
"""
import json
import math
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from studio.pipeline import score_of  # noqa: E402

report = json.loads((ROOT / "studio/data/artemis.json").read_text())
config = json.loads((ROOT / "studio/config.json").read_text())
CLONE = ROOT / "studio/repos/ls1intum--artemis"
OUT = Path(__file__).resolve().parents[1] / "src/data.json"

F = report["files"]
PATHS = F["path"]
N = len(PATHS)
EDGES = [(s, t) for s, t, _ in report["edges"]]
GOLDEN = math.pi * (3 - math.sqrt(5))
rng = random.Random(26)
base = lambda p: p.rsplit("/", 1)[-1]


def index_of(suffix):
    found = [i for i, p in enumerate(PATHS) if p.endswith(suffix)]
    assert found, suffix
    return found[0]


def finding(criterion, title_part):
    return next(f for f in report["findings"] if f["c"] == criterion and title_part in f["title"])


def lines(path, start, end):
    return (CLONE / path).read_text(encoding="utf-8").split("\n")[start - 1:end]


def numbers(text):
    return [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)]


def flat(points):
    return [round(v, 1) for p in points for v in p]


# ---------------------------------------------------------------- colours (same rule as the Studio map)
module_names = [m["name"] for m in report["modules"]]
module_size = Counter(F["mod"])
top_modules = [m for m, _ in sorted(module_size.items(), key=lambda kv: (-kv[1], kv[0]))][:12]
mod_color = [top_modules.index(m) if m in top_modules else 12 for m in F["mod"]]
community_size = Counter(F["community"])
top_comm = [c for c, _ in sorted(community_size.items(), key=lambda kv: (-kv[1], kv[0]))][:12]
comm_color = [top_comm.index(c) if c in top_comm else 12 for c in F["community"]]
topic_color = [c % 12 if c >= 0 else 12 for c in F["cluster"]]
LANGS = ["java", "typescript", "javascript", "python", "tsx"]
lang_idx = [LANGS.index(l) if l in LANGS else 4 for l in F["lang"]]


# ---------------------------------------------------------------- layouts
def disc(cx, cy, radius, count, turn=0.0):
    return [(cx + radius * math.sqrt((i + .5) / count) * math.cos(i * GOLDEN + turn),
             cy + radius * math.sqrt((i + .5) / count) * math.sin(i * GOLDEN + turn)) for i in range(count)]


def pack(sizes, cx, cy, radius, gap=2.2):
    """Greedy circle packing: biggest first, each at the first free spot along a spiral from the centre."""
    order = sorted(sizes, key=lambda k: (-sizes[k], k))
    placed = {}
    for key in order:
        r = math.sqrt(sizes[key]) + .6
        theta = 0.0
        while True:
            d = 0.55 * theta
            x, y = d * math.cos(theta) * 1.08, d * math.sin(theta)
            if all((x - px) ** 2 + (y - py) ** 2 >= (r + pr + gap) ** 2 for px, py, pr in placed.values()):
                placed[key] = (x, y, r)
                break
            theta += max(.04, 1.6 / (d + 1))
    reach = max(math.hypot(x, y) + r for x, y, r in placed.values())
    k = radius / reach
    return {key: (cx + x * k, cy + y * k, r * k) for key, (x, y, r) in placed.items()}


def grouped(groups, circles):
    points = [None] * N
    members = defaultdict(list)
    for i, g in enumerate(groups):
        members[g].append(i)
    for g, files in members.items():
        cx, cy, r = circles[g]
        files.sort(key=lambda i: (mod_color[i], i))
        for i, p in zip(files, disc(cx, cy, r * .9, len(files))):
            points[i] = p
    return points


layouts = {}

# 1. sunflower: the bloom that opens the film, shuffled so every colour appears everywhere
order = list(range(N))
rng.shuffle(order)
spiral = [None] * N
for k, p in enumerate(disc(960, 540, 455, N)):
    spiral[order[k]] = p
layouts["spiral"] = spiral

# 2. tangle: where the imports turn the picture into a hairball
tangle = []
for i in range(N):
    a, r = rng.random() * math.tau, rng.random() ** .62
    tangle.append((960 + 860 * r * math.cos(a), 540 + 470 * r * math.sin(a)))
layouts["tangle"] = tangle

# 3. modules and 4. import communities
module_circles = pack(dict(module_size), 1290, 560, 470)
layouts["modules"] = grouped(F["mod"], module_circles)
community_circles = pack(dict(community_size), 1290, 560, 470)
layouts["communities"] = grouped(F["community"], community_circles)

# 5/6. one real file circle that checkGPT reports, closed and after all the cuts the finding counts
SHOWCASE = "ExerciseIntegrityGate.java"
circle_finding = finding("cycles", f"start in {SHOWCASE}")
head = subprocess.run(["git", "-C", str(CLONE), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
assert head == report["meta"]["sha"], "the clone is not the analysed commit"
circles_file = Path(__file__).resolve().parents[1] / "out/circles.json"
circles_file.parent.mkdir(exist_ok=True)
subprocess.run([sys.executable, str(Path(__file__).with_name("circles.py")), str(CLONE), str(circles_file)], check=True)
path_index = {p: i for i, p in enumerate(PATHS)}
inside = set(circle_finding["files"])
circle = next(c for c in json.loads(circles_file.read_text()) if {path_index[p] for p in c["files"]} == inside)
inner = sorted({(path_index[a], path_index[b]) for a, b in circle["edges"]})
cuts = [(path_index[a], path_index[b]) for a, b, _ in circle["cuts"]]
(_, size, _), (_, to_remove, of) = circle_finding["facts"]
assert (len(inside), len(cuts), len(inner)) == (size, to_remove, numbers(of)[0]), (len(inside), len(cuts), len(inner))
assert len({F["cycle"][i] for i in inside}) == 1 and sum(c == F["cycle"][cuts[0][0]] for c in F["cycle"]) == size
dag = nx.DiGraph([e for e in inner if e not in cuts])
assert nx.is_directed_acyclic_graph(dag) and set(dag) == inside, "the cuts must open the circle"
# the two files that call each other: the loop the film names, with both real lines
there, back = circle_finding["loop"]["hops"]
assert (there["file"], there["target"]) == cuts[0] and back["file"] == there["target"] and back["target"] == there["file"]
start, partner = cuts[0]
others = sorted(inside - {start, partner}, key=lambda i: base(PATHS[i]))
ring_order = [start] + others[:len(others) // 2] + [partner] + others[len(others) // 2:]
ring_pos = {f: (1290 + 385 * math.cos(-math.pi / 2 + math.tau * k / size),
                560 + 385 * math.sin(-math.pi / 2 + math.tau * k / size)) for k, f in enumerate(ring_order)}
layer = {}
for node in nx.topological_sort(dag):
    layer[node] = max((layer[p] + 1 for p in dag.predecessors(node)), default=0)
depth = max(layer.values())
by_layer = defaultdict(list)
for f, l in layer.items():
    by_layer[l].append(f)
dag_pos = {}
for l in range(depth + 1):
    column = sorted(by_layer[l], key=lambda f: (sum(ring_pos[p][1] for p in dag.predecessors(f)) / max(1, dag.in_degree(f)), f))
    gap = min(130, 740 / max(1, len(column)))
    for k, f in enumerate(column):
        dag_pos[f] = (860 + (920 * l / max(1, depth)), 580 + (k - (len(column) - 1) / 2) * gap)


def away(p, factor, cx=1290, cy=560):
    return (cx + (p[0] - cx) * factor, cy + (p[1] - cy) * factor)


layouts["ring"] = [ring_pos.get(i) or away(layouts["modules"][i], 2.1) for i in range(N)]
layouts["dag"] = [dag_pos.get(i) or away(layouts["modules"][i], 2.6) for i in range(N)]

# 7. blast radius of User.java, hop by hop
user = index_of("account/domain/User.java")
importers = defaultdict(list)
for s, t in EDGES:
    importers[t].append(s)
hop = {user: 0}
frontier = [user]
while frontier:
    step = []
    for u in frontier:
        for v in importers[u]:
            if v not in hop:
                hop[v] = hop[u] + 1
                step.append(v)
    frontier = step
assert len(hop) - 1 == F["dep"][user], (len(hop) - 1, F["dep"][user])
BANDS = {1: (70, 185), 2: (203, 330), 3: (346, 418), 4: (432, 470), 5: (482, 505)}
blast = [None] * N
blast[user] = (1290, 560)
band_files = defaultdict(list)
for i, h in hop.items():
    if h:
        band_files[min(h, 5)].append(i)
for band, files in band_files.items():
    low, high = BANDS[band]
    files.sort(key=lambda i: (mod_color[i], i))
    for k, i in enumerate(files):
        a = -math.pi / 2 + math.tau * (k + .5) / len(files)
        r = math.sqrt(low * low + (high * high - low * low) * ((k * .6180339) % 1))
        blast[i] = (1290 + r * math.cos(a), 560 + r * math.sin(a))
for i in range(N):
    if blast[i] is None:
        a, r = rng.random() * math.tau, 640 + rng.random() * 520
        blast[i] = (1290 + r * math.cos(a), 560 + r * math.sin(a))
layouts["blast"] = blast

# 8. the broken rule: core (Java) reaching into iris (Java)
core_id, iris_id = module_names.index("core (Java)"), module_names.index("iris (Java)")
rules = [away(layouts["modules"][i], 2.4) for i in range(N)]
core_files = sorted(i for i in range(N) if F["mod"][i] == core_id)
iris_files = sorted((i for i in range(N) if F["mod"][i] == iris_id), key=lambda i: ("/api/" not in PATHS[i], i))
for i, p in zip(core_files, disc(1050, 640, 215, len(core_files))):
    rules[i] = p
iris_api = [i for i in iris_files if "/api/" in PATHS[i]]
for i, p in zip(iris_api, disc(1500, 800, 62, len(iris_api))):
    rules[i] = p
iris_rest = [i for i in iris_files if "/api/" not in PATHS[i]]
for i, p in zip(iris_rest, disc(1700, 590, 160, len(iris_rest))):
    rules[i] = p
layouts["rules"] = rules

# 9. meaning map: the report's own embedding projection
meaning = [(760 + F["x"][i] * 1080, 140 + F["y"][i] * 860) for i in range(N)]
layouts["meaning"] = meaning

# 10. test reach
testable = [i for i in range(N) if F["testable"][i]]
testable.sort(key=lambda i: (0 if F["test"][i] else 1, mod_color[i], i))
tested_count = sum(1 for i in testable if F["test"][i])
assert [tested_count, len(testable)] == numbers(report["criteria"]["tests"]["why"])[:2]
COLS, CELL = 92, 10.4
tests_layout = [away(meaning[i], 2.3) for i in range(N)]
for k, i in enumerate(testable):
    tests_layout[i] = (820 + (k % COLS) * CELL, 300 + (k // COLS) * CELL)
layouts["tests"] = tests_layout

# 11. churn x difficulty
max_churn, max_cog = max(F["churn"]), max(F["cog"])
SX = lambda c: 905 + 875 * math.log1p(c) / math.log1p(max_churn)
SY = lambda c: 925 - 705 * math.log1p(c) / math.log1p(max_cog)
scatter = []
hot = []
for i in range(N):
    c, g = F["churn"][i], F["cog"][i]
    is_hot = c >= config["params"]["hotChurn"] and g > config["params"]["cognitiveLimit"]
    hot.append(int(is_hot))
    # jitter in value space so equal counts spread into a cloud instead of stacking into blocks
    x, y = SX(max(-.4, c + rng.uniform(-.6, .6))), SY(max(-.4, g + rng.uniform(-.7, .7)))
    x, y = max(x + rng.uniform(-8, 8), 842), min(y + rng.uniform(-8, 8), 968)
    if is_hot:
        x, y = max(x, SX(config["params"]["hotChurn"]) + 5), min(y, SY(config["params"]["cognitiveLimit"] + .5) - 5)
    else:
        if c >= config["params"]["hotChurn"]:
            y = max(y, SY(config["params"]["cognitiveLimit"] + .5) + 4)
    scatter.append((x, y))
assert sum(hot) == numbers(report["criteria"]["churn"]["why"])[0], sum(hot)
layouts["scatter"] = scatter

# 12. score ring
ring_files = list(range(N))
ring_files.sort(key=lambda i: (mod_color[i], i))
score_ring = [None] * N
score_frac = [0.0] * N
for k, i in enumerate(ring_files):
    frac = (k + .5) / N
    a = -math.pi / 2 + math.tau * frac
    r = 262 + ((k * 7) % 11) * 4.4
    score_ring[i] = (960 + r * math.cos(a), 500 + r * math.sin(a))
    score_frac[i] = round(frac, 4)
layouts["score"] = score_ring

# ---------------------------------------------------------------- scores
criteria = []
for c in config["criteria"]:
    value = report["criteria"][c["key"]]["value"]
    criteria.append({"key": c["key"], "title": c["title"], "group": c["group"], "value": value,
                     "score": int(score_of(c, value) + .5)})
total = round(sum(config["criteria"][i]["weight"] * score_of(config["criteria"][i], criteria[i]["value"]) for i in range(len(criteria)))
              / sum(c["weight"] for c in config["criteria"]))
assert total == int(report["meta"]["score"]), total

# ---------------------------------------------------------------- code excerpts (real lines of the analysed commit)
editor = "src/main/webapp/app/text/overview/text-editor/text-editor.component.ts"
editor_finding = finding("cognitive", "text-editor.component.ts")
blocks = []
for step in editor_finding["steps"][:-1]:
    m = re.match(r"Move lines (\d+)–(\d+) .*? needs (.*?)(?: as parameters)?\. This takes (\d+) points .*new method scores (\d+)", step)
    assert m, step
    blocks.append({"from": int(m[1]), "to": int(m[2]), "needs": m[3].replace("`", ""), "points": int(m[4]), "score": int(m[5])})
before = int(re.search(r"scores (\d+) where", editor_finding["why"])[1])
after = int(re.search(r"then scores (\d+)", editor_finding["steps"][-1])[1])
assert len(blocks) == 2 and before - sum(b["points"] for b in blocks) == after
preset_dir = "src/main/java/de/tum/cit/aet/artemis/notification/domain/setting_presets/"
presets_code = [{"name": f"{n}UserCourseNotificationSettingPreset.java",
                 "lines": lines(preset_dir + f"{n}UserCourseNotificationSettingPreset.java", 39, 60)}
                for n in ("AllActivity", "Default", "Ignore")]
rest = "src/main/java/de/tum/cit/aet/artemis/core/config/RestClientConfiguration.java"
user_java = "src/main/java/de/tum/cit/aet/artemis/account/domain/User.java"

meta = report["meta"]
usage = {r["model"]: r for r in meta["usage"]["rows"]}

cochange = [[a, b] for a, b, _, _, linked in report["cochange"] if not linked and F["mod"][a] != F["mod"][b]][:90]
misplaced = [{"file": m["file"], "name": base(PATHS[m["file"]]), "to": m["to"].split(":")[-1], "similar": m["similar"]}
             for m in report["misplaced"][:6]]
topics = []
for k, name in enumerate(report["topics"]):
    pts = [meaning[i] for i in range(N) if F["cluster"][i] == k]
    if pts:
        xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
        topics.append({"name": name, "x": round(xs[len(xs) // 2]), "y": round(ys[len(ys) // 2]), "n": len(pts), "c": k % 12})

# keep the topic pills from sitting on each other: push overlapping pairs apart, mostly vertically
for _ in range(300):
    moved = False
    for i, a in enumerate(topics):
        for b in topics[i + 1:]:
            need_x = (len(a["name"]) + len(b["name"])) * 6.2 + 40
            dx, dy = b["x"] - a["x"], b["y"] - a["y"]
            if abs(dx) < need_x and abs(dy) < 52:
                push = (52 - abs(dy)) / 2 + .5
                sign = 1 if dy >= 0 else -1
                a["y"] -= sign * push
                b["y"] += sign * push
                moved = True
    if not moved:
        break
for t in topics:
    t["x"], t["y"] = min(max(t["x"], 920), 1760), round(t["y"])

module_labels = [{"name": module_names[m], "x": round(c[0], 1), "y": round(c[1], 1), "r": round(c[2], 1)}
                 for m, c in sorted(module_circles.items(), key=lambda kv: -kv[1][2])[:9]]

data = {
    "n": N,
    "layouts": {k: flat(v) for k, v in layouts.items()},
    "mod": mod_color, "comm": comm_color, "topic": topic_color, "lang": lang_idx,
    "hop": [hop.get(i, -1) for i in range(N)],
    "tested": [(2 if F["test"][i] else 1) if F["testable"][i] else 0 for i in range(N)],
    "hot": hot,
    "inCycle": [1 if F["cycle"][i] else 0 for i in range(N)],
    "scoreFrac": score_frac,
    "misplacedFiles": [m["file"] for m in report["misplaced"]],
    "ruleModules": [1 if F["mod"][i] == core_id else 2 if F["mod"][i] == iris_id else 0 for i in range(N)],
    "user": user,
    "edges": [v for e in EDGES for v in e],
    "moduleLabels": module_labels,
    "topics": topics,
    "cycle": {"nodes": ring_order, "names": [base(PATHS[i]).replace(".java", "") for i in ring_order],
              "edges": [[ring_order.index(s), ring_order.index(t)] for s, t in inner],
              "cuts": [[ring_order.index(s), ring_order.index(t)] for s, t in cuts],
              "finding": circle_finding["title"], "depth": depth + 1,
              "loop": {"a": base(there["from"]).replace(".java", ""), "aLine": there["line"], "aCode": there["code"].strip(),
                       "b": base(back["from"]).replace(".java", ""), "bLine": back["line"],
                       "bCode": back["code"].strip()}},
    "cochange": cochange,
    "misplaced": misplaced,
    "scatter": {"x10": round(SX(config["params"]["hotChurn"]) - 4, 1), "y15": round(SY(config["params"]["cognitiveLimit"] + .5), 1),
                "maxChurn": max_churn, "maxCog": max_cog},
    "criteria": criteria,
    "monthly": report["aiEvidence"]["monthly"],
    "aiTools": report["aiEvidence"]["tools"],
    "bridges": [{"a": base(PATHS[b["a"]]), "b": base(PATHS[b["b"]]), "sim": b["sim"]} for b in report["bridges"][:4]],
    "code": {
        "editor": {"from": 148, "lines": lines(editor, 148, 232), "file": base(editor)},
        "presets": presets_code,
        "rest": {"from": 20, "lines": lines(rest, 20, 24), "bad": [22, 23], "file": base(rest)},
        "user": {"lines": lines(user_java, 64, 69), "file": "User.java"},
    },
    "facts": {
        "files": int(meta["files"]), "loc": int(meta["loc"]), "imports": int(meta["imports"]), "modules": int(meta["modules"]),
        "methods": int(meta["methods"]), "commits": int(meta["commits"]), "tests": int(meta["tests"]),
        "sourceTokens": int(meta["sourceTokens"]), "llmTokens": int(meta["llmTokens"]), "usd": meta["usage"]["fullUsd"],
        "embedTokens": usage["text-embedding-3-small"]["input"] + usage["text-embedding-3-small"]["reused"], "sha": meta["sha"][:7], "hash": meta["hash"],
        "date": meta["commitDate"], "rulesChecked": int(meta["rulesChecked"]), "score": total,
        "findings": len(report["findings"]), "aiCommits": report["aiEvidence"]["aiCommits"],
        "docSections": int(meta["docSections"]), "embeddedMethods": int(meta["embeddedMethods"]),
    },
}

# every figure the scenes print, from the report; then the claims the film makes in words, checked against it
c = report["criteria"]
why = {k: numbers(v["why"]) for k, v in c.items() if v.get("why")}
exam = finding("tests", "ExamResource.java")
exam_changes = int(re.search(r"changed (\d+) times", exam["why"])[1])
condition = re.search(r"true and false: `([^`]+)`", exam["steps"][1])[1]
violations, enforceable = why["intended"][0], int(re.search(r"of (\d+) enforceable", c["intended"]["why"])[1])
ranked = json.loads(subprocess.run(["node", str(Path(__file__).with_name("rank.mjs")), str(ROOT / "studio/data/artemis.json")],
                                   capture_output=True, text=True, check=True).stdout)
LIST_CAP = 60           # studio/pipeline.py (docGaps) and studio/meaning.py (bridges per kind) cut their lists here


def hot_names(count=3, apart=55):
    """The first hotspot findings whose dots sit far enough apart for a name each."""
    picked = []
    for f in report["findings"]:
        if f["c"] != "churn":
            continue
        i = f["files"][0]
        if all(abs(scatter[i][1] - scatter[j["file"]][1]) >= apart for j in picked):
            picked.append({"file": i, "name": base(PATHS[i])})
        if len(picked) == count:
            return picked
    raise AssertionError("too few hotspot findings to name")


data["story"] = {
    "cycles": {**{k: c["cycles"]["stats"][k] for k in ("loops", "largest")}, "files": size, "imports": len(inner), "cuts": len(cuts)},
    "modularity": {k: c["modularity"]["stats"][k] for k in ("declared", "best")},
    "cohesion": c["cohesion"]["value"],
    "blast": {"totals": [sum(1 for h in hop.values() if 0 < h <= k) for k in (1, 2, 3, 4)] + [len(hop) - 1],
              "share": round(100 * (len(hop) - 1) / N)},
    "rules": {"enforceable": enforceable, "violations": violations},
    "copies": {"lines": c["duplication"]["stats"]["lines"], "groups": c["duplication"]["stats"]["groups"],
               "saved": 2 * 59, "names": why["truth"][0]},
    "refactor": {"before": before, "after": after, "blocks": blocks},
    "meaning": {"misplaced": len(report["misplaced"]), "outliers": why["divergence"][0], "bridges": len(report["bridges"]),
                "closest": max(b["sim"] for b in report["bridges"]), "gaps": len(report["docGaps"]),
                    # the report keeps at most LIST_CAP gaps, and LIST_CAP bridges of each kind: such a count is "at least"
                    "gapsCapped": len(report["docGaps"]) >= LIST_CAP,
                    "bridgesCapped": max(Counter(b["kind"] for b in report["bridges"]).values()) >= LIST_CAP,
                "sections": int(meta["docSections"]), "topics": len(report["topics"])},
    "tests": {"tested": tested_count, "testable": len(testable), "untested": len(testable) - tested_count,
              "percent": round(c["tests"]["value"]), "docs": round(c["docs"]["value"]), "changes": exam_changes, "condition": condition},
    "history": {"hotspots": sum(hot), "hidden": c["hidden"]["stats"]["hidden"], "top": hot_names()},
    "fixes": [{"title": f["title"], "check": f["check"], "file": base(PATHS[f["file"]])} for f in ranked],
}
clone_finding = finding("duplication", "Merge the 3 copies of AllActivityUserCourseNotificationSettingPreset")
assert "same 59 lines exist 3 times" in clone_finding["why"]
assert "line 22" in finding("intended", "core (Java) from importing iris (Java)")["steps"][0]
assert "No test imports it" in exam["why"] and len(cochange) > 0 and len(report["findings"]) >= 5
assert len(config["criteria"]) == 15 and len(ranked) == 5

OUT.write_text(json.dumps(data, separators=(",", ":")))
print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB), DAG depth {depth + 1}, score {total}")
