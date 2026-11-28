"""Small measurements that do not depend on the language: source access, copied methods, document sections."""
import re
from collections import defaultdict


class Source:
    """Cached access to source lines of the analysed files."""

    def __init__(self, units):
        self.paths = {u.path: u.parsed.source.abs_path for u in units}
        self.cache = {}

    def lines(self, rel):
        if rel not in self.cache:
            self.cache[rel] = self.paths[rel].read_text(encoding="utf-8", errors="replace").split("\n")
        return self.cache[rel]

    def text(self, rel):
        return "\n".join(self.lines(rel))

    def code(self, rel, start, end=None, pad=0, cap=24, marks=None, note=""):
        """An excerpt for the page. `marks` are [from, to, label] ranges to shade; without them start..end is shaded."""
        lines = self.lines(rel)
        end = end or start
        low = max(1, start - pad)
        high = min(len(lines), end + pad, low + cap - 1)
        return {"file": rel, "from": low, "lines": [l[:160] for l in lines[low - 1:high]],
                "marks": marks if marks is not None else [[start, end, note]], "more": max(0, end + pad - high)}


def clone_groups(methods, min_tokens, min_lines):
    """Methods with the same syntax shape and mostly the same names, biggest saving first."""
    by_shape = defaultdict(list)
    for m in methods:
        if m["tokens"] >= min_tokens and m["loc"] >= min_lines:
            by_shape[m["hash"]].append(m)
    groups = []
    for items in by_shape.values():
        if len(items) < 2:
            continue
        # greedy partition: a seed that matches nobody must not hide a pair among the rest
        rest = items
        while len(rest) >= 2:
            first = rest[0]
            close = [first] + [m for m in rest[1:] if len(m["names"] & first["names"]) / max(1, len(m["names"] | first["names"])) >= 0.5]
            if len(close) >= 2:
                groups.append(close)
            taken = {id(m) for m in close}
            rest = [m for m in rest if id(m) not in taken]
    groups.sort(key=lambda g: (-g[0]["loc"] * (len(g) - 1), g[0]["file"], g[0]["start"]))
    return groups


def doc_chunks(docs, max_chunks, max_chars):
    """Markdown split at headings: [{path, heading, line, text}]."""
    chunks = []
    for rel, path in docs:
        heading, line, buffer, fenced = rel.rsplit("/", 1)[-1], 1, [], False
        rows = path.read_text(encoding="utf-8", errors="replace").splitlines() + ["# end"]
        for number, row in enumerate(rows, 1):
            if row.lstrip().startswith("```"):
                fenced = not fenced
            if not fenced and re.match(r"#{1,3}\s", row) or number == len(rows):
                body = "\n".join(buffer).strip()
                if len(body) >= 80:
                    chunks.append({"path": rel, "heading": heading[:90], "line": line, "text": body[:max_chars]})
                heading, line, buffer = row.lstrip("# ").strip(), number, []
            else:
                buffer.append(row)
        if len(chunks) >= max_chunks:
            break
    return chunks[:max_chunks]
