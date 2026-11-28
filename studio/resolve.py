"""Turn the imports and name references of every file into dependency edges inside the repository.

Java and TypeScript go through the engine's resolver (`engine.analysis.graph`), which also handles workspaces and
path aliases. JavaScript is fed to it as TypeScript. Every other language has a small resolver here, one
per family, because each one finds files in its own way.
"""
import posixpath
import re
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import networkx as nx

from engine.analysis.graph import GraphAnalysis, ResolvedEdge, build_dependency_graph, has_layered_convention
from studio.languages import BY_ID

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

ASSET = re.compile(r"\.(s?css|sass|less|styl|json|svg|png|jpe?g|gif|webp|ico|md|mdx|html|ya?ml|graphql|gql|txt|woff2?|ttf|mp4|wasm|prisma)(\?.*)?$", re.I)
JS_EXTENSION = re.compile(r"\.([cm]?js|jsx)$")
MANY = 3  # a name declared in more files than this is ambiguous (partial classes stay below it)


class Result:
    def __init__(self):
        self.edges = {}                       # (source, target) -> first line
        self.free = set()                     # edges no import states: both files are in one compilation scope
        self.coverage = defaultdict(lambda: [0, 0])   # language -> [internal imports, resolved]

    def add(self, source, target, line, free=False):
        pair = (source, target)
        if source == target:
            return
        if not free:
            self.free.discard(pair)
        elif pair not in self.edges:
            self.free.add(pair)
        self.edges[pair] = min(line, self.edges.get(pair, line))

    def stated(self):
        """The edges that can form a circle worth breaking: files of one Go package or Swift module see each other anyway."""
        out = Result()
        out.edges = {pair: line for pair, line in self.edges.items() if pair not in self.free}
        out.coverage = self.coverage
        return out

    def count(self, language, resolved):
        self.coverage[language][0] += 1
        self.coverage[language][1] += bool(resolved)


def _dir(path):
    return posixpath.dirname(path)


def _join(*parts):
    joined = posixpath.normpath(posixpath.join(*[p for p in parts if p] or ["."]))
    return "" if joined == "." else joined


def _nearest(path, candidates):
    """Of several possible targets, the one that shares the longest path with the importing file."""
    def shared(c):
        a, b = path.split("/"), c.split("/")
        count = 0
        while count < min(len(a), len(b)) and a[count] == b[count]:
            count += 1
        return count
    return min(candidates, key=lambda c: (-shared(c), len(c), c))


def _first_line(unit, name):
    lines = unit.refs.get(name)
    return lines[0] if lines else 1


def _name_index(units, kinds=("type",)):
    """Declared name -> files that declare it at the top level."""
    index = defaultdict(set)
    for u in units:
        for d in u.decls:
            if d.kind in kinds and not d.owner:
                index[d.name].add(u.path)
    return index


def _jvm(sources, targets, root, out):
    by_name, by_package = {}, defaultdict(dict)
    variants = set()                        # one name declared by several files, e.g. Kotlin `expect` and `actual`
    for u in targets:
        names = {d.name for d in u.decls if d.kind != "member" and not d.owner}   # a nested type is reached through its owner
        names.add(posixpath.basename(u.path).rsplit(".", 1)[0])
        for name in sorted(names):
            fqn = f"{u.package}.{name}" if u.package else name
            if by_name.setdefault(fqn, u.path) != u.path:
                variants.add(by_name[fqn])
            by_package[u.package].setdefault(name, u.path)
    languages = {u.path: u.language for u in targets}
    prefixes = {".".join(p.split(".")[:2]) for p in by_package if p}
    for u in sources:
        java = u.language == "java"                      # the engine already links Java to Java
        wanted = lambda t: not (java and languages[t] == "java")
        for imp in u.imports:
            spec = imp.spec
            hits = []
            if spec.endswith(".*"):
                names = by_package.get(spec[:-2], {})
                hits = [(t, _first_line(u, n)) for n, t in names.items() if n in u.refs]
            else:
                probe = spec
                while "." in probe and probe not in by_name:
                    probe = probe.rsplit(".", 1)[0]
                if probe in by_name:
                    hits = [(by_name[probe], imp.line)]
            for target, line in hits:
                if wanted(target):
                    out.add(u.path, target, line, free=target in variants)
            if not java and any(spec.startswith(p + ".") for p in prefixes):
                out.count(u.language, hits)
        own = {d.name for d in u.decls}                  # its own declaration of that name shadows the neighbour's
        for name, target in by_package.get(u.package, {}).items():
            if name in u.refs and name not in own and wanted(target):
                out.add(u.path, target, _first_line(u, name), free=target in variants)


def _python_roots(units, root):
    """Directories from which `import a.b` starts: the first parent that is not itself a package."""
    packages = {_dir(u.path) for u in units if u.path.endswith("__init__.py")}
    roots = {""}
    for u in units:
        at = _dir(u.path)
        while at in packages:
            at = _dir(at)
        roots.add(at)
    return roots


def _python(sources, targets, root, out):
    roots = _python_roots(targets, root)
    modules = defaultdict(list)
    for u in targets:
        stemmed = u.path[:-3]
        if stemmed.endswith("/__init__") or stemmed == "__init__":
            stemmed = _dir(stemmed)
        for r in roots:
            if not r or stemmed.startswith(r + "/"):
                name = stemmed[len(r) + 1 if r else 0:].replace("/", ".")
                if name:
                    modules[name].append(u.path)
    files = {u.path for u in targets}
    packages = {_dir(p) for p in files if p.endswith("__init__.py")}
    tops = {name.split(".")[0] for name in modules}
    stdlib = getattr(sys, "stdlib_module_names", frozenset())

    def at_path(base):
        for candidate in (f"{base}.py", _join(base, "__init__.py")):
            if candidate in files:
                return candidate
        return None

    def absolute(u, name):
        if name in modules:
            return _nearest(u.path, modules[name])
        folder = _dir(u.path)
        if folder not in packages and name.split(".")[0] not in stdlib:  # a script importing its neighbour
            return at_path(_join(folder, name.replace(".", "/")))
        return None

    for u in sources:
        for imp in u.imports:
            spec, line = imp.spec, imp.line
            dots = len(spec) - len(spec.lstrip("."))
            found = []
            if dots:
                base = _dir(u.path)
                for _ in range(dots - 1):
                    base = _dir(base)
                base = _join(base, spec[dots:].replace(".", "/"))
                for name in imp.names:
                    hit = at_path(_join(base, name))
                    if hit:
                        found.append(hit)
                if not found or len(found) < len(imp.names):
                    own = at_path(base)
                    if own:
                        found.append(own)
                internal = True
            else:
                for name in imp.names:
                    hit = absolute(u, f"{spec}.{name}")
                    if hit:
                        found.append(hit)
                if not found or len(found) < len(imp.names):
                    probe = spec
                    while probe:
                        hit = absolute(u, probe)
                        if hit:
                            found.append(hit)
                            break
                        probe = probe.rsplit(".", 1)[0] if "." in probe else ""
                internal = bool(found) or (spec.split(".")[0] in tops and spec.split(".")[0] not in stdlib)
            for target in found:
                out.add(u.path, target, line)
            if internal:
                out.count(u.language, found)


def _go_modules(root):
    found = {}
    for manifest in root.rglob("go.mod"):
        if "vendor" in manifest.parts:
            continue
        match = re.search(r"^module\s+(\S+)", manifest.read_text(errors="replace"), re.M)
        if match:
            folder = manifest.parent.relative_to(root).as_posix()
            found[match[1]] = "" if folder == "." else folder
    return found


def _go(sources, targets, root, out):
    modules = _go_modules(root)
    packages = defaultdict(list)
    for u in targets:
        packages[_dir(u.path)].append(u)
    declared = {}                                   # folder -> name -> file
    for folder, members in packages.items():
        table = declared[folder] = {}
        for u in sorted(members, key=lambda u: u.path):
            for d in u.decls:
                if d.kind != "member":
                    table.setdefault(d.name, u.path)
    for u in sources:
        qualified = defaultdict(list)
        for head, name, line in u.qualified:
            qualified[head].append((name, line))
        for imp in u.imports:
            module = max((m for m in modules if imp.spec == m or imp.spec.startswith(m + "/")), key=len, default=None)
            if module is None:
                continue
            folder = _join(modules[module], imp.spec[len(module):].lstrip("/"))
            members = packages.get(folder, [])
            out.count(u.language, members)
            if not members:
                continue
            parts = imp.spec.split("/")
            last = parts[-2] if re.fullmatch(r"v\d+", parts[-1]) and len(parts) > 1 else parts[-1]
            alias = imp.names[0] if imp.names else members[0].package or last
            hit = False
            for name, line in qualified.get(alias, []):
                if name in declared[folder]:
                    out.add(u.path, declared[folder][name], line)
                    hit = True
            if not hit:
                out.add(u.path, min(m.path for m in members), imp.line)
        folder = _dir(u.path)                       # same package: no import needed
        for name, target in declared.get(folder, {}).items():
            if name in u.refs:
                own = next((m for m in packages[folder] if m.path == target), None)
                if own is not None and (not u.package or own.package == u.package.removesuffix("_test")):
                    out.add(u.path, target, _first_line(u, name), free=True)


def _rust_crates(root):
    crates = {}
    for manifest in sorted(root.rglob("Cargo.toml")):
        if "target" in manifest.parts or "vendor" in manifest.parts:
            continue
        text = manifest.read_text(errors="replace")
        data = {}
        if tomllib:
            try:
                data = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                data = {}
        name = data.get("package", {}).get("name") if data else None
        if not name:
            match = re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"', text, re.M | re.S)
            name = match[1] if match else None
        if not name:
            continue
        folder = manifest.parent.relative_to(root).as_posix()
        folder = "" if folder == "." else folder
        library = data.get("lib", {}) if data else {}
        entry = _join(folder, library.get("path", "src/lib.rs"))
        crates[folder] = (str(library.get("name", name)).replace("-", "_"), entry)
    return crates


def _rust(sources, targets, root, out):
    crates = _rust_crates(root)
    files = {u.path: u for u in targets}

    def crate_of(path):
        best = max((f for f in crates if not f or path.startswith(f + "/")), key=len, default=None)
        folder = best if best is not None else ""
        name, entry = crates.get(folder, ("", _join(folder, "src/lib.rs")))
        if entry not in files:
            entry = next((p for p in (_join(folder, "src/main.rs"), _join(folder, "main.rs")) if p in files), entry)
        base = _dir(entry)
        if not path.startswith(base + "/" if base else ""):
            base, entry = _dir(path), path                   # a test, example or binary: its own crate
        return name, base, entry

    def module_path(path, base):
        inner = path[len(base) + 1 if base else 0:][:-3].split("/")
        if inner[-1] in ("mod", "lib", "main"):
            inner = inner[:-1]
        return tuple(inner)

    trees = defaultdict(dict)                                # base -> module path -> file
    for path in sorted(files):
        _, base, entry = crate_of(path)
        key = () if path == entry else module_path(path, base)
        trees[base].setdefault(key, path)
    declares = {p: {d.name for d in u.decls} for p, u in files.items()}
    by_crate_name = {name: _dir(entry) for name, entry in crates.values()}

    def lookup(base, segments):
        """The file of the longest module prefix; then the file below it that declares the next name."""
        tree = trees.get(base, {})
        for size in range(len(segments), -1, -1):
            key = tuple(segments[:size])
            if key in tree:
                target, rest = tree[key], segments[size:]
                if rest and rest[0] != "*" and rest[0] not in declares[target]:
                    below = [p for k, p in tree.items() if k[:size] == key and rest[0] in declares[p]]
                    if len(below) == 1:
                        return below[0]
                return target
        return None

    for u in sources:
        name, base, entry = crate_of(u.path)
        own = () if u.path == entry else module_path(u.path, base)
        paths = [(i.spec, i.line, True) for i in u.imports if i.kind != "mod"]
        paths += [(f"{head}::{tail}", line, False) for head, tail, line in u.qualified if head]
        for spec, line, is_use in paths:
            segments = [s for s in spec.split("::") if s]
            if not segments:
                continue
            head, target = segments[0], None
            if head == "crate":
                target = lookup(base, segments[1:])
            elif head in ("self", "super"):
                at = list(own)
                while segments and segments[0] in ("self", "super"):
                    if segments.pop(0) == "super" and at:
                        at.pop()
                target = lookup(base, at + segments)
            elif head in by_crate_name:
                target = lookup(by_crate_name[head], segments[1:])
            elif tuple(own) + (head,) in trees.get(base, {}):
                target = lookup(base, list(own) + segments)
            elif (head,) in trees.get(base, {}):
                target = lookup(base, segments)
            else:
                continue
            if target:
                inner = module_path(target, base) if target.startswith(base + "/" if base else "") else ()
                child = len(inner) > len(own) and inner[:len(own)] == tuple(own)   # a module using its own sub-module
                out.add(u.path, target, line, free=child)
            if is_use:
                out.count(u.language, target)


def _csharp(sources, targets, root, out):
    types = defaultdict(lambda: defaultdict(set))           # name -> namespace -> files
    namespaces = set()
    for u in targets:
        namespaces.update(u.namespaces)
        for d in u.decls:
            if d.kind == "type":
                types[d.name][d.namespace].add(u.path)
    global_usings = {i.spec for u in [*targets, *sources] for i in u.imports if i.kind == "global"}
    for u in sources:
        visible = {i.spec for i in u.imports} | global_usings | {""}
        for ns in u.namespaces:
            parts = ns.split(".")
            visible.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
        used = set()
        own_types = {d.name for d in u.decls if d.kind == "type"}
        for name, lines in u.refs.items():
            if name not in types or name in own_types:
                continue
            found = {p for ns, files in types[name].items() if ns in visible for p in files}
            if not found and len(types[name]) == 1:
                ns, files = next(iter(types[name].items()))
                found = files if any(q == ns for q, t, _ in u.qualified if t == name) else set()
            if found and len(found) <= MANY:
                for target in found:
                    out.add(u.path, target, lines[0])
                used.update(ns for ns in types[name] if ns in visible)
        for imp in u.imports:
            if imp.spec in namespaces:
                out.count(u.language, imp.spec in used)


def _php(sources, targets, root, out):
    types = {}
    for u in targets:
        for d in u.decls:
            if d.kind != "member":
                types.setdefault(f"{d.namespace}\\{d.name}".lstrip("\\"), u.path)
    files = {u.path for u in targets}
    tops = {name.split("\\")[0] for name in types if "\\" in name}
    for u in sources:
        aliases = {}
        for imp in u.imports:
            if imp.kind == "require":
                relative = imp.spec.lstrip("/")
                hit = next((p for p in (_join(_dir(u.path), relative), relative) if p in files), None)
                if hit:
                    out.add(u.path, hit, imp.line)
                out.count(u.language, hit)
                continue
            target = types.get(imp.spec)
            aliases[imp.spec.split("\\")[-1]] = imp.spec
            if target:
                out.add(u.path, target, imp.line)
            if imp.spec.split("\\")[0] in tops:
                out.count(u.language, target)
        spaces = u.namespaces or [""]
        for name, lines in u.refs.items():
            for ns in spaces:
                full = f"{ns}\\{name}".lstrip("\\")
                if name not in aliases and full in types:
                    out.add(u.path, types[full], lines[0])
        for _, spelled, line in u.qualified:
            head, _, rest = spelled.partition("\\")
            full = f"{aliases[head]}\\{rest}" if head in aliases and rest else spelled
            if full in types:
                out.add(u.path, types[full], line)


def _ruby(sources, targets, root, out):
    files = {u.path for u in targets}
    suffixes = defaultdict(set)
    for path in files:
        parts = path[:-3].split("/") if path.endswith(".rb") else path.split("/")
        for at, part in enumerate(parts[:-1]):
            if part in ("lib", "app"):
                inner = parts[at + 1:]
                suffixes["/".join(inner)].add(path)
                if part == "app" and len(inner) > 1:
                    suffixes["/".join(inner[1:])].add(path)
    tops = {s.split("/")[0] for s in suffixes}
    constants = _name_index(targets)
    for u in sources:
        for imp in u.imports:
            spec = imp.spec.removesuffix(".rb")
            if imp.kind == "relative":
                target = f"{_join(_dir(u.path), spec)}.rb"
                found = target if target in files else None
                internal = True
            else:
                hits = suffixes.get(spec) or ({f"{spec}.rb"} & files)
                found = _nearest(u.path, hits) if hits else None
                internal = bool(found) or spec.split("/")[0] in tops
            if found:
                out.add(u.path, found, imp.line)
            if internal and "#{" not in spec:
                out.count(u.language, found)
        own = {d.name for d in u.decls}
        for name, lines in u.refs.items():
            if name[:1].isupper() and name not in own and len(constants.get(name, ())) == 1:
                out.add(u.path, next(iter(constants[name])), lines[0])


def _c(sources, targets, root, out):
    files = {u.path for u in targets}
    suffixes = defaultdict(list)
    for path in sorted(files):
        parts = path.split("/")
        for at in range(len(parts)):
            suffixes["/".join(parts[at:])].append(path)
    for u in sources:
        for imp in u.imports:
            near = _join(_dir(u.path), imp.spec)
            if near in files:
                found = near
            elif imp.spec in suffixes and (imp.kind == "include" or "/" in imp.spec):
                found = _nearest(u.path, suffixes[imp.spec])
            else:
                found = None
            if found:
                out.add(u.path, found, imp.line)
            if imp.kind == "include":
                out.count(u.language, found)


def _swift(sources, targets, root, out):
    names = _name_index(targets, ("type", "function"))
    for u in sources:
        own = {d.name for d in u.decls}
        for name, lines in u.refs.items():
            found = names.get(name)
            if found and name not in own and len(found) <= MANY:
                for target in found:
                    out.add(u.path, target, lines[0], free=True)


def _dart(sources, targets, root, out):
    packages = {}
    for manifest in root.rglob("pubspec.yaml"):
        match = re.search(r"^name:\s*(\S+)", manifest.read_text(errors="replace"), re.M)
        if match:
            folder = manifest.parent.relative_to(root).as_posix()
            packages[match[1]] = "" if folder == "." else folder
    files = {u.path for u in targets}
    for u in sources:
        for imp in u.imports:
            if imp.spec.startswith("dart:"):
                continue
            if imp.spec.startswith("package:"):
                package, _, rest = imp.spec[8:].partition("/")
                if package not in packages:
                    continue
                target = _join(packages[package], "lib", rest)
            else:
                target = _join(_dir(u.path), imp.spec)
            found = target if target in files else None
            if found:
                out.add(u.path, found, imp.line)
            out.count(u.language, found)


RESOLVERS = {"jvm": _jvm, "python": _python, "go": _go, "rust": _rust, "csharp": _csharp, "php": _php, "ruby": _ruby,
             "c": _c, "swift": _swift, "dart": _dart}


def _for_engine(units):
    """The engine's view of the Java and web files: JavaScript as TypeScript, asset imports dropped."""
    web = [u for u in units if BY_ID[u.language].family == "js"]
    stems = {u.path for u in web}
    out = [u.parsed for u in units if u.language == "java"]
    for u in web:
        pf = u.parsed
        imports, lines = [], {}
        for spec in pf.imports:
            if ASSET.search(spec):
                continue
            name = spec
            joined = _join(_dir(u.path), spec) if spec.startswith(".") else None
            if JS_EXTENSION.search(spec) and joined not in stems:
                name = JS_EXTENSION.sub("", spec)        # `./x.js` written in TypeScript means x.ts
            elif joined == "":
                name = spec.rstrip("/") + "/index"       # `require("../..")` means the root index file
            imports.append(name)
            lines.setdefault(name, pf.import_lines.get(spec, 1))
        language = "tsx" if u.language == "tsx" else "typescript"
        out.append(replace(pf, source=replace(pf.source, language=language), imports=imports, import_lines=lines))
    return out


def resolve(sources, targets, root):
    """Edges from `sources` into `targets` (both lists of `Unit`). Returns a `Result`."""
    root = Path(root)
    out = Result()
    inside = {u.path for u in targets}
    sending = {u.path for u in sources}
    union = list({u.path: u for u in [*targets, *sources]}.values())
    engine_files = _for_engine(sorted(union, key=lambda u: u.path))
    if engine_files:
        graph = build_dependency_graph(engine_files)
        for e in graph.edges:
            if e.source_file in sending and e.target_file in inside:
                out.add(e.source_file, e.target_file, e.import_line)
        for language, row in graph.import_resolution.items():
            out.coverage[language][0] += row["internal"]
            out.coverage[language][1] += row["resolved"]
    for family, resolver in RESOLVERS.items():
        mine = [u for u in sources if BY_ID[u.language].family == family]
        theirs = [u for u in targets if BY_ID[u.language].family == family]
        if mine and theirs:
            resolver(mine, theirs, root, out)
    return out


def through_reexports(edges, sources, targets, root):
    """A test that imports a package's front door also exercises what that door hands on.

    For edges into `index.*` or `__init__.py`, add the files behind it that declare an imported name.
    """
    units = {u.path: u for u in targets}
    doors = [u for u in targets if re.search(r"(^|/)(index\.[cm]?[jt]sx?|__init__\.py|lib\.rs|mod\.rs)$", u.path)]
    behind = resolve(doors, targets, root).edges if doors else {}
    forwards = defaultdict(list)
    for a, b in behind:
        forwards[a].append(b)
    users = {u.path: u for u in sources}
    extra = {}
    for (source, door), line in edges.items():
        if door not in forwards or source not in users:
            continue
        wanted = set(users[source].refs)
        queue, seen = list(forwards[door]), {door}
        while queue:
            target = queue.pop()
            if target in seen:
                continue
            seen.add(target)
            if any(d.name in wanted for d in units[target].decls if d.kind != "member"):
                extra[(source, target)] = line
            queue.extend(forwards.get(target, []) if target in forwards else [])
    return extra


def analysis(units, result):
    """The same `GraphAnalysis` the engine's rule and cycle code expects, for any mix of languages."""
    by_path = {u.path: u for u in units}
    files, modules, edges = nx.DiGraph(), nx.DiGraph(), []
    for u in units:
        files.add_node(u.path, module=u.parsed.source.module, layer=u.parsed.source.layer)
        modules.add_node(u.parsed.source.module, language=u.language)
    for (a, b), line in sorted(result.edges.items()):
        am, bm = by_path[a].parsed.source.module, by_path[b].parsed.source.module
        edge = ResolvedEdge(a, b, am, bm, "import", line)
        edges.append(edge)
        files.add_edge(a, b, edge=edge)
        if am != bm:
            weight = modules[am][bm]["weight"] + 1 if modules.has_edge(am, bm) else 1
            modules.add_edge(am, bm, weight=weight)
    cycles = lambda g: sorted((sorted(c) for c in nx.strongly_connected_components(g) if len(c) >= 2), key=lambda c: (-len(c), c[0]))
    file_cycles, module_cycles = cycles(files), cycles(modules)
    file_id = {f: i for i, c in enumerate(file_cycles) for f in c}
    module_id = {m: i for i, c in enumerate(module_cycles) for m in c}
    for e in edges:
        e.is_cycle = (e.source_file in file_id and file_id[e.source_file] == file_id.get(e.target_file)) or (
            e.source_module != e.target_module and e.source_module in module_id
            and module_id[e.source_module] == module_id.get(e.target_module))
    degree = lambda view: {n: int(d) for n, d in view}
    return GraphAnalysis(
        file_graph=files, module_graph=modules, edges=edges,
        file_fan_in=degree(files.in_degree()), file_fan_out=degree(files.out_degree()),
        module_fan_in=degree(modules.in_degree()), module_fan_out=degree(modules.out_degree()),
        file_cycles=file_cycles, module_cycles=module_cycles,
        files_in_cycle=set(file_id), modules_in_cycle=set(module_id),
        import_resolution={k: {"internal": v[0], "resolved": v[1]} for k, v in sorted(result.coverage.items()) if v[0]},
        layered_convention=has_layered_convention([u.parsed for u in units]))
