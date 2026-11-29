"""One run, from a GitHub link (or a local clone) to the data the page renders.

    python -m studio.pipeline https://github.com/owner/repo     clone and analyse
    python -m studio.pipeline https://github.com/owner/repo --ref v1.2.0
                                                                analyse an earlier commit, tag or branch (also: a
                                                                .../tree/<ref> or .../commit/<sha> link)
    python -m studio.pipeline --add /path/to/clone              analyse an existing local clone
    python -m studio.pipeline --known                           re-analyse every repository already imported

Numbers, statuses and rankings are deterministic. The language model only adds words, which the page marks as AI.
"""
import argparse
import hashlib
import json
import multiprocessing
import os
import posixpath
import re
import shutil
import subprocess
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone
from functools import partial
from math import log1p
from pathlib import Path, PurePosixPath

import networkx as nx
import numpy as np

from engine.analysis.git_forensics import analyze_git_history
from engine.evaluation.cost import estimate_tokens
from engine.history.ai_evidence import tools_in_commit
from engine.intended import IntendedContext, build_intended_graph, compare_architectures
from studio import api, compare, discover, engine_bridge, finding_context, findings, measure, reach, resolve, source, zones
from studio.engine_bridge import Cancelled
from studio.languages import BY_ID
from studio.meaning import MIN_EMBEDDED, meaning

HOME = Path(__file__).resolve().parent
DATA = HOME / "data"
REPOS = HOME / "repos"
REGISTRY = api.CACHE / "repos.json"
GITHUB = re.compile(r"^(?:https://)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?"
                    r"(?:/(?:tree|commit|releases/tag)/([^\s?#]{1,200}?))?/?(?:[?#]\S*)?$")
# A commit, tag or branch as a person types it: no leading dash (never read as a git option), no "..", no ref syntax like @{ or ^.
REF = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/+-]{1,200}$")
REMOTE = "https://github.com/{owner}/{name}.git"
HISTORY_LOCKS = defaultdict(threading.Lock)
HISTORY_GUARD = threading.Lock()
GIT_SAFE =["-c", "protocol.file.allow=never", "-c", "core.symlinks=false", "-c", "core.hooksPath=/dev/null"]
MIN_FILES = 3           # below this there is no structure to judge
PARSE_FILES_PER_WORKER = 200  # a smaller repository uses fewer parse workers: starting one costs about as much as 200 files
PARSE_CHUNK = 16        # files a parse worker takes at a time: fewer round trips, still smooth progress

STAGES = [
    ("clone", "Fetch"), ("scan", "Filter"), ("parse", "Read code"), ("graph", "Connect"), ("history", "History"),
    ("meaning", "Meaning"), ("safety", "Tests & docs"), ("score", "Score"), ("ai", "Explain"), ("save", "Report"),
]

base = lambda p: p.rsplit("/", 1)[-1]
pct = lambda a, b: round(100 * a / b, 1) if b else 0.0


def config():
    return json.loads((HOME / "config.json").read_text())


# Options arrive from the page: keep every number in a range the pipeline can work with (#69).
LIMITS = {
    "embeddingDim": (16, 3072), "maxCommits": (1, 20_000), "cloneDepth": (2, 20_001), "minLoc": (0, 10_000),
    "maxEmbeddedFiles": (0, 50_000), "aiFindings": (0, 50), "aiDrafts": (0, 50), "snapshotBytes": (0, 50_000_000),
    "neighbours": (1, 50), "misplacedVotes": (1, 50), "perCriterion": (1, 50), "cloneMinTokens": (1, 10_000),
    "cloneMinLines": (1, 10_000), "cognitiveLimit": (1, 1_000), "longFile": (1, 100_000), "longMethod": (1, 10_000),
    "historyMinDays": (0, 3_650),
}
DATE_OPTIONS = ("baselineDate", "aiSince")


def _iso_date(key, value):
    text = str(value).strip()
    if not text:
        return ""
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?", text):
            raise ValueError
        datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{key} must be a date like 2025-02-28") from None
    return text


def options_for(overrides=None):
    cfg = config()
    run, params = dict(cfg["run"]), dict(cfg["params"])
    for key, value in (overrides or {}).items():
        target = run if key in run else params if key in params else None
        if target is None or value is None:
            continue
        kind = type(target[key])
        if kind is bool:
            target[key] = bool(value)
        elif kind is int:
            low, high = LIMITS.get(key, (0, 10**9))
            target[key] = min(high, max(low, int(value)))
        elif kind is float:
            low, high = LIMITS.get(key, (0.0, 1e9))
            target[key] = min(float(high), max(float(low), float(value)))
        elif kind is list:
            target[key] = [str(v)[:200] for v in value][:50]
        elif key in DATE_OPTIONS:
            target[key] = _iso_date(key, value)
        else:
            target[key] = str(value)[:100]
    return {**cfg, "run": run, "params": params}


def write_atomic(path, text):
    """Write via a temporary file and os.replace, so a reader never sees half a file (#69)."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def registry():
    return read_json(REGISTRY, {})


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True, errors="replace").stdout.strip()


def try_git(root, *args):
    try:
        return git(root, *args)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def web_url(remote):
    m = re.search(r"github\.com[:/]+([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", remote or "")
    return f"https://github.com/{m[1]}/{m[2]}" if m else None


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "repo"


def parse_link(url):
    """(owner, name, ref) of a GitHub link; ref is set for .../tree/<ref>, .../commit/<sha> and .../releases/tag/<tag>."""
    m = GITHUB.match((url or "").strip())
    if not m or m[2] in (".", ".."):
        raise ValueError("Paste a GitHub repository link such as https://github.com/owner/name")
    return m[1], m[2], check_ref(m[3]) if m[3] else None


def parse_url(url):
    return parse_link(url)[:2]


def check_ref(ref):
    """A commit, tag or branch name that is safe to hand to git, or ValueError."""
    ref = str(ref or "").strip()
    if not REF.match(ref) or ref.endswith((".lock", "/")):
        raise ValueError("Give a commit, tag or branch, such as 3f2c1ab, v1.2.0 or main.")
    return ref


def _git_env():
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}


def history_mirror(url):
    """A bare clone with every commit, branch and tag of the repository but no file contents (`--filter=tree:0`).

    It is small even for large repositories, answers "which commits exist and when" without the network, and is
    refreshed on every call. A refresh that fails keeps the copy that is there."""
    owner, name, _ = parse_link(url)
    target = api.CACHE / "history" / f"{slugify(owner)}--{slugify(name)}.git"
    with HISTORY_GUARD:
        lock = HISTORY_LOCKS[str(target)]
    with lock:
        fetch = ["git", *GIT_SAFE, "-C", str(target), "fetch", "--quiet", "--force", "--prune", "--filter=tree:0", "origin",
                 "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*"]
        if (target / "HEAD").is_file():
            try:
                subprocess.run(fetch, capture_output=True, env=_git_env(), timeout=900)
            except subprocess.TimeoutExpired:
                pass  # offline or slow: the earlier copy still answers
            return target
        shutil.rmtree(target, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run(["git", *GIT_SAFE, "clone", "--quiet", "--bare", "--filter=tree:0", "--", REMOTE.format(owner=owner, name=name),
                                   str(target)], capture_output=True, text=True, errors="replace", env=_git_env(), timeout=900)
        except subprocess.TimeoutExpired:
            proc = subprocess.CompletedProcess([], 1, "", "timed out after 15 minutes")
        if proc.returncode:
            shutil.rmtree(target, ignore_errors=True)
            raise RuntimeError(f"GitHub did not give the history of {owner}/{name}: is the link right and the repository public? "
                               + proc.stderr.strip()[-200:])
    return target


def timeline(url):
    """Commits per month on the default branch with the newest commit of each month, and per month the commits
    that declare AI assistance (a Co-authored-by trailer naming an AI tool or an AI agent account, as in
    `engine.history.ai_evidence`). The AI count covers every commit of the month, merged branches included."""
    owner, name, _ = parse_link(url)
    root = history_mirror(url)
    months = {}
    rows = try_git(root, "log", "--first-parent", "--format=%H%x09%cs%x09%s", "HEAD").splitlines()
    for row in rows:  # newest first: the first commit seen in a month is its last one
        sha, day, subject = (row.split("\t", 2) + ["", ""])[:3]
        month = months.setdefault(day[:7], {"month": day[:7], "commits": 0, "sha": sha, "date": day, "subject": subject[:120], "ai": 0, "aiTools": []})
        month["commits"] += 1
    first_ai = None
    log = try_git(root, "log", "--no-merges", "--format=%x1e%H%x1f%cs%x1f%an <%ae>%x1f%B", "HEAD")
    for record in log.split("\x1e"):  # newest first, so the last AI commit seen is the earliest one
        parts = record.strip("\n").split("\x1f", 3)
        if len(parts) < 4:
            continue
        sha, day, author, body = parts
        tools = tools_in_commit(author, body)
        if not tools or day[:7] not in months:
            continue
        month = months[day[:7]]
        month["ai"] += 1
        month["aiTools"] = sorted(set(month["aiTools"]) | tools)
        first_ai = {"sha": sha, "date": day, "tools": sorted(tools), "subject": body.split("\n", 1)[0][:120]}
    head = rows[0].split("\t", 2) if rows else ["", "", ""]
    return {"repo": f"{owner}/{name}", "branch": try_git(root, "symbolic-ref", "--short", "HEAD") or None, "commits": len(rows),
            "head": {"sha": head[0], "date": head[1] if len(head) > 1 else ""}, "months": [months[k] for k in sorted(months)],
            "aiCommits": sum(m["ai"] for m in months.values()), "firstAi": first_ai}


def resolve_ref(url, ref):
    """The full commit a commit prefix, tag or branch of the repository stands for, with its date and a short label."""
    owner, name, _ = parse_link(url)
    ref = check_ref(ref)
    root = history_mirror(url)
    sha = try_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise ValueError(f"{ref} is no commit, tag or branch of {owner}/{name} (a commit must be on a branch or tag; give at least 7 characters).")
    day, subject = (try_git(root, "log", "-1", "--format=%cs%x09%s", sha).split("\t", 1) + [""])[:2]
    label = sha[:8] if re.fullmatch(r"[0-9a-f]{4,40}", ref) and sha.startswith(ref) else ref
    return {"sha": sha, "date": day, "subject": subject[:120], "label": label}


def clone(url, cfg, progress, cancelled=lambda: False, sha=None):
    """Fetch the newest commit of the default branch, or the full commit `sha`, with `cloneDepth` commits of history
    before it. The working tree is then exactly that commit, so every later HEAD in the analysis means it."""
    owner, name = parse_url(url)
    # an earlier commit gets a folder of its own: the newest report's code view keeps reading the newest files
    target = REPOS / (f"{slugify(owner)}--{slugify(name)}" + (f"--{sha[:12]}" if sha else ""))
    remote = REMOTE.format(owner=owner, name=name)
    env = _git_env()
    depth = str(max(2, cfg["run"]["cloneDepth"]))
    fresh = not (target / ".git").is_dir()
    if fresh:
        REPOS.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(target, ignore_errors=True)
    if fresh and not sha:
        commands = [["git", *GIT_SAFE, "clone", "--progress", "--depth", depth, "--single-branch", "--no-tags", "--", remote, str(target)]]
    else:
        commands = [["git", "init", "--quiet", str(target)], ["git", "-C", str(target), "remote", "add", "origin", remote]] if fresh else []
        commands += [["git", *GIT_SAFE, "-C", str(target), "fetch", "--progress", "--depth", depth, "--no-tags", "origin", sha or "HEAD"],
                     ["git", *GIT_SAFE, "-C", str(target), "reset", "--hard", "--quiet", "FETCH_HEAD"]]
    for command in commands:
        proc = subprocess.Popen(command, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, env=env)
        buffer, tail = b"", []
        while chunk := proc.stderr.read(256):
            if cancelled():
                proc.kill()
                proc.wait()  # reap the child: no zombie process
                proc.stderr.close()
                if fresh:  # a fresh clone stopped halfway would break the next run (#69)
                    shutil.rmtree(target, ignore_errors=True)
                raise Cancelled()
            buffer += chunk
            *lines, buffer = re.split(rb"[\r\n]", buffer)
            for raw in lines:
                line = raw.decode("utf-8", "replace").strip()
                if line:
                    tail = (tail + [line])[-4:]
                m = re.search(r"(Receiving objects|Resolving deltas|Updating files):\s+(\d+)%", line)
                if m:
                    weight = {"Receiving objects": (0, .7), "Resolving deltas": (.7, .15), "Updating files": (.85, .15)}[m[1]]
                    progress("clone", weight[0] + weight[1] * int(m[2]) / 100, line[:90])
        proc.stderr.close()
        if proc.wait():
            if fresh:
                shutil.rmtree(target, ignore_errors=True)
            raise RuntimeError("git could not fetch the repository: " + " | ".join(tail)[-300:])
    return target


def nice_date(day):
    return f"{day.day} {day.strftime('%b %Y')}"


def history_window(root, max_commits):
    """The time span the history numbers cover, in words a reader can use."""
    stamps = try_git(root, "log", f"-n{max_commits}", "--no-merges", "--format=%cs", "HEAD").split()
    if not stamps:
        return {"commits": 0, "from": None, "to": None, "days": 0, "phrase": "in the analysed history", "span": "no history", "partial": False}
    first, last = date.fromisoformat(min(stamps)), date.fromisoformat(max(stamps))
    days = (last - first).days + 1
    span = ("1 day" if days == 1 else f"{days} days") if days < 60 else f"{round(days / 30.4)} months" if days < 730 else f"{days / 365.25:.1f} years"
    partial = len(stamps) >= max_commits or try_git(root, "rev-parse", "--is-shallow-repository") == "true"
    return {"commits": len(stamps), "from": first.isoformat(), "to": last.isoformat(), "days": days, "span": span, "partial": partial,
            "phrase": f"between {nice_date(first)} and {nice_date(last)}"}


def parse_units(files, progress):
    """One `Unit` per file, or None where it could not be parsed, in input order so the analysis stays deterministic.
    Files are parsed on every core: the work is pure Python walking syntax trees, one file at a time. Workers are spawned,
    never forked, because the server runs this in a thread; a cancelled run drops every file not yet started."""
    workers = min(os.cpu_count() or 1, 1 + len(files) // PARSE_FILES_PER_WORKER)
    pool = ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"))
    units = []
    try:
        for unit in pool.map(source.parse_or_none, files, chunksize=PARSE_CHUNK):
            if len(units) % 100 == 0:
                progress("parse", len(units) / len(files), f"{len(units):,} / {len(files):,} files")
            units.append(unit)
    finally:
        pool.shutdown(cancel_futures=True)
    return units


def module_labels(modules):
    """Short names people recognise; the language is added only when two modules would look the same."""
    kinds = {"java": "Java", "web": "web", "py": "Python", "go": "Go", "rs": "Rust", "cs": "C#", "php": "PHP", "rb": "Ruby",
             "cc": "C/C++", "swift": "Swift", "dart": "Dart"}
    names = Counter(m.split(":", 1)[1] for m in modules)
    return {m: m.split(":", 1)[1] + (f" ({kinds.get(m.split(':', 1)[0], '')})" if names[m.split(':', 1)[1]] > 1 else "") for m in modules}


def top_types(units):
    """Type name -> files that define it as a type of its own (not nested, not a bare namespace)."""
    found = defaultdict(set)
    for path, u in units.items():
        spaces = set(u.namespaces)
        by_owner = defaultdict(set)
        for d in u.decls:
            if d.owner:
                by_owner[d.owner].add(d.kind)
        outer = {d.name for d in u.decls if d.kind == "type" and not d.owner and by_owner.get(d.name) == {"type"} and u.language == "ruby"}
        for d in u.decls:
            if d.kind != "type" or d.name in outer or d.name in spaces:
                continue
            if not d.owner or d.owner in outer:
                key = f"{d.namespace}.{d.name}" if u.language == "csharp" else d.name
                found[(d.name, key if u.language == "csharp" else "")].add(path)
    merged = defaultdict(set)
    for (name, qualified), files in found.items():
        if qualified:          # C#: the same full name in several files is one partial type
            merged[name].add(min(files))
        else:
            merged[name] |= files
    return merged


def _file_graph(paths, graph):
    """File-to-file imports (no self-imports) and the first line that states each one."""
    fg = nx.DiGraph()
    fg.add_nodes_from(paths)
    line_of = {}
    for e in graph.edges:
        if e.source_file != e.target_file:
            fg.add_edge(e.source_file, e.target_file)
            line_of.setdefault((e.source_file, e.target_file), e.import_line)
    return fg, line_of


def _dependents(fg, paths, idx):
    """How many files reach each file through imports, directly or not (one bit set per file, over the condensation)."""
    cond = nx.condensation(fg)
    reach = {}
    for c in nx.topological_sort(cond):
        bits = 0
        for pred in cond.predecessors(c):
            bits |= reach[pred]
        for member in cond.nodes[c]["members"]:
            bits |= 1 << idx[member]
        reach[c] = bits
    return {p: reach[cond.graph["mapping"][p]].bit_count() - 1 for p in paths}


def _module_edges(graph, free):
    """(source module, target module) -> imports (w), rule-breaking ones (bad) and one example import (ex)."""
    medges = {}
    for e in graph.edges:
        if e.source_module != e.target_module:
            example = ((e.source_file, e.target_file) in free, e.source_file, e.import_line, e.target_file)
            x = medges.setdefault((e.source_module, e.target_module), {"w": 0, "bad": 0, "ex": example})
            x["w"] += 1
            x["bad"] += int(bool(e.is_layer_violation or e.is_archunit_violation))
            x["ex"] = min(x["ex"], example)                   # prefer a line that really imports
    return medges


def _loop_through(g, a, b):
    """The circle that the edge a -> b closes in `g`, as [a, b, ..., a], or None."""
    try:
        return [a] + nx.shortest_path(g, b, a)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None


def _hops(loop, level, *, medges, line_of, src, idx):
    """Each step of a circle with the import line that makes it."""
    out = []
    for a, b in zip(loop, loop[1:]):
        if level == "module":
            _, f, line, t = medges[(a, b)]["ex"]
            weight = medges[(a, b)]["w"]
        else:
            f, line, t, weight = a, line_of[(a, b)], b, 1
        text = src.lines(f)
        out.append({"from": a, "to": b, "n": weight, "file": idx[f], "line": line, "target": idx[t],
                    "code": text[line - 1].strip()[:140] if line <= len(text) else ""})
    return out


def _loop_of_cut(g, level, a, b, hops):
    path = _loop_through(g, a, b) if g.has_edge(a, b) else None
    # "cut" names the import the finding asks to remove, so the map can draw it dashed (#71)
    return {"level": level, "hops": hops(path, level), "cut": [a, b]} if path else None


def _ways_back(lg, sccs):
    """File in a circle -> the shortest way its imports lead back to it: the files after it, in order (#93).

    The proof the file page shows next to "in a circle", from the same imports the circles are made of, so a reader can
    follow each hop instead of searching dozens of imports for the one that closes the loop."""
    ways = {}
    for members in sccs:
        inside = set(members)
        for start in members:
            came, frontier = {start: None}, [start]
            while frontier and start not in ways:
                ahead = []
                for a in frontier:
                    for b in sorted(lg.successors(a)):
                        if b == start:
                            way = [a]
                            while came[way[-1]] is not None:
                                way.append(came[way[-1]])
                            ways[start] = way[::-1][1:]
                            break
                        if b in inside and b not in came:
                            came[b] = a
                            ahead.append(b)
                    if start in ways:
                        break
                frontier = ahead
    return ways


def _cycle_after(pairs, *, paths, lg, module_of, n):
    """(% of files in a circle, modules in a circle) once these imports are gone."""
    gone = set(pairs)
    g = nx.DiGraph()
    g.add_nodes_from(paths)
    g.add_edges_from(e for e in lg.edges if e not in gone)
    files = sum(len(c) for c in nx.strongly_connected_components(g) if len(c) > 1)
    h = nx.DiGraph()
    h.add_edges_from((module_of[a], module_of[b]) for a, b in g.edges if module_of[a] != module_of[b])
    return pct(files, n), sum(len(c) for c in nx.strongly_connected_components(h) if len(c) > 1)


def border_modules(module_of):
    """Modules as the border criteria judge them: one-file modules that share a folder count as that folder (#93).
    A flat package split into one module per file (`studio/api.py`, `studio/server.py`) has no inside of its own,
    so judging it file by file would call every import between its files a border crossing."""
    sizes = Counter(module_of.values())
    parent = {m: m.rsplit("/", 1)[0] for m in sizes if "/" in m}
    lone = Counter(parent[m] for m, k in sizes.items() if k == 1 and m in parent)
    return {p: parent[m] if sizes[m] == 1 and lone[parent.get(m)] > 1 else m for p, m in module_of.items()}


def _recompute(moves, *, module_of, ug, fg, has_edges, q_best):
    """Cohesion and modularity if files moved to other modules."""
    assigned = border_modules({**module_of, **moves})
    groups = defaultdict(set)
    for p, m in assigned.items():
        groups[m].add(p)
    q = nx.community.modularity(ug, list(groups.values())) if has_edges else 0
    stay = sum(1 for a, b in fg.edges if assigned[a] == assigned[b])
    return {"modularity": max(0, round(100 * q / q_best)) if q_best > 0 else None, "cohesion": pct(stay, fg.number_of_edges())}


def _module_loop_examples(msccs, medges, lmg, hops, limit=10):
    """Up to `limit` short circles (3 to 6 modules) inside the tangled module groups, the weakest link first."""
    examples, seen = [], set()
    for scc in msccs:
        inside = sorted(((k, v) for k, v in medges.items() if lmg.has_edge(*k) and k[0] in scc and k[1] in scc), key=lambda kv: (kv[1]["w"], kv[0]))
        for (a, b), _ in inside:
            loop = _loop_through(lmg, a, b)
            if loop and 3 <= len(loop) - 1 <= 6 and frozenset(loop) not in seen:
                seen.add(frozenset(loop))
                examples.append(hops(loop, "module"))
            if len(examples) >= limit:
                return examples
    return examples


def _loop_examples(msccs, medges, lmg, lg, sccs, hops):
    """Circles to show: short module circles, then module pairs that import each other, else circles between files."""
    examples = _module_loop_examples(msccs, medges, lmg, hops)
    for a, b in sorted((a, b) for (a, b) in lmg.edges if a < b and lmg.has_edge(b, a))[: max(0, 12 - len(examples))]:
        examples.append(hops([a, b, a], "module"))
    if examples:
        return examples
    for scc in sccs[:8]:                              # one module only: show circles between files
        a = scc[0]
        b = next((t for t in sorted(lg.successors(a)) if t in scc), None)
        found_loop = _loop_through(lg, a, b) if b else None
        if found_loop and len(found_loop) <= 8:
            examples.append(hops(found_loop, "file"))
    return examples


def _commit_rows(history):
    """Per file its commits ([day, subject], newest first) and what changed with it; commits per month."""
    months = {}
    commits, together = defaultdict(list), defaultdict(list)
    for _, path, h, stamp, message, others in history.commit_rows:
        months[h] = stamp[:7]
        commits[path].append([stamp[:10], message[:120]])
        together[path].append((stamp[:10], message[:120], set(others)))
    for rows in commits.values():
        rows.sort(reverse=True)
    for rows in together.values():
        rows.sort(key=lambda r: r[:2], reverse=True)
    return commits, together, sorted(Counter(months.values()).items())


def _evolution(root, run, window, idx, notes, progress):
    """The before/after comparison against `baselineDate`, or None (a note says why when the commit is too old)."""
    baseline = run.get("baselineDate")
    if not baseline:
        return None
    head_day = try_git(root, "log", "-1", "--format=%cs", "HEAD")
    if head_day and head_day <= baseline:
        notes.append(f"The analysed commit is from {head_day}, not after the baseline date {baseline}, so there is no before/after comparison.")
        return None
    if window["commits"] < 5:
        return None
    progress("history", .65, f"comparing against {baseline}")
    return engine_bridge.extract_snapshot_evolution(
        root, baseline, idx, run["maxCommits"],
        # progress() raises Cancelled when the user cancelled the run
        cancelled=lambda: progress("history", .7, f"analysing {baseline} and HEAD the same way") or False)


SCRIPT_SRC = re.compile(r"""<script\b[^>]*\bsrc\s*=\s*["']([^"'#?]+)""", re.I)
BROWSER_TEST = re.compile(r"\b(page\.goto|cy\.visit|browser\.url|playwright|puppeteer)\b")


def _page_scripts(root, paths):
    """HTML page -> the analysed scripts it loads with `<script src>`; such a script is imported by no file at all."""
    known, pages = set(paths), {}
    for rel in discover.tracked_files(root):
        if not rel.endswith((".html", ".htm")) or discover.never_read(rel.split("/")[:-1]):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        folder = PurePosixPath(rel).parent
        scripts = {posixpath.normpath(str(folder / src.strip())) if not src.startswith("/") else src.lstrip("/")
                   for src in SCRIPT_SRC.findall(text) if "//" not in src}
        if scripts & known:
            pages[rel] = sorted(scripts & known)
    return pages


def _browser_reach(test_units, pages):
    """Script -> the browser tests that open its page: a test that drives the page in a browser (Playwright, Cypress,
    Puppeteer) exercises every script the page loads, though it imports none of them (#93). A page counts for the browser
    tests in the same top folder, so one app's tests never vouch for another app's page."""
    top = lambda rel: rel.split("/", 1)[0]
    reach = defaultdict(set)
    for u in test_units:
        try:
            text = u.parsed.source.abs_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not BROWSER_TEST.search(text):
            continue
        for page, scripts in pages.items():
            if top(page) == top(u.path):
                for script in scripts:
                    reach[script].add(u.path)
    return reach


def _test_reach(test_units, units, paths, root, source_edges):
    """Which tests reach each file (directly, through re-exports, through the code they call, a C header, or tests
    inside the file itself), and how much of it each uses. `source_edges` are the dependencies between source files."""
    tests = {u.path: u for u in test_units}
    tested_by = defaultdict(set)
    imports = defaultdict(set)                                  # test -> the source files it imports and uses itself
    called = {}
    if tests:
        test_result = resolve.resolve(list(tests.values()), list(units.values()), root)
        extra = resolve.through_reexports(test_result.edges, list(tests.values()), list(units.values()), root)
        test_edges = [(a, b) for a, b in [*test_result.edges, *extra] if a in tests]
        for a, b in test_edges:
            tested_by[b].add(a)
        for a, b in test_result.edges:                          # imported and used by name, not through loose re-exports
            if a in tests and compare.used_names(tests[a], units[b]):
                imports[a].add(b)
        called = reach.symbol_reach(tests, units, source_edges, test_edges)    # e.g. a package front door's functions
        for p, by_test in called.items():
            tested_by[p].update(by_test)
        stems = defaultdict(list)
        for p in paths:
            stems[p.rsplit(".", 1)[0]].append(p)
        for header, users in list(tested_by.items()):      # a C test includes the header, the code sits beside it
            if units[header].language in ("c", "cpp") and header.rsplit(".", 1)[-1].startswith("h"):
                for sibling in stems[header.rsplit(".", 1)[0]]:
                    tested_by[sibling] |= users
    for p, u in units.items():
        if u.inline_tests:
            tested_by[p].add(p)
    for script, browser_tests in _browser_reach(test_units, _page_scripts(root, paths)).items():
        tested_by[script] |= browser_tests
    tested_by = {p: sorted(v) for p, v in tested_by.items()}
    test_names = {t: {} for t in tests}                       # how much of each file a test mentions
    checked = defaultdict(set)                                  # file -> its names some test uses or calls into
    for p, users in tested_by.items():
        for t in users:
            if t in tests:
                names = set(compare.used_names(tests[t], units[p])) | called.get(p, {}).get(t, set())
                checked[p] |= names
                test_names[t][p] = len(names)
    return tests, tested_by, test_names, dict(imports), dict(checked)


def _rule_flows(comparison, label, units):
    """Rule-breaking imports grouped by rule and direction: declared rules between modules first, then layer conventions."""
    flows = []
    by_flow = defaultdict(list)
    for v in comparison.violations:
        r, e = v.rule, v.edge
        # a declared rule is about modules; a layering convention is about layers
        a = label[e.source_module] if v.declared else units[e.source_file].parsed.source.layer
        b = label[e.target_module] if v.declared else units[e.target_file].parsed.source.layer
        by_flow[(r.name, r.message, bool(v.declared), a, b)].append(e)
    for (name, message, is_declared, a, b), edges in sorted(by_flow.items(), key=lambda kv: (not kv[0][2], -len(kv[1]), kv[0])):
        flows.append({"rule": name, "message": message, "declared": is_declared, "from": a, "to": b,
                      "edges": sorted(edges, key=lambda e: (e.source_file, e.import_line))})
    return flows


def _module_row(m, ps, *, module_of, fg, units, label, mcyc, tested_by, about, too_hard, churn, dup_lines, same, idx):
    """One module's size, links, circle, test and comment coverage, hard files, churn, copies and (with embeddings) likeness."""
    inside = sum(1 for p in ps for t in fg.successors(p) if module_of[t] == m)
    outside = sum(1 for p in ps for t in fg.successors(p) if module_of[t] != m) + sum(1 for p in ps for s in fg.predecessors(p) if module_of[s] != m)
    loc = sum(units[p].parsed.loc for p in ps)
    testable = [p for p in ps if units[p].fns]
    declaring = [p for p in ps if units[p].decls]
    row = {"id": m, "name": label[m], "loc": loc, "files": len(ps), "cycle": mcyc.get(m, 0), "inside": inside, "outside": outside,
           "cohesion": pct(inside, inside + outside), "tested": pct(sum(p in tested_by for p in testable), len(testable)),
           "docs": pct(sum(bool(about[p]) for p in declaring), len(declaring)), "complex": pct(sum(too_hard(p) for p in ps), len(ps)),
           "churn": sum(churn.get(p, 0) for p in ps), "dup": pct(sum(dup_lines[p] for p in ps), loc),
           "zone": zones.module_zone([(units[p].parsed.source.layer, units[p].parsed.loc) for p in ps])}
    if same is not None:
        embedded = [idx[p] for p in ps if idx[p] in same]
        row["alike"] = pct(sum(same[i] for i in embedded), len(embedded)) if embedded else None
    return row


def analyse(root, cfg, progress, usage, on_metrics=None):
    started = time.time()
    run, par = cfg["run"], cfg["params"]
    notes = []
    emit = on_metrics or (lambda **kw: None)
    progress("scan", 0, "walking the tree")
    tracked_count = len(discover.tracked_files(root))
    emit(trackedFiles=tracked_count)
    found = discover.discover(root, run["exclude"], cfg["embedding"]["maxDocs"])
    if len(found["sources"]) < MIN_FILES:
        other = ", ".join(f"{name} ({lines:,} lines)" for name, lines in sorted(found["other"].items(), key=lambda kv: -kv[1])[:4])
        raise RuntimeError(f"Only {len(found['sources'])} source files in a supported language were found. "
                           + (f"Found code we cannot analyse yet: {other}." if other else "The repository seems to contain no program code."))
    source_tokens = estimate_tokens(found["sources"])
    emit(trackedFiles=max(tracked_count, len(found["sources"]) + len(found["tests"])),
         sourceFiles=len(found["sources"]), testFiles=len(found["tests"]), docFiles=len(found["docs"]),
         sourceTokens=source_tokens)
    progress("scan", 1, f"{len(found['sources']):,} source files, {len(found['tests']):,} tests")

    parsed_files = parse_units(found["sources"] + found["tests"], progress)
    source_units = [u for u in parsed_files[:len(found["sources"])] if u is not None]
    test_units = [u for u in parsed_files[len(found["sources"]):] if u is not None]
    units = {u.path: u for u in sorted(source_units, key=lambda u: u.path)}
    engine_bridge.link_parsed(units)
    if unparsed := sum(u is None for u in parsed_files):
        notes.append(f"{unparsed} files could not be parsed and are left out.")
    paths = list(units)
    idx = {p: i for i, p in enumerate(paths)}
    n = len(paths)
    parsed = [units[p].parsed for p in paths]
    total_loc_parsed = sum(p.loc for p in parsed)
    src = measure.Source(units.values())
    methods = [f for p in paths for f in units[p].fns]
    emit(loc=total_loc_parsed, methods=len(methods))
    progress("parse", 1, f"{n:,} files, {len(methods):,} methods")

    progress("graph", .05, "resolving imports")
    resolved = resolve.resolve(list(units.values()), list(units.values()), root)
    # a name imported through a package front door (`from pkg import X`, X declared in pkg/x.py) links to pkg/x.py
    reexported = resolve.through_reexports(resolved.edges, list(units.values()), list(units.values()), root)
    reexport_targets = defaultdict(set)
    for a, b in reexported:
        reexport_targets[a].add(b)
    graph = resolve.analysis(list(units.values()), resolved)
    docs = found["docs"]
    rules = IntendedContext(config_files=found["rules"], doc_files=[p for _, p in docs])
    intended = build_intended_graph(root, parsed, rules, actual=graph)
    comparison = compare_architectures(intended, graph)
    fg, line_of = _file_graph(paths, graph)
    module_of ={p: units[p].parsed.source.module for p in paths}
    modules = sorted(set(module_of.values()))
    midx = {m: i for i, m in enumerate(modules)}
    label = module_labels(modules)
    provenance = engine_bridge.build_rule_provenance(root, found["rules"], intended, comparison, midx)

    progress("graph", .35, "modules and communities")
    ug = fg.to_undirected()
    border = border_modules(module_of)
    declared = [{p for p in paths if border[p] == m} for m in sorted(set(border.values()))]
    has_edges = ug.number_of_edges() > 0
    q_declared = nx.community.modularity(ug, declared) if has_edges else 0
    communities = sorted(nx.community.louvain_communities(ug, seed=0), key=lambda c: (-len(c), min(c)))
    q_best = nx.community.modularity(ug, communities) if has_edges else 0
    community_of = {p: i for i, c in enumerate(communities) for p in c}
    progress("graph", .65, "ripple effects and circles")
    rank = nx.pagerank(fg, alpha=0.85)
    dependents = _dependents(fg, paths, idx)
    stated = resolved.stated()                        # circles only count where an import states the dependency
    loop_graph = resolve.analysis(list(units.values()), stated)
    lg = loop_graph.file_graph
    sccs = sorted((sorted(c) for c in nx.strongly_connected_components(lg) if len(c) > 1), key=lambda c: (-len(c), c))
    in_cycle = {p: i + 1 for i, c in enumerate(sccs) for p in c}
    ways_back = _ways_back(lg, sccs)
    medges = _module_edges(graph, resolved.free)
    lmg = loop_graph.module_graph
    msccs = sorted((sorted(c) for c in nx.strongly_connected_components(lmg) if len(c) > 1), key=lambda c: (-len(c), c))
    mcyc = {m: i + 1 for i, c in enumerate(msccs) for m in c}

    hops = partial(_hops, medges=medges, line_of=line_of, src=src, idx=idx)
    make_loop = lambda level, a, b: _loop_of_cut(lmg if level == "module" else lg, level, a, b, hops)
    cycle_after = partial(_cycle_after, paths=paths, lg=lg, module_of=module_of, n=n)
    inner = sum(1 for a, b in fg.edges if border[a] == border[b])
    recompute = partial(_recompute, module_of=module_of, ug=ug, fg=fg, has_edges=has_edges, q_best=q_best)
    examples = _loop_examples(msccs, medges, lmg, lg, sccs, hops)
    emit(imports=fg.number_of_edges(), modules=len(modules), rules=len(provenance["rules"]), cycles=len(sccs))
    progress("graph", 1, f"{fg.number_of_edges():,} imports, {len(sccs)} circles")

    progress("history", .1, f"reading up to {run['maxCommits']:,} commits")
    history = analyze_git_history(root, set(paths), set(), snapshot="HEAD", max_commits=run["maxCommits"])
    window = history_window(root, run["maxCommits"])
    churn, lines_changed = history.file_churn, history.file_lines_changed
    links = set(fg.edges) | set(reexported)            # an import through a package front door is an import too
    linked = lambda c: (c.file_a, c.file_b) in links or (c.file_b, c.file_a) in links
    pairs = sorted(history.cochange_pairs, key=lambda c: (-c.shared_commits * c.confidence, c.file_a, c.file_b))
    # files of two languages that cannot import each other (a Python server and the JavaScript page reading its JSON)
    # share a data contract, not a missing import: nothing in the code could make that link visible (#93)
    family = lambda p: BY_ID[units[p].language].family
    hidden = [c for c in pairs if not linked(c) and module_of[c.file_a] != module_of[c.file_b] and family(c.file_a) == family(c.file_b)]
    commits, together, monthly = _commit_rows(history)
    ai_evidence = engine_bridge.extract_ai_evidence(root, run.get("aiSince", ""), paths, idx) if window["commits"] else None
    evolution = _evolution(root, run, window, idx, notes, progress)
    emit(commits=window["commits"], aiCommits=ai_evidence["aiCommits"] if ai_evidence else 0)
    progress("history", 1, f"{window['commits']:,} commits over {window['span']}")

    progress("safety", .05, "following test imports")
    tests, tested_by, test_names, test_imports, checked = _test_reach(test_units, units, paths, root, [*resolved.edges, *reexported])
    # a test that imports both files of a pair already fails when they disagree (a round trip, for example)
    guarded = [c for c in hidden if any(c.file_a in used and c.file_b in used for used in test_imports.values())]
    hidden = [c for c in hidden if c not in guarded]
    about = {p: units[p].about for p in paths}
    progress("safety", 1, f"{len(tests):,} test files, {len(docs):,} documents")

    sem = None
    if run["meaning"]:
        sem = meaning(units, paths, module_of, fg, docs, src, cfg, usage, progress)
        if sem:
            emit(vectors=sem["embedded"] + sem["embeddedMethods"] + len(sem["chunks"]))
            progress("meaning", 1, f"{sem['embedded']:,} files embedded")
        else:
            notes.append(f"Fewer than {MIN_EMBEDDED} files match the embedding filters, so there is no meaning map.")
    commit_topics = engine_bridge.extract_commit_topics(root, history, parsed, graph, paths, idx, cfg, usage) if history.commits else None
    progress("meaning", 1, "done" if sem else "skipped")

    # ---- scores ----
    progress("score", .1, "fifteen criteria")
    total_loc = sum(p.loc for p in parsed)
    limit = par["cognitiveLimit"]
    over = [m for m in methods if m["cog"] > limit]
    worst_cog = Counter()
    for m in methods:
        worst_cog[m["file"]] = max(worst_cog[m["file"]], m["cog"])
    groups = measure.clone_groups(methods, par["cloneMinTokens"], par["cloneMinLines"])
    dup_lines = Counter()
    for g in groups:
        for m in g[1:]:
            dup_lines[m["file"]] += m["loc"]
    clone_files = {m["file"] for g in groups for m in g}
    types = top_types(units)
    repeated = sorted(((name, sorted(ps)) for name, ps in types.items() if len(ps) > 1), key=lambda kv: (-len(kv[1]), kv[0]))
    wide = [p for p in paths if dependents[p] >= par["blastShare"] / 100 * n]
    long_files = [p for p in paths if units[p].parsed.loc > par["longFile"]]
    long_methods = sum(m["loc"] > par["longMethod"] for m in methods)
    risky = [p for p in paths if churn.get(p, 0) >= par["hotChurn"] and worst_cog[p] > limit]
    stated_rules = [r for r in intended.rules if r.enforced and r.active and r.declared]
    flows = _rule_flows(comparison, label, units)

    mods = [_module_row(m, [p for p in paths if module_of[p] == m], module_of=module_of, fg=fg, units=units, label=label, mcyc=mcyc,
                        tested_by=tested_by, about=about, too_hard=lambda p: worst_cog[p] > limit, churn=churn, dup_lines=dup_lines,
                        same=sem["same"] if sem else None, idx=idx) for m in modules]
    loose = sorted((m for m in mods if m["files"] >= 5 and m["inside"] + m["outside"] >= 8 and m["cohesion"] < 60), key=lambda m: (m["cohesion"], m["id"]))

    def bins(values, edges):
        counts = [0] * len(edges)
        for v in values:
            at = 0
            while at + 1 < len(edges) and v >= edges[at + 1]:
                at += 1
            counts[at] += 1
        return {"edges": edges, "counts": counts}

    criteria = {}

    def put(key, value, why, **extra):
        criteria[key] = {"key": key, "value": value, "why": why, **extra}

    ratio = max(0, round(100 * q_declared / q_best)) if q_best > 0 else None
    split = len(declared) >= 3 and has_edges
    if split:
        put("modularity", ratio, f"Your folders reach {ratio}% of the separation that is possible with these imports "
            f"(modularity {q_declared:.2f} of {q_best:.2f}).",
            stats={"declared": round(q_declared, 3), "best": round(q_best, 3), "communities": len(communities), "modules": len(declared)})
        put("cohesion", pct(inner, fg.number_of_edges()),
            f"{inner:,} of {fg.number_of_edges():,} imports stay inside their own module."
            + (f" By meaning, {pct(sum(sem['same'].values()), len(sem['same']))}% of each file's most similar files are in its module." if sem else ""))
    else:
        reason = f"The code has {len(declared)} module{'s' if len(declared) != 1 else ''}; borders can be judged from 3 modules on."
        for key in ("modularity", "cohesion"):
            put(key, None, reason)
    if n >= par["blastMinFiles"]:
        put("blast", pct(len(wide), n), f"{len(wide):,} of {n:,} files can affect at least {par['blastShare']}% of the code when they change.")
    else:
        put("blast", None, f"Only {n} files: in a project this small any shared file reaches much of it. Judged from {par['blastMinFiles']} files.")
    shared_scope = ("Links that come with the language (files of one Go package or Swift module, a Rust module using its own "
                    "sub-modules) are not counted: a circle made of them is not a design problem.")
    if stated.edges:
        why = (f"{len(in_cycle):,} of {n:,} files are part of a circle ({len(sccs)} circle{'s' if len(sccs) != 1 else ''}, "
               f"the largest with {len(sccs[0]) if sccs else 0} files)." + (f" {shared_scope}" if resolved.free else ""))
    else:
        why = f"Nothing to judge. {shared_scope}" if has_edges else "No imports between files were found."
    put("cycles", pct(len(in_cycle), n) if stated.edges else None, why,
        stats={"loops": len(sccs), "largest": len(sccs[0]) if sccs else 0, "modules": len(mcyc)})
    rule_stats = {key: provenance[key] for key in ("rules", "sources", "providers", "documented", "unreadable")}
    if stated_rules:
        broken = sum(v.declared is not None for v in comparison.violations)
        put("intended", round(100 * broken / max(1, fg.number_of_edges()), 2),
            f"{broken:,} imports break one of {len(stated_rules)} enforceable rules stated by the project.",
            stats=rule_stats)
    else:
        one_way = sorted(((x["w"], label[b], label[a]) for (a, b), x in medges.items() if (b, a) not in medges and x["w"] >= 3), reverse=True)[:5]
        put("intended", None, "No enforceable architecture rules stated by the project were found."
            + (" Write down the ones below so they stay true." if one_way else ""),
            stats=rule_stats,
            suggest=[f"“{low} must not import {high}” holds today ({count} imports go only the other way)." for count, high, low in one_way])
    put("duplication", pct(sum(dup_lines.values()), total_loc), f"{sum(dup_lines.values()):,} of {total_loc:,} lines are extra copies "
        f"({len(groups):,} group{'s' if len(groups) != 1 else ''} of copied methods).", stats={"groups": len(groups), "lines": sum(dup_lines.values())})
    put("cognitive", pct(len(over), len(methods)) if methods else None, f"{len(over):,} of {len(methods):,} methods are harder than the limit of {limit}.",
        stats={"histogram": bins([m["cog"] for m in methods], [0, 1, 4, 8, limit + 1, 2 * limit + 1, 4 * limit + 1]), "limit": limit})
    if sem and sem["checked"]:
        put("divergence", pct(len(sem["outliers"]), sem["checked"]),
            f"{len(sem['outliers'])} of {sem['checked']:,} checked methods diverge semantically from their class "
            f"(cosine distance > {par['outlierDistance']} and > {par['outlierSigma']} SD above class mean).",
            stats={"checked": sem["checked"]})
    else:
        put("divergence", None, "Needs a run with embeddings and classes with at least six methods.")
    testable = [p for p in paths if units[p].fns]
    covered = sum(p in tested_by for p in testable)
    put("tests", pct(covered, len(testable)) if testable else None,
        f"{covered:,} of {len(testable):,} files with code are used by at least one of {len(tests):,} test files. Tests are not run." if testable
        else "No files with functions were found.")
    declaring = [p for p in paths if units[p].decls]
    named = sum(1 for p in declaring if about[p])
    put("docs", pct(named, len(declaring)) if declaring else None, f"{named:,} of {len(declaring):,} files have a comment saying what they are for. "
        f"{len(docs):,} documentation file{'s' if len(docs) != 1 else ''} exist{'s' if len(docs) == 1 else ''}.")
    put("length", pct(len(long_files), n), f"{len(long_files):,} of {n:,} files are over {par['longFile']} lines; {long_methods:,} methods are over {par['longMethod']}.",
        stats={"histogram": bins([p.loc for p in parsed], [0, 50, 100, 200, par["longFile"] + 1, 2 * par["longFile"] + 1]), "limit": par["longFile"]})
    put("truth", pct(len(repeated), len(types)) if types else None,
        f"{len(repeated):,} of {len(types):,} type names are used for more than one definition." if types else "No named types were found.")
    if sem and split:
        put("drift", pct(len(sem["misplaced"]), sem["embedded"]), f"{len(sem['misplaced'])} of {sem['embedded']:,} files look like they belong to another module.")
    else:
        put("drift", None, "Needs a run with embeddings and at least 3 modules.")
    # a day of hackathon commits touches every file again and again: churn and co-change say nothing yet (#93)
    young = window["days"] < par["historyMinDays"]
    if window["commits"] >= 20 and not young and churn:
        put("churn", pct(len(risky), n), f"{len(risky)} files are hard to read and were changed {par['hotChurn']} or more times {window['phrase']}.")
        partnered = {p for c in hidden for p in (c.file_a, c.file_b)}
        put("hidden", pct(len(partnered), n),
            f"{len(partnered):,} of {n:,} files keep changing together with a file in another module that nothing connects them to "
            f"({len(hidden):,} pair{'s' if len(hidden) != 1 else ''}, {window['phrase']}).",
            stats={"pairs": len(pairs), "linked": sum(linked(c) for c in pairs), "tested": len(guarded), "hidden": len(hidden)})
    else:
        reason = (f"Only {window['commits']} commits are available; at least 20 are needed." if window["commits"] < 20
                  else f"The history covers {window['span']}; change patterns are judged from {par['historyMinDays']} days on.")
        put("churn", None, reason)
        put("hidden", None, reason)

    context = finding_context.Context(
        units=units, fg=fg, line_of=line_of, module_of=module_of, label=label, dependents=dependents, churn=churn,
        lines_changed=lines_changed, window=window, commits=commits, together=together, src=src, methods=methods, params=par,
        criteria=criteria, graph=loop_graph, rank=rank, flows=flows, tested_by=tested_by, test_names=test_names, tested_names=checked,
        reexports=reexport_targets, typed=resolved.typed, clones=groups, repeated=repeated,
        type_files=types, loose=loose, hidden=hidden, outliers=sem["outliers"] if sem else [], checked=sem["checked"] if sem else 0,
        misplaced=sem["misplaced"] if sem else [], embedded=sem["embedded"] if sem else 0, cycle_after=cycle_after,
        recompute=recompute, module_loop=lambda a, b: make_loop("module", a, b), file_loop=lambda a, b: make_loop("file", a, b))
    found_actions = findings.build(context)
    emit(findings=len(found_actions), criteriaMeasured=sum(1 for c in criteria.values() if c["value"] is not None))
    progress("score", 1, f"{len(found_actions)} concrete actions")

    doc_gaps = []
    if sem and sem["chunks"]:
        for i, p in enumerate(paths):
            rel = sem["related"][i]
            if not rel or (dependents[p] < 2 and units[p].parsed.loc < 100):
                continue
            mentioned = any(r[2] for r in rel)
            best = max(rel, key=lambda r: r[1])
            score = (1 + dependents[p]) * log1p(units[p].parsed.loc) * max(0, 1 - best[1]) * (0.45 if mentioned else 1) * (0.6 if about[p] else 1)
            doc_gaps.append({"file": i, "sim": best[1], "chunk": best[0], "mentioned": mentioned, "comment": bool(about[p]), "score": round(score, 1)})
        doc_gaps.sort(key=lambda g: (-g["score"], g["file"]))

    rules_flows = [{**{k: f[k] for k in ("rule", "message", "declared", "from", "to")}, "n": len(f["edges"]),
                    "examples": [[idx[e.source_file], e.import_line, idx[e.target_file]] for e in f["edges"][:12]]} for f in flows[:40]]
    stable = json.dumps([[c, criteria[c]["value"]] for c in sorted(criteria)] + sorted(f["id"] for f in found_actions))
    languages = Counter()
    for u in units.values():
        languages[u.language] += u.parsed.loc
    core = {
        "criteria": criteria,
        "modules": mods,
        "zones": list(zones.ZONES),
        "medges": [[midx[a], midx[b], x["w"], x["bad"]] for (a, b), x in sorted(medges.items())],
        "files": {
            "path": paths,
            "mod": [midx[module_of[p]] for p in paths],
            "lang": [units[p].language for p in paths],
            "layer": [units[p].parsed.source.layer for p in paths],
            "loc": [units[p].parsed.loc for p in paths],
            "dep": [dependents[p] for p in paths],
            "rank": [round(1000 * rank[p], 3) for p in paths],
            "churn": [churn.get(p, 0) for p in paths],
            "changed": [lines_changed.get(p, 0) for p in paths],
            "cog": [worst_cog[p] for p in paths],
            "test": [len(tested_by.get(p, ())) for p in paths],
            "doc": [int(bool(about[p])) for p in paths],
            "dup": [int(p in clone_files) for p in paths],
            "cycle": [in_cycle.get(p, 0) for p in paths],
            "back": [[idx[q] for q in ways_back.get(p, [])] for p in paths],
            "community": [community_of[p] for p in paths],
            "testable": [int(bool(units[p].fns)) for p in paths],
            "declares": [int(bool(units[p].decls)) for p in paths],
        },
        "edges": sorted([idx[a], idx[b], line_of[(a, b)]] for a, b in fg.edges),
        "loops": examples,
        "flows": rules_flows,
        "intendedEdges": provenance["intendedEdges"],
        "findings": found_actions,
        "cochange": [[idx[c.file_a], idx[c.file_b], c.shared_commits, round(c.confidence, 2), int(linked(c))] for c in pairs[:600]],
        "monthly": monthly,
        "window": window,
        "commitTopics": commit_topics,
        "aiEvidence": ai_evidence,
        "evolution": evolution,
    }
    detail = {"about": [about[p] for p in paths],
              "tests": [tested_by.get(p, [])[:6] for p in paths],
              "commits": [commits.get(p, [])[:6] for p in paths],
              # [name, start line, lines of code, difficulty or None for a type, end line (#37)]
              "symbols": [sorted([[c.name, c.start_line, c.loc, None, c.end_line] for c in units[p].parsed.classes]
                                 + [[m["name"] + "()", m["start"], m["loc"], m["cog"], m.get("end", m["start"] + max(1, m["loc"]) - 1)]
                                    for m in units[p].fns], key=lambda s: s[1]) for p in paths],
              "uses": {f"{idx[a]}>{idx[b]}": names for a, b in fg.edges if (names := list(compare.used_names(units[a], units[b]))[:6])}}
    if sem:
        core["files"].update({"x": sem["x"], "y": sem["y"], "cluster": sem["cluster"]})
        core.update({"topics": sem["topicNames"], "bridges": sem["bridges"], "docGaps": doc_gaps[:60],
                     "misplaced": [{k: m[k] for k in ("file", "to", "similar", "links")} for m in sem["misplaced"]]})
        used = sorted({r[0] for row in sem["related"] for r in row} | {g["chunk"] for g in doc_gaps[:60]})
        remap = {c: i for i, c in enumerate(used)}
        detail.update({
            "near": sem["near"], "nearType": sem["nearType"],
            "related": [[[remap[c], s, named_] for c, s, named_ in row] for row in sem["related"]],
            "chunks": [{**sem["chunks"][c], "text": sem["chunks"][c]["text"][:520]} for c in used],
        })
        for g in core["docGaps"]:
            g["chunk"] = remap[g["chunk"]]

    code = snapshot_code(units, src, line_of, paths, core, cfg["run"]["snapshotBytes"])
    coverage = {"languages": [{"id": k, "title": BY_ID[k].title, "lines": v, "files": sum(u.language == k for u in units.values())}
                              for k, v in languages.most_common()],
                "tests": len(tests), "skipped": found["skipped"], "unsupported": found["other"]}
    meta = {"files": n, "loc": total_loc, "modules": len(modules), "methods": len(methods), "imports": fg.number_of_edges(),
            "tests": len(tests), "docs": len(docs), "commits": window["commits"], "resolution": graph.import_resolution,
            "coverage": coverage, "embedded": sem["embedded"] if sem else 0, "embeddedMethods": sem["embeddedMethods"] if sem else 0,
            "docSections": len(sem["chunks"]) if sem else 0, "sourceTokens": source_tokens,
            "trackedFiles": max(tracked_count, n + len(tests)), "rulesChecked": len(provenance["rules"]),
            "hash": hashlib.sha256(stable.encode()).hexdigest()[:12], "seconds": round(time.time() - started, 1), "notes": notes}
    return (meta, core, detail, code,
            (([paths[i] for i in sem["vectors"][0]], sem["vectors"][1]) if sem else None),
            (units, line_of),
            (parsed, graph, history, intended, comparison))


def snapshot_code(units, src, line_of, paths, core, budget):
    """Whole sources and comparisons for the places the report points at, so that a copy of the page
    without the local server can still show them. The local server serves every other file on demand."""
    out = {"files": {}, "compare": {}}
    spent = 0

    def keep_optional(path):
        nonlocal spent
        if path in out["files"]:
            return True
        text = src.text(path)
        size = len(text.encode("utf-8"))
        if size > 120_000 or spent + size > budget:
            return False
        out["files"][path] = text
        spent += size
        return True

    for finding in core["findings"]:
        required = [paths[index] for index in finding["files"]]
        required.extend(block["file"] for block in finding["code"])
        for path in required:
            if path not in out["files"]:
                out["files"][path] = src.text(path)

    pairs = [f["pair"] for f in core["findings"] if f.get("pair")]
    edges = {(a, b) for a, b, _ in core["edges"]}
    pairs += sorted([a, b] for a, b in edges if a < b and (b, a) in edges)[:12]
    for a, b in pairs:
        pa, pb = paths[a], paths[b]
        if keep_optional(pa) and keep_optional(pb):
            out["compare"][f"{a}|{b}"] = compare.compare(units[pa], units[pb], src.lines(pa), src.lines(pb), line_of)
    return out


def explain(core, code_of, cfg, usage, progress):
    """Words only: module purposes, topic names, comment drafts and a diagnosis for the findings the page opens with."""
    f = core["files"]
    name = lambda i: base(f["path"][i])
    by_rank = sorted(range(len(f["path"])), key=lambda i: (-f["rank"][i], i))
    progress("ai", .05, "describing modules")
    facts = {}
    for m, mod in enumerate(core["modules"][:160]):
        facts[mod["id"]] = {"files": mod["files"], "central_files": [name(i) for i in by_rank if f["mod"][i] == m][:8]}
    about = api.ask("modules", 'For every module id write what it is for in at most 14 words. Reply {"modules": {id: sentence}}.', facts, usage).get("modules", {})
    for mod in core["modules"]:
        if isinstance(about.get(mod["id"]), str):
            mod["about"] = about[mod["id"]][:140]
    if core.get("topics"):
        progress("ai", .25, "naming topics")
        facts = {str(c): {"keywords": core["topics"][c], "files": [name(i) for i in by_rank if f["cluster"][i] == c][:25]} for c in range(len(core["topics"]))}
        named = api.ask("topics", 'Name each group of similar files with a topic of 1 to 3 words, all different. Reply {"topics": {number: name}}.', facts, usage).get("topics", {})
        core["topics"] = [str(named.get(str(c), core["topics"][c]))[:34] for c in range(len(core["topics"]))]
    meta = {c["key"]: c for c in cfg["criteria"]}

    def rank_key(item):
        c = meta[item["c"]]
        value = core["criteria"][item["c"]]["value"]
        return (-findings.priority(c["weight"], score_of(c, value), item["reach"], item["activity"]), item["id"])

    ordered = sorted(core["findings"], key=rank_key)
    drafts = [item for item in ordered if item.get("draft")][:cfg["run"]["aiDrafts"]]
    if drafts:
        progress("ai", .45, "drafting missing comments")
        facts = {item["id"]: {"name": item["draft"]["name"], "file": base(f["path"][item["draft"]["file"]]),
                              "code": "\n".join(code_of(f["path"][item["draft"]["file"]])[:90])[:3500]} for item in drafts}
        written = api.ask("drafts", "For every id, write the documentation comment that is missing: 1 to 3 plain sentences saying what the named "
                          'declaration is for, based only on the code shown. No tags, no comment markers. Reply {"drafts": {id: text}}.', facts, usage).get("drafts", {})
        for item in drafts:
            if isinstance(written.get(item["id"]), str) and written[item["id"]].strip():
                item["ai"] = {"draft": written[item["id"]].strip()[:420]}
    progress("ai", .7, "reviewing the top findings")
    top, per = [], Counter()
    for item in ordered:
        if not item.get("draft") and per[item["c"]] < 2:
            per[item["c"]] += 1
            top.append(item)
        if len(top) >= cfg["run"]["aiFindings"]:
            break
    if not top:
        return
    facts = {item["id"]: {"finding": item["title"], "why": item["why"], "numbers": item["facts"], "steps": item["steps"],
                          "code": [{"file": base(c["file"]), "from_line": c["from"], "lines": "\n".join(c["lines"])[:1500]} for c in item["code"][:2]]} for item in top}
    judged = api.ask("findings", "For every finding id, read the code and facts. Write 'diagnosis' (at most 2 sentences in plain words: what the code "
                     "shows) and 'fix' (at most 2 sentences: the concrete change, naming only classes, methods and files that appear in the input). If the "
                     'code shows the finding may be intentional, say so. Reply {"findings": {id: {"diagnosis": text, "fix": text}}}.', facts, usage).get("findings", {})
    for item in top:
        answer = judged.get(item["id"])
        if isinstance(answer, dict) and all(isinstance(answer.get(k), str) and answer[k].strip() for k in ("diagnosis", "fix")):
            item["ai"] = {"diagnosis": answer["diagnosis"].strip()[:420], "fix": answer["fix"].strip()[:420]}
    if core.get("evolution"):
        progress("ai", .9, "judging architectural evolution")
        evo = core["evolution"]
        drift_facts = {k: evo[k] for k in ("baselineDate", "classification", "locDelta", "healthDelta", "newCycles",
                                           "resolvedCycles", "newViolations", "resolvedViolations", "churnDeltaPct", "summary")}
        drift_facts["hotspotShifts"] = evo.get("hotspotShifts", [])[:5]
        if core.get("aiEvidence"):
            drift_facts["aiEvidence"] = {k: core["aiEvidence"][k] for k in ("since", "aiCommits", "commitsTotal", "aiSharePct", "tools")}
        verdict = api.ask("evolution", "Read the deterministic Pre-/Post-March 2025 architectural diff and AI-commit evidence. "
                          "Write 'verdict' (at most 2 plain sentences: why this is Healthy Evolution, AI-Induced Decay, or Mixed, citing only the numbers given). "
                          'Reply {"verdict": text}.', drift_facts, usage).get("verdict")
        if isinstance(verdict, str) and verdict.strip():
            evo["aiVerdict"] = verdict.strip()[:420]


def score_of(c, value):
    """0-100; 80 is the 'good' threshold and 50 the 'watch' threshold. Same formula as the page."""
    if value is None:
        return None
    good, watch = c["good"], c["watch"]
    if c["better"] == "high":
        if value >= good:
            return 80 + 20 * min(1, (value - good) / max(1e-9, 100 - good))
        if value >= watch:
            return 50 + 30 * (value - watch) / max(1e-9, good - watch)
        return 50 * max(0, value) / max(1e-9, watch)
    if value <= good:
        return 100 - 20 * value / max(1e-9, good)
    if value <= watch:
        return 80 - 30 * (value - good) / max(1e-9, watch - good)
    return 50 * max(0, 1 - (value - watch) / max(1e-9, 3 * watch))


def overall(cfg, criteria):
    rows = [(c["weight"], score_of(c, criteria[c["key"]]["value"])) for c in cfg["criteria"] if c["key"] in criteria]
    rows = [(w, s) for w, s in rows if s is not None]
    return round(sum(w * s for w, s in rows) / sum(w for w, _ in rows)) if rows else None


def write_index(cfg, row=None):
    """The list of analysed repositories plus everything about criteria and defaults the page needs."""
    index = read_json(DATA / "index.json", {"repos": []})
    if row:
        index["repos"] = sorted([r for r in index["repos"] if r["slug"] != row["slug"]] + [row], key=lambda r: r["name"].lower())
    index.update({k: cfg[k] for k in ("criteria", "groups", "prices")})
    index["defaults"] = {**config()["run"], **config()["params"]}
    index["stages"] = STAGES
    index["llm"] = api.llm_model()
    DATA.mkdir(exist_ok=True)
    write_atomic(DATA / "index.json", json.dumps(index, separators=(",", ":"), ensure_ascii=False))


def run(url=None, local=None, overrides=None, progress=None, on_usage=None, on_metrics=None, cancelled=lambda: False, ref=None):
    """Analyse one repository and publish its data files. Returns the slug.

    `ref` (a commit, tag or branch; a .../tree/<ref> or .../commit/<sha> link sets it too) analyses that commit instead
    of the newest one. Such a run gets its own report next to the newest one, named after the commit."""
    progress = progress or (lambda *a: None)
    emit = on_metrics or (lambda **kw: None)
    cfg = options_for(overrides)
    usage = api.Usage(cfg["prices"]["usdPerMillion"])
    if on_usage:
        on_usage(usage)
    known = registry()
    pin = None
    if local:
        if ref:
            raise ValueError("A commit can only be chosen for a GitHub link, not for a local folder.")
        root = Path(local).resolve()
        if not root.is_dir():
            raise ValueError(f"{root} is not a folder")
        progress("clone", 1, "using the local folder")
    else:
        owner, name, link_ref = parse_link(url)
        ref = check_ref(ref) if ref else link_ref
        match = next((v for v in known.values() if not v.get("pin") and (v.get("url") or "").lower() == f"https://github.com/{owner}/{name}".lower()), None)
        if ref:
            progress("clone", 0, f"looking up {ref} in the history of {owner}/{name}")
            pin = resolve_ref(url, ref)
            progress("clone", .05, f"fetching {pin['label']} from {pin['date']}")
            root = clone(url, cfg, progress, cancelled, sha=pin["sha"])  # never your own clone: its checkout stays as it is
            progress("clone", 1, f"{pin['label']} · {pin['date']}")
        elif match and Path(match["path"]).is_dir() and REPOS not in Path(match["path"]).parents:
            root = Path(match["path"])
            progress("clone", 1, "using the clone already on this computer")
        else:
            progress("clone", 0, "connecting to GitHub")
            root = clone(url, cfg, progress, cancelled)
            progress("clone", 1, "fetched")
    link = web_url(try_git(root, "remote", "get-url", "origin")) or (None if local else f"https://github.com/{owner}/{name}")
    name = link.rsplit("/", 1)[-1] if link else root.name
    same = lambda v: (v.get("pin") or None) == (pin["sha"] if pin else None)  # the newest report and each pinned commit are separate
    slug = next((s for s, v in known.items() if same(v) and (v.get("path") == str(root) or (link and v.get("url") == link))), None)
    if not slug:
        slug = slugify(name + (f"-{pin['sha'][:7]}" if pin else ""))
        if slug in known or slug == "index":
            slug = slugify("-".join(link.split("/")[-2:]) if link else name)
        base_slug, n = slug, 2
        while slug in known or slug == "index":  # never overwrite another repository's report (#69)
            slug, n = f"{base_slug}-{n}", n + 1
    meta, core, detail, code, vectors, (units, _), db_payload = analyse(root, cfg, progress, usage, on_metrics=emit)
    if cfg["run"]["ai"]:
        try:
            explain(core, lambda p: units[p].parsed.source.abs_path.read_text(encoding="utf-8", errors="replace").split("\n"), cfg, usage, progress)
            progress("ai", 1, "done")
        except Exception as exc:  # the report stands on its numbers; say that the words are missing
            meta["notes"].append(f"AI explanations are missing: {type(exc).__name__}: {str(exc)[:160]}")
            progress("ai", 1, "skipped after an error")
    progress("save", .2, "writing DuckDB & report")
    usage_report = usage.report()
    llm_tokens = sum(r["input"] + r["reused"] + r["output"] + r["reusedOutput"]
                     for r in usage_report["rows"] if "embed" not in r["model"])
    score_val = overall(cfg, core["criteria"])
    emit(llmTokens=llm_tokens, score=score_val)
    meta.update({"slug": slug, "name": name, "url": link, "sha": try_git(root, "rev-parse", "HEAD"),
                 "branch": None if pin else try_git(root, "rev-parse", "--abbrev-ref", "HEAD"), "pin": pin,
                 "commitDate": try_git(root, "log", "-1", "--format=%cs"),
                 "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "options": {**cfg["run"], **cfg["params"]}, "ai": cfg["run"]["ai"], "llm": api.llm_model() if cfg["run"]["ai"] else None,
                 "usage": usage_report, "llmTokens": llm_tokens, "score": score_val})
    DATA.mkdir(exist_ok=True)
    api.CACHE.mkdir(exist_ok=True)
    try:
        parsed, graph, history, intended, comparison = db_payload
        engine_bridge.persist_duckdb(DATA / f"{slug}.duckdb", "HEAD", parsed, graph, history, intended, comparison, vectors)
    except Exception as exc:
        meta["notes"].append(f"DuckDB export skipped: {type(exc).__name__}")
    if vectors:
        np.savez(api.CACHE / f"vec-{slug}.npz", paths=np.array(vectors[0]), vectors=vectors[1], model=np.array(cfg["run"]["embeddingModel"]))
    else:
        (api.CACHE / f"vec-{slug}.npz").unlink(missing_ok=True)
    dump = lambda path, obj: write_atomic(path, json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    dump(DATA / f"{slug}.json", {"meta": meta, **core})
    dump(DATA / f"{slug}-files.json", detail)
    dump(DATA / f"{slug}-code.json", code)
    known[slug] = {"path": str(root), "url": link, **({"pin": pin["sha"]} if pin else {})}
    write_atomic(REGISTRY, json.dumps(known, indent=1))
    write_index(cfg, {k: meta[k] for k in ("slug", "name", "url", "sha", "commitDate", "generated", "files", "loc", "modules", "score", "usage", "pin")})
    progress("save", 1, f"score {meta['score']}")
    return slug


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", nargs="?")
    parser.add_argument("--add", action="append", default=[], help="existing local clone to analyse")
    parser.add_argument("--known", action="store_true")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=JSON")
    parser.add_argument("--ref", help="commit, tag or branch of the GitHub link to analyse instead of the newest commit")
    args = parser.parse_args()
    overrides = {k: json.loads(v) for k, v in (s.split("=", 1) for s in args.set)}
    last = [None, 0.0]

    def show(stage, fraction, detail=""):
        if stage != last[0] or fraction >= 1 or time.time() - last[1] > 15:
            last[0], last[1] = stage, time.time()
            print(f"  {stage:8} {fraction:4.0%} {detail}", flush=True)

    jobs = [{"local": p} for p in args.add]
    # a pinned report is fetched again at its commit; the clone folder may meanwhile hold another one
    jobs += [{"url": v["url"], "ref": v["pin"]} if v.get("pin") else {"local": v["path"]} for v in registry().values()] if args.known else []
    jobs += [{"url": args.url, "ref": args.ref}] if args.url else []
    if not jobs:
        parser.error("give a GitHub URL, --add PATH or --known")
    for job in jobs:
        slug = run(overrides=overrides, progress=show, **job)
        meta = json.loads((DATA / f"{slug}.json").read_text())["meta"]
        print(f"{slug}: score {meta['score']} · {meta['seconds']}s · ${meta['usage']['usd']:.4f} now, ${meta['usage']['fullUsd']:.4f} uncached", meta["notes"], flush=True)


if __name__ == "__main__":
    main()
