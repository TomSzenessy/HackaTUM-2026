"""Intended dependencies stated in the repository's Markdown documentation (#39).

Deterministic, no model calls. Two kinds of statements are read from `.md`/`.mdx` files:

- diagrams: arrows in Mermaid `graph`/`flowchart` blocks and PlantUML blocks (`A --> B`)
  become `allowed` rules ("A depends on B, as documented")
- sentences: fixed English and German patterns ("X must not depend on Y", "X darf nicht auf
  Y zugreifen") become `forbidden` rules; "X may only use Y" / "X darf nur Y nutzen" become
  `allowed` rules

A name from the docs becomes a `Selector` only when it resolves to something that exists in the
parsed sources (`resolve_name`); anything else is dropped, so the docs never invent modules.
Documentation rules are `declared` (the project states them) but not `enforced`: they shape the
intended graph and never flag an actual edge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from engine.intended.model import FileFacts, IntendedRule, Selector

StatementKind = Literal["forbidden", "allowed"]


@dataclass(frozen=True)
class DocStatement:
    """One dependency statement as written, before its names are resolved."""

    kind: StatementKind
    source: str
    target: str
    line: int  # 1-indexed line in the document
    origin: Literal["mermaid", "plantuml", "sentence"]


# --- diagrams ---------------------------------------------------------------------------------

_FENCE = re.compile(r"^(\s*)(```|~~~)\s*([\w-]*)[^\n]*$")
_MERMAID_ARROW = re.compile(r"\s*(?:-{2,}>|-\.+->|={2,}>)\s*(?:\|[^|]*\|\s*)?")
_MERMAID_TEXT_ARROW = re.compile(r"(?:--|==|-\.)\s+[^-=.>|][^>]*?\s+(?:-{2,}>|={2,}>|\.->)")
_MERMAID_NODE = re.compile(r"^([A-Za-z_@][\w.\-/:@]*)\s*(?:(\[\[|\[\(|\(\(|\[|\(|\{\{|\{|>)(.*?)(\]\]|\)\]|\)\)|\]|\)|\}\}|\}))?\s*$")
_PLANTUML_EDGE = re.compile(
    r'^\s*(\[[^\]]+\]|"[^"]+"|[\w.\-/:]+)\s*(-+>|\.+>|-+\[[^\]]*\]->)\s*(\[[^\]]+\]|"[^"]+"|[\w.\-/:]+)'
)
_PLANTUML_ALIAS = re.compile(
    r'^\s*(?:component|package|node|rectangle|folder|frame|module|class|interface)\s+'
    r'(?:"([^"]+)"|\[([^\]]+)\]|([\w.\-/:]+))\s+as\s+([\w.\-]+)'
)


def _mermaid_label(raw: str) -> str:
    text = raw.strip().strip('"').strip("'")
    return re.split(r"<br\s*/?>|\\n", text)[0].strip()


def _parse_mermaid(lines: list[tuple[int, str]]) -> list[DocStatement]:
    body = [(n, t.strip()) for n, t in lines if t.strip() and not t.strip().startswith("%%")]
    if not body or not re.match(r"^(graph|flowchart)\b", body[0][1]):
        return []
    labels: dict[str, str] = {}
    edges: list[tuple[int, str, str]] = []
    for n, text in body[1:]:
        if re.match(r"^(subgraph|end|style|classDef|class|click|linkStyle|direction)\b", text):
            continue
        text = _MERMAID_TEXT_ARROW.sub("-->", text)
        parts = _MERMAID_ARROW.split(text)
        groups: list[list[str]] = []
        for part in parts:
            ids = []
            for chunk in part.split("&"):
                m = _MERMAID_NODE.match(chunk.strip().rstrip(";"))
                if not m:
                    continue
                node_id, label = m.group(1), m.group(3)
                if label:
                    labels[node_id] = _mermaid_label(label)
                ids.append(node_id)
            groups.append(ids)
        for left, right in zip(groups, groups[1:]):
            edges.extend((n, a, b) for a in left for b in right)
    return [
        DocStatement("allowed", labels.get(a, a), labels.get(b, b), n, "mermaid")
        for n, a, b in edges
    ]


def _plantuml_name(raw: str, aliases: dict[str, str]) -> str:
    name = raw.strip().strip("[]").strip('"').strip()
    return aliases.get(name, name)


def _parse_plantuml(lines: list[tuple[int, str]]) -> list[DocStatement]:
    aliases: dict[str, str] = {}
    out: list[DocStatement] = []
    for n, text in lines:
        alias = _PLANTUML_ALIAS.match(text)
        if alias:
            aliases[alias.group(4)] = next(g for g in alias.groups()[:3] if g)
            continue
        edge = _PLANTUML_EDGE.match(text)
        if edge:
            out.append(
                DocStatement("allowed", _plantuml_name(edge.group(1), aliases), _plantuml_name(edge.group(3), aliases), n, "plantuml")
            )
    return out


# --- sentences --------------------------------------------------------------------------------

_NAME = r"(?:the\s+|die\s+|der\s+|das\s+|den\s+|dem\s+)?(@?[A-Za-z][\w.\-/:@]*)(?:\s+(?:layer|module|package|component|schicht|modul|paket|komponente))?"
_DEP_VERB_EN = r"(?:depend\s+(?:on|upon)|import|use|access|call|reference)"
_SENTENCES: tuple[tuple[StatementKind, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in (
        ("forbidden", rf"(?<![\w@]){_NAME}\s+(?:must|should|shall|may|can)\s*(?:not|never|n't)\s+{_DEP_VERB_EN}\s+{_NAME}"),
        ("forbidden", rf"(?<![\w@]){_NAME}\s+(?:cannot|is\s+not\s+allowed\s+to|are\s+not\s+allowed\s+to|never)\s+{_DEP_VERB_EN}\s+{_NAME}"),
        ("forbidden", rf"(?<![\w@])no\s+(?:dependencies|dependency|imports|calls)\s+from\s+{_NAME}\s+(?:to|on|into)\s+{_NAME}"),
        ("allowed", rf"(?<![\w@]){_NAME}\s+(?:must|should|shall|may|can)\s+only\s+{_DEP_VERB_EN}\s+{_NAME}"),
        ("allowed", rf"(?<![\w@]){_NAME}\s+only\s+(?:depends\s+on|imports|uses|accesses|calls)\s+{_NAME}"),
        ("forbidden", rf"(?<![\w@]){_NAME}\s+(?:darf|dürfen|soll|sollen)\s+(?:nicht|nie|niemals)\s+(?:auf|von)\s+{_NAME}\s+(?:zugreifen|abhängen|aufrufen)"),
        ("forbidden", rf"(?<![\w@]){_NAME}\s+(?:darf|dürfen|soll|sollen)\s+{_NAME}\s+(?:nicht|nie|niemals)\s+(?:importieren|verwenden|nutzen|aufrufen|benutzen)"),
        ("allowed", rf"(?<![\w@]){_NAME}\s+(?:darf|dürfen|soll|sollen)\s+nur\s+(?:auf|von)\s+{_NAME}\s+(?:zugreifen|abhängen)"),
        ("allowed", rf"(?<![\w@]){_NAME}\s+(?:darf|dürfen|soll|sollen)\s+nur\s+{_NAME}\s+(?:importieren|verwenden|nutzen|aufrufen|benutzen)"),
    )
)
_STOPWORDS = frozenset({
    "a", "an", "any", "anything", "all", "it", "this", "that", "these", "those", "code", "you", "we", "they",
    "nothing", "everything", "ein", "eine", "es", "er", "sie", "man", "nichts", "alles",
})


def _plain(line: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)  # links keep their text
    return re.sub(r"[`*_]", "", text)


def _parse_sentences(lines: list[tuple[int, str]]) -> list[DocStatement]:
    out: list[DocStatement] = []
    for n, raw in lines:
        text = _plain(raw)
        for kind, pattern in _SENTENCES:
            for m in pattern.finditer(text):
                a, b = m.group(1).rstrip(".,;:"), m.group(2).rstrip(".,;:")
                if a and b and a.lower() not in _STOPWORDS and b.lower() not in _STOPWORDS:
                    out.append(DocStatement(kind, a, b, n, "sentence"))
    return out


def parse_doc_statements(text: str) -> list[DocStatement]:
    """All dependency statements of one Markdown document, in document order."""
    lines = text.splitlines()
    statements: list[DocStatement] = []
    prose: list[tuple[int, str]] = []
    i = 0
    while i < len(lines):
        fence = _FENCE.match(lines[i])
        if fence:
            marker, lang = fence.group(2), fence.group(3).lower()
            block: list[tuple[int, str]] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(marker):
                block.append((i + 1, lines[i]))
                i += 1
            if lang == "mermaid":
                statements += _parse_mermaid(block)
            elif lang in ("plantuml", "puml", "uml"):
                statements += _parse_plantuml(block)
            i += 1
            continue
        if lines[i].strip().startswith("@startuml"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("@enduml"):
                block.append((i + 1, lines[i]))
                i += 1
            statements += _parse_plantuml(block)
            i += 1
            continue
        prose.append((i + 1, lines[i]))
        i += 1
    statements += _parse_sentences(prose)
    return sorted(statements, key=lambda s: (s.line, s.origin, s.source, s.target))


# --- resolving names --------------------------------------------------------------------------

_LAYER_WORDS: dict[str, str] = {
    "web": "web", "controller": "web", "controllers": "web", "rest": "web",
    "service": "service", "services": "service",
    "repository": "repository", "repositories": "repository", "persistence": "repository", "dao": "repository",
    "domain": "domain", "model": "domain", "models": "domain", "entity": "domain", "entities": "domain",
    "client": "client", "frontend": "client",
    "shared": "shared", "common": "shared", "util": "shared", "utils": "shared",
}


@dataclass(frozen=True)
class Vocabulary:
    """What a documented name may refer to, built once from the parsed sources."""

    modules: dict[str, str]  # lower-case short name or full id -> module id
    layers: frozenset[str]
    classes: dict[str, str]  # class name -> rel_path, only for unique class names
    files: tuple[FileFacts, ...]

    @classmethod
    def of(cls, files: dict[str, FileFacts], packages: dict[str, str] | None = None) -> Vocabulary:
        """`packages`: workspace package name -> folder, so `@acme/ui` names the module of that folder."""
        facts = tuple(files[p] for p in sorted(files))
        modules: dict[str, str] = {}
        all_modules = sorted({f.module for f in facts if f.module})
        for module in all_modules:
            modules[module.lower()] = module
            modules.setdefault(module.split(":", 1)[-1].lower(), module)
        last: dict[str, list[str]] = {}
        for module in all_modules:  # `lib` for `web:packages/lib`, when no other module ends the same
            last.setdefault(module.split(":", 1)[-1].rsplit("/", 1)[-1].lower(), []).append(module)
        for name, mods in sorted(last.items()):
            if len(mods) == 1:
                modules.setdefault(name, mods[0])
        for name, folder in sorted((packages or {}).items()):
            owners = {f.module for f in facts if f.module and f.rel_path.startswith(folder + "/")}
            if len(owners) == 1:
                modules.setdefault(name.lower(), owners.pop())
        counts: dict[str, list[str]] = {}
        for f in facts:
            counts.setdefault(f.class_name, []).append(f.rel_path)
        classes = {name: paths[0] for name, paths in counts.items() if len(paths) == 1}
        return cls(modules, frozenset(f.layer for f in facts), classes, facts)


def resolve_name(name: str, vocab: Vocabulary) -> Selector | None:
    """Module, then layer, then unique class, then path, then Java package; None when nothing matches."""
    key = name.strip().strip(".:/").lower()
    if key in vocab.modules:  # exact names first: module ids, `@scope/pkg`, unique last segments
        return Selector(module=vocab.modules[key])
    if not key:
        return None
    for candidate in (key, key[:-1] if key.endswith("s") else None, re.sub(r"[\s_-]*(module|modul)$", "", key)):
        if candidate and candidate in vocab.modules:
            return Selector(module=vocab.modules[candidate])
    layer = _LAYER_WORDS.get(key)
    if layer and layer in vocab.layers:
        return Selector(layer=layer)
    stripped = name.strip()
    if stripped in vocab.classes:
        return Selector(path_glob=vocab.classes[stripped])
    if "/" in stripped:
        glob = stripped.strip("/") + "/*"
        if any(f.rel_path.startswith(stripped.strip("/") + "/") for f in vocab.files):
            return Selector(path_glob=glob)
    if "." in stripped and any(
        f.package and (f.package == stripped or f.package.startswith(stripped + ".")) for f in vocab.files
    ):
        return Selector(package_prefix=stripped)
    return None


def rules_from_docs(
    documents: list[tuple[str, str]],
    files: dict[str, FileFacts],
    provider: str = "documentation",
    packages: dict[str, str] | None = None,
) -> list[IntendedRule]:
    """`(rel_path, text)` documents -> non-enforced, declared rules whose names resolve."""
    vocab = Vocabulary.of(files, packages)
    rules: list[IntendedRule] = []
    seen: set[tuple[str, str, str]] = set()
    for rel, text in sorted(documents):
        for index, st in enumerate(parse_doc_statements(text), start=1):
            source, target = resolve_name(st.source, vocab), resolve_name(st.target, vocab)
            if source is None or target is None or source == target:
                continue
            key = (st.kind, source.label(), target.label())
            if key in seen:
                continue
            seen.add(key)
            verb = "must not depend on" if st.kind == "forbidden" else "depends on"
            rules.append(
                IntendedRule(
                    name=f"docs:{rel}#{index}",
                    kind=st.kind,
                    source=source,
                    target=target,
                    message=f"docs:{rel}:{st.line}: {st.source} {verb} {st.target} ({st.origin})",
                    declared=True,
                    provider=provider,
                    file=rel,
                    line=st.line,
                    enforced=False,
                )
            )
    return rules


def read_documents(repo_root: Path, paths: list[Path]) -> list[tuple[str, str]]:
    docs: list[tuple[str, str]] = []
    for path in paths:
        try:
            rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
            docs.append((rel, path.read_text(encoding="utf-8", errors="replace")))
        except (OSError, ValueError):
            continue
    return sorted(docs)
