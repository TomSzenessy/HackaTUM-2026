"""Static HTTP call edges (#41): frontend code -> backend route handlers, found without running anything.

Imports never connect a TypeScript frontend to a Java backend (or to a tRPC/Nest service), so the
Atlas would show them as unrelated. This module reads source text only:

* routes: Spring (`@RequestMapping` + `@GetMapping`...), JAX-RS (`@Path` on classes, methods and
  sub-resource locators), NestJS (`@Controller` + `@Get`...), Next.js (`app/api/**/route.ts`,
  `pages/api/**`), tRPC (procedure paths composed from `router({...})` objects);
* calls: string/template literals in `fetch`, `http.get`, `httpClient.post`, `axios.*` (same-file
  `const`/class-field URLs are resolved), keycloak-admin-client request descriptors, and
  `trpc.a.b.useQuery` chains.

A call is linked only when exactly one route file matches it; ambiguous or weak matches (a call
parameter standing in for a literal route segment) are dropped rather than guessed. The result is a
file -> file call count; HTTP edges are display-only and never feed cycles, layering or scores.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from posixpath import dirname, normpath

# Directories the analysis skips (Java resources) but where REST resources and clients live
# (keycloak: services/.../resources/admin, keycloak-admin-client/src/resources).
HTTP_SOURCE_DIRS = frozenset({"resources"})
PARAM = "\x01"  # an interpolated/unknown value inside a call path
_VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE")
_STATIC_EXT = re.compile(r"\.(?:png|jpe?g|gif|svg|ico|webp|ttf|woff2?|mp3|mp4|css|js|json|pdf|zip|ics|csv)$", re.I)
_HOSTLIKE = re.compile(r"url|host|origin|base|api|endpoint|server", re.I)


@dataclass(frozen=True, order=True)
class Route:
    method: str  # "" = any
    segs: tuple[str, ...]
    file: str


@dataclass(frozen=True)
class Call:
    method: str  # "" = unknown
    segs: tuple[str, ...]
    file: str
    line: int
    kind: str = "http"  # "http" | "trpc"


@dataclass
class HttpLinks:
    calls: list[Call] = field(default_factory=list)
    routes: list[Route] = field(default_factory=list)
    matches: list[tuple[Call, Route]] = field(default_factory=list)
    file_edges: Counter = field(default_factory=Counter)  # (caller file, route file) -> call sites

    def stats(self) -> dict[str, int]:
        return {"calls": len(self.calls), "matched": len(self.matches), "routes": len(self.routes)}


# --------------------------------------------------------------------------- path normalisation


def segments(path: str) -> tuple[str, ...]:
    """Split a route/call path into comparable segments: params -> "*", catch-all -> "**"."""
    path = path.split("?", 1)[0].split("#", 1)[0]
    path = re.sub(r"\{[^{}]*\}", "*", path)
    out: list[str] = []
    for seg in path.split("/"):
        if not seg:
            continue
        if seg.startswith("...") or seg.startswith("[..."):
            seg = "**"
        elif seg.startswith(":") or (seg.startswith("[") and seg.endswith("]")) or "*" in seg or PARAM in seg:
            seg = "*" if seg != "**" else seg
        out.append(seg.lower())
    while out and (out[0] == "api" or re.fullmatch(r"v\d+", out[0])):  # context prefixes
        out.pop(0)
    return tuple(out)


# --------------------------------------------------------------------------- Java routes


def _blank(text: str) -> str:
    """Same-length copy with comments and string/char bodies blanked, so structure scans are safe."""
    def sub(m: re.Match) -> str:
        s = m.group(0)
        body = re.sub(r"[^\n]", " ", s[1:-1] if s[0] in "\"'" else s)
        return s[0] + body + s[-1] if s[0] in "\"'" else body
    return re.sub(r"/\*.*?\*/|//[^\n]*|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", sub, text, flags=re.S)


def _close(s: str, i: int, open_: str = "(", close_: str = ")") -> int:
    depth = 0
    for j in range(i, len(s)):
        if s[j] == open_:
            depth += 1
        elif s[j] == close_:
            depth -= 1
            if depth == 0:
                return j + 1
    return len(s)


_ANN = re.compile(r"@(\w[\w.]*)")
_JAXRS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}
_SPRING = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "DeleteMapping": "DELETE",
           "PatchMapping": "PATCH", "RequestMapping": ""}


def _ann_paths(args: str) -> list[str]:
    """Literal paths of a mapping annotation; [""] when it has none, [] when it is not a literal."""
    if not args.strip():
        return [""]
    m = re.search(r"\b(?:value|path)\s*=\s*", args) if "=" in args else re.match(r"\s*", args)
    if not m:
        return [""]
    rest = args[m.end():]
    if rest.startswith("{"):
        rest = rest[:_close(rest, 0, "{", "}")]
    elif not rest.startswith('"'):
        return []
    return re.findall(r'"([^"]*)"', rest if rest.startswith("{") else rest[:rest.find('"', 1) + 1])


@dataclass
class _JavaClass:
    file: str
    name: str
    is_interface: bool
    paths: list[str] | None = None  # class-level @Path / @RequestMapping; None = absent
    spring: bool = False
    methods: list[tuple[str | None, list[str], str]] = field(default_factory=list)  # (verb | None = locator, paths, return type)


def java_classes(rel: str, text: str) -> list[_JavaClass]:
    if "ws.rs" not in text and "springframework.web.bind" not in text:
        return []
    clean = _blank(text)
    decls = [(m.start(), _JavaClass(rel, m.group(2), m.group(1) == "interface"))
             for m in re.finditer(r"\b(class|interface)\s+(\w+)", clean)]
    pos = 0
    while (m := _ANN.search(clean, pos)):
        j, anns = m.start(), []
        while (am := _ANN.match(clean, j)):
            k = j = am.end()
            while clean[k:k + 1].isspace():
                k += 1
            args = ""
            if clean[k:k + 1] == "(":
                j = _close(clean, k)
                args = text[k + 1:j - 1]
            anns.append((am.group(1).rsplit(".", 1)[-1], args))
            while clean[j:j + 1].isspace():
                j += 1
        header = re.match(r"[^;{}()=@]*", clean[j:]).group(0)
        pos = max(j + len(header), m.end())
        if not any(n in _JAXRS or n == "Path" or n in _SPRING for n, _ in anns):
            continue
        owner = next((c for p, c in reversed(decls) if p < pos), None)
        if owner is None:
            continue
        cls_decl = re.search(r"\b(?:class|interface)\s+(\w+)", header)
        is_method = clean[j + len(header):j + len(header) + 1] == "("
        verb, paths, spring = None, None, False
        for n, args in anns:
            if n in _JAXRS:
                verb = n
            elif n in _SPRING:
                verb, spring = _SPRING[n], True
                if n == "RequestMapping" and (rm := re.search(r"RequestMethod\.(\w+)", args)):
                    verb = rm.group(1)
            if n == "Path" or n in _SPRING:
                paths = _ann_paths(args)
        if cls_decl and cls_decl.group(1) == owner.name and not is_method:
            owner.paths, owner.spring = paths, spring
        elif is_method:
            owner.spring = owner.spring or spring
            words = re.sub(r"<[^<>]*(?:<[^<>]*>[^<>]*)*>", "", header).split()
            if len(words) >= 2 and (verb is not None or paths is not None):
                owner.methods.append((verb, [""] if paths is None else paths, words[-2].rsplit(".", 1)[-1].rstrip("[]")))
    return [c for _, c in decls if c.methods or c.paths is not None]


def java_routes(classes: Iterable[_JavaClass]) -> list[Route]:
    classes = [c for c in classes if not c.is_interface]  # client-side interfaces mirror the server API
    by_name: dict[str, list[_JavaClass]] = defaultdict(list)
    for c in classes:
        by_name[c.name].append(c)
    out: list[Route] = []

    def join(a: str, b: str) -> str:
        return f"{a}/{b}"

    def walk(cls: _JavaClass, prefix: str, depth: int, stack: tuple[str, ...]) -> None:
        for verb, paths, ret in cls.methods:
            for p in paths:
                if verb is not None:  # endpoint
                    out.append(Route(verb, segments(join(prefix, p)), cls.file))
                elif depth < 6 and len(by_name.get(ret, [])) == 1 and ret not in stack:  # sub-resource locator
                    walk(by_name[ret][0], join(prefix, p), depth + 1, (*stack, ret))

    for c in classes:
        for p in c.paths if c.paths is not None else ([""] if c.spring else []):
            walk(c, p, 0, (c.name,))
    return out


# --------------------------------------------------------------------------- TypeScript routes


def next_routes(rel: str, text: str) -> list[Route]:
    if m := re.search(r"(?:^|/)app/api/(.+)/route\.tsx?$", rel):
        path = "/".join(s for s in m.group(1).split("/") if not (s.startswith("(") and s.endswith(")")))
        verbs = set(re.findall(r"export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b", text))
        verbs |= set(re.findall(r"\bas\s+(GET|POST|PUT|PATCH|DELETE)\b", text))
        return [Route(v, segments(path), rel) for v in sorted(verbs) or [""]]
    if m := re.search(r"(?:^|/)pages/api/(.+)\.tsx?$", rel):
        path = re.sub(r"(^|/)index$", "", m.group(1))
        return [Route("", segments(path), rel)]
    return []


def nest_routes(rel: str, text: str) -> list[Route]:
    m = re.search(r"@Controller\(\s*(?:\{[^}]*?\bpath:\s*)?(?:[\"'`]([^\"'`]*)[\"'`])?", text)
    if "@Controller" not in text or not m:
        return []
    prefix = m.group(1) or ""
    return [
        Route(verb.upper() if verb != "All" else "", segments(f"{prefix}/{path}"), rel)
        for verb, path in re.findall(r"@(Get|Post|Put|Patch|Delete|All)\(\s*(?:[\"'`]([^\"'`]*)[\"'`])?\s*\)", text)
    ]


# --------------------------------------------------------------------------- tRPC routers


@dataclass
class _Router:
    file: str
    entries: list[tuple[str, str, str]]  # (key, "ref"|"leaf", referenced identifier)


def _split_top(text: str, sep: str = ",") -> list[str]:
    parts, depth, cur, i = [], 0, [], 0
    clean = _blank(text)
    while i < len(text):
        c = clean[i]
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth -= 1
        if c == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(text[i])
        i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def trpc_routers(rel: str, text: str) -> tuple[dict[str, _Router], dict[str, tuple[str, str]]]:
    """(router variable -> definition, imported local name -> (module specifier, exported name))."""
    routers: dict[str, _Router] = {}
    if not re.search(r"\b(?:router|createTRPCRouter)\(\s*\{", text):
        return routers, {}
    clean = _blank(text)
    for m in re.finditer(r"const\s+(\w+)\s*=\s*(?:\w+\.)?(?:router|createTRPCRouter)\(\s*\{", clean):
        end = _close(clean, m.end() - 1, "{", "}")
        entries = []
        for entry in _split_top(text[m.end():end - 1]):
            km = re.match(r"(?:\"([^\"]+)\"|'([^']+)'|(\w+))\s*(?::\s*(.*))?$", entry, re.S)
            if not km:
                continue
            key, value = km.group(1) or km.group(2) or km.group(3), km.group(4)
            if value is None:
                entries.append((key, "ref", key))
            elif re.fullmatch(r"\w+", value.strip()):
                entries.append((key, "ref", value.strip()))
            elif re.search(r"\.(?:query|mutation|subscription)\(", value):
                entries.append((key, "leaf", ""))
        routers[m.group(1)] = _Router(rel, entries)
    imports: dict[str, tuple[str, str]] = {}
    for names, spec in re.findall(r"import\s*\{([^}]*)\}\s*from\s*[\"']([^\"']+)[\"']", text):
        for part in names.split(","):
            orig, _, local = part.strip().partition(" as ")
            if orig.strip():
                imports[(local or orig).strip()] = (spec, orig.strip())
    return routers, imports


def trpc_leaves(defs: dict[str, dict[str, _Router]], imports: dict[str, dict[str, tuple[str, str]]]) -> dict[tuple[str, ...], str]:
    """Procedure path -> file of the router defining it, composed from the router that nothing includes."""
    files = set(defs)

    def target(rel: str, ident: str) -> tuple[str, str] | None:
        if ident in defs.get(rel, {}):
            return rel, ident
        spec, orig = imports.get(rel, {}).get(ident, ("", ""))
        if not spec.startswith("."):
            return None
        base = normpath(f"{dirname(rel)}/{spec}")
        for cand in (base, f"{base}.ts", f"{base}.tsx", f"{base}/index.ts", f"{base}/index.tsx"):
            if cand in files and orig in defs[cand]:
                return cand, orig
        return None

    referenced = {t for rel, routers in defs.items() for r in routers.values()
                  for _, kind, ident in r.entries if kind == "ref" and (t := target(rel, ident))}
    leaves: dict[tuple[str, ...], str] = {}
    clashes: set[tuple[str, ...]] = set()  # the same procedure path served by two router files

    def walk(node: tuple[str, str], path: tuple[str, ...], depth: int) -> None:
        router = defs[node[0]][node[1]]
        for key, kind, ident in router.entries:
            if kind == "leaf":
                if leaves.setdefault((*path, key), router.file) != router.file:
                    clashes.add((*path, key))
            elif depth < 8 and (t := target(router.file, ident)):
                walk(t, (*path, key), depth + 1)

    for rel in sorted(defs):
        for name in sorted(defs[rel]):
            if (rel, name) not in referenced:
                walk((rel, name), (), 0)
    return {path: file for path, file in leaves.items() if path not in clashes}


# --------------------------------------------------------------------------- frontend calls


def _skip_str(t: str, i: int) -> int:
    q, i = t[i], i + 1
    while i < len(t):
        if t[i] == "\\":
            i += 2
        elif t[i] == q:
            return i + 1
        elif q == "`" and t[i:i + 2] == "${":
            i = _skip_group(t, i + 1)
        else:
            i += 1
    return i


def _skip_group(t: str, i: int) -> int:
    depth = 0
    while i < len(t):
        c = t[i]
        if c in "\"'`":
            i = _skip_str(t, i)
            continue
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i


def _arg_end(t: str, i: int) -> int:
    """End of the expression starting at i: the next top-level ',', ')' or ';'."""
    while i < len(t):
        c = t[i]
        if c in "\"'`":
            i = _skip_str(t, i)
        elif c in "({[":
            i = _skip_group(t, i)
        elif c in ",;)":
            return i
        else:
            i += 1
    return i


def _plus_terms(expr: str) -> list[str]:
    terms, start, i = [], 0, 0
    while i < len(expr):
        c = expr[i]
        if c in "\"'`":
            i = _skip_str(expr, i)
        elif c in "({[":
            i = _skip_group(expr, i)
        else:
            if c == "+":
                terms.append(expr[start:i])
                start = i + 1
            i += 1
    terms.append(expr[start:])
    return [t.strip() for t in terms if t.strip()]


_ASSIGN = re.compile(r"\b(\w+)\s*(?::[^=;\n,(){}]{1,60}?)?\s*=(?![=>])\s*(?=[\"'`\w(])")
_URLISH = re.compile(r"url|uri|path|endpoint|prefix|resource|route|api|base|host|origin", re.I)  # not `courseId`


class _Env:
    """Same-file `name = <expr>` assignments, resolved to the nearest one before the use."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.assigns: dict[str, list[tuple[int, str]]] = defaultdict(list)
        for m in _ASSIGN.finditer(text):
            end = _arg_end(text, m.end())
            nl = text.find("\n", m.end())
            if 0 <= nl < end and not text[m.end():nl].rstrip().endswith("+"):
                end = nl
            self.assigns[m.group(1)].append((m.start(), text[m.end():end]))

    def lookup(self, name: str, pos: int) -> str | None:
        before = [rhs for p, rhs in self.assigns.get(name, []) if p < pos]
        return before[-1] if before else None


def _tokens(expr: str, env: _Env, pos: int, depth: int = 0) -> list[tuple[str, str]]:
    """Expression -> [("lit", text) | ("var", name)] for `+` chains, template literals and identifiers."""
    out: list[tuple[str, str]] = []
    for term in _plus_terms(expr):
        term = re.sub(r"\s+as\s+\w+$", "", term).strip()
        while term.startswith("(") and _skip_group(term, 0) == len(term):
            term = term[1:-1].strip()
        if term[:1] in "\"'":
            out.append(("lit", term[1:_skip_str(term, 0) - 1]))
        elif term.startswith("`"):
            body, i = term[1:_skip_str(term, 0) - 1], 0
            while i < len(body):
                j = body.find("${", i)
                if j < 0:
                    out.append(("lit", body[i:]))
                    break
                out.append(("lit", body[i:j]))
                k = _skip_group(body, j + 1)
                out.extend(_tokens(body[j + 2:k - 1], env, pos, depth + 1))
                i = k
        elif m := re.fullmatch(r"((?:this\.|\w+\.)*)(\w+)", term):
            value = env.lookup(m.group(2), pos) if depth < 4 and _URLISH.search(m.group(2)) else None
            if value is not None:
                out.extend(_tokens(value, env, pos, depth + 1))
            else:
                out.append(("var", ("this." if m.group(1).startswith("this.") else "") + m.group(2)))
        else:
            out.append(("var", ""))
    return out


def _call_path(expr: str, env: _Env, pos: int) -> tuple[str, ...] | None:
    toks = _tokens(expr, env, pos)
    while toks and toks[0][0] == "var":  # an unresolved host/base constant in front of a literal path
        name = toks[0][1]
        if name.startswith("this.") or not _HOSTLIKE.search(name) or len(toks) < 2 or toks[1][0] != "lit":
            return None
        toks = toks[1:]
    text = "".join(v if k == "lit" else PARAM for k, v in toks)
    if m := re.match(r"https?://([^/]*)", text):
        if not re.match(r"localhost|127\.", m.group(1)):
            return None  # an external service, not this repository's backend
        text = text[m.end():]
    segs = segments(text)
    if (not segs or all(s in ("*", "**") for s in segs) or _STATIC_EXT.search(segs[-1])
            or any(re.search(r"[^\w\-.*~%@:]", s) for s in segs)):
        return None
    return segs


_HTTP_CALL = re.compile(r"(?<![\w.])(?:fetch\s*(?=\()|(?:this\.)?(?:http|httpClient|axios)\.(get|post|put|patch|delete|request)\b)")
_TRPC_CALL = re.compile(
    r"\b(?:trpc|utils)\.((?:\w+\.)+?)(?:useQuery|useMutation|useInfiniteQuery|useSuspenseQuery|"
    r"useSuspenseInfiniteQuery|invalidate|fetch|prefetch|setData|getData|cancel)\b"
)
_DESCRIPTOR = re.compile(r"method:\s*\"(GET|POST|PUT|DELETE|PATCH)\",\s*path:\s*\"([^\"]*)\"")


_TS_TOKEN = re.compile(r"(\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?\*/", re.S)


def _without_comments(text: str) -> str:
    return _TS_TOKEN.sub(lambda m: m.group(1) or re.sub(r"[^\n]", " ", m.group(0)), text)


def extract_calls(rel: str, text: str) -> list[Call]:
    text = _without_comments(text)
    calls: list[Call] = []
    env = _Env(text) if re.search(r"fetch|http|axios", text) else None
    line = lambda pos: text.count("\n", 0, pos) + 1  # noqa: E731
    for m in _HTTP_CALL.finditer(text) if env else ():
        i = m.end()
        while text[i:i + 1].isspace():
            i += 1
        if text[i:i + 1] == "<":
            i = _close(text[:i + 400], i, "<", ">")
            while text[i:i + 1].isspace():
                i += 1
        if text[i:i + 1] != "(":
            continue
        i += 1
        while text[i:i + 1].isspace():
            i += 1
        end = _arg_end(text, i)
        segs = _call_path(text[i:end], env, m.start())
        if segs is None:
            continue
        verb = (m.group(1) or "").upper()
        if verb == "REQUEST":
            verb = ""
        elif not m.group(1):  # fetch(url, { method })
            options = text[end:_close(text[:i + 1500], i - 1)]
            mm = re.search(r"\bmethod:\s*[\"'](\w+)[\"']", options)
            verb = mm.group(1).upper() if mm else ("" if re.search(r"\bmethod\b", options) else "GET")
        calls.append(Call(verb, segs, rel, line(m.start())))
    if "makeRequest" in text or "makeUpdateRequest" in text:  # keycloak-admin-client descriptors
        base = re.search(r"super\(\s*client\s*,\s*\{\s*path:\s*\"([^\"]*)\"", text)
        for m in _DESCRIPTOR.finditer(text):
            segs = segments(f"{base.group(1) if base else ''}/{m.group(2)}")
            if base and segs:
                calls.append(Call(m.group(1), segs, rel, line(m.start())))
    for m in _TRPC_CALL.finditer(text):
        calls.append(Call("", tuple(m.group(1).rstrip(".").split(".")), rel, line(m.start()), "trpc"))
    return calls


# --------------------------------------------------------------------------- matching


def _fit(call: Call, route: Route) -> tuple[int, int, int] | None:
    """Rank key (weak, catch-all, -exact literals) if the call can hit the route, else None."""
    if call.method and route.method and call.method != route.method:
        return None
    r = route.segs
    if all(s in ("*", "**") for s in r):
        return None  # `/{id}` alone would swallow every one-segment call
    catch = bool(r) and r[-1] == "**"
    if catch:
        r = r[:-1]
        if len(call.segs) <= len(r):
            return None
        head = call.segs[:len(r)]
    else:
        if len(call.segs) != len(r):
            return None
        head = call.segs
    weak = exact = 0
    for c, s in zip(head, r):
        if c == s and c != "*":
            exact += 1
        elif s == "*":
            pass
        elif c == "*":
            weak += 1  # a call parameter standing in for a literal route segment: a guess
        else:
            return None
    return weak, int(catch), -exact


def link(calls: list[Call], routes: list[Route], leaves: dict[tuple[str, ...], str]) -> HttpLinks:
    routes = sorted(set(routes))
    result = HttpLinks(calls=calls, routes=routes + [Route("", k, f) for k, f in sorted(leaves.items())])
    by_len: dict[int, list[Route]] = defaultdict(list)
    for r in routes:
        by_len[len(r.segs)].append(r)
    catch_all = [r for r in routes if r.segs and r.segs[-1] == "**"]
    for call in calls:
        if call.kind == "trpc":
            target = leaves.get(call.segs)
            route = Route("", call.segs, target) if target else None
        else:
            ranked = [(k, r) for r in {*by_len.get(len(call.segs), []), *catch_all} if (k := _fit(call, r))]
            best = min((k for k, _ in ranked), default=None)
            hits = {r for k, r in ranked if k == best}
            unique = best is not None and best[0] == 0 and len({r.file for r in hits}) == 1
            route = min(hits, key=lambda r: (r.segs, r.method)) if unique else None
        if route and route.file != call.file:
            result.matches.append((call, route))
            result.file_edges[(call.file, route.file)] += 1
    return result


def detect_http_links(files: Iterable[tuple[str, str]]) -> HttpLinks:
    """Run the whole pipeline over (repo-relative path, source text) pairs."""
    classes: list[_JavaClass] = []
    routes: list[Route] = []
    calls: list[Call] = []
    defs: dict[str, dict[str, _Router]] = {}
    imports: dict[str, dict[str, tuple[str, str]]] = {}
    for rel, text in files:
        if rel.endswith(".java"):
            classes.extend(java_classes(rel, text))
            continue
        routes += next_routes(rel, text) + nest_routes(rel, text)
        r, imp = trpc_routers(rel, text)
        if r:
            defs[rel], imports[rel] = r, imp
        calls += extract_calls(rel, text)
    routes += java_routes(classes)
    return link(calls, routes, trpc_leaves(defs, imports))


def ui_edges(
    links: HttpLinks,
    module_of_file: Callable[[str], str | None],
    file_ids: set[str],
    module_ids: set[str],
    zone_of_file: Callable[[str], str],
) -> list[dict]:
    """Bundle edges: module -> module and file -> file `http:` edges (summed call sites, shipped files).

    Each edge carries the zone of the calling file and of the matched route file. A module pair whose
    calls reach route files in several zones is split into one edge per zone pair, id suffixed
    `@<sourceZone>-><targetZone>`, so a Spring module that mixes controllers and services still shows
    its controller arrows as API.
    """
    flags = {"edge_type": "http_call", "is_cycle": False, "is_layer_violation": False, "is_intended_mismatch": False}
    modules: Counter = Counter()
    files: Counter = Counter()
    for (src, dst), weight in links.file_edges.items():
        a, b = module_of_file(src), module_of_file(dst)
        zones = (zone_of_file(src), zone_of_file(dst))
        if a and b and a != b and a in module_ids and b in module_ids:
            modules[(a, b, *zones)] += weight
        if src in file_ids and dst in file_ids:
            files[(src, dst, *zones)] += weight
    pairs = Counter((a, b) for a, b, _, _ in modules)

    def edge(a: str, b: str, sz: str, tz: str, weight: int, split: bool) -> dict:
        return {"id": f"http:{a}->{b}" + (f"@{sz}->{tz}" if split else ""), "source_id": a, "target_id": b,
                "weight": weight, **flags, "source_zone": sz, "target_zone": tz}

    return [edge(a, b, sz, tz, w, pairs[(a, b)] > 1) for (a, b, sz, tz), w in sorted(modules.items())] + [
        edge(a, b, sz, tz, w, False) for (a, b, sz, tz), w in sorted(files.items())
    ]
