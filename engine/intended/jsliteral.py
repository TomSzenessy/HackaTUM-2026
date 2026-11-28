"""Read literal values out of JavaScript, TypeScript, JSON and JSONC config files (#39).

Lint and dependency configs are often code (`eslint.config.mjs`, `.dependency-cruiser.js`), so
they cannot be parsed as JSON. `JsSource` scans the text once (strings, comments, regex literals
and brackets aware), records every object property key with its nesting, and parses a value
only when it is a plain literal: objects, arrays, strings, numbers, booleans, null. Anything
computed (identifiers, calls, spreads, template expressions) raises `NotLiteral`, so a caller
skips that value instead of guessing.
"""

from __future__ import annotations

from dataclasses import dataclass

_IDENT_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$")
_IDENT = _IDENT_START | set("0123456789")
_REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")


class NotLiteral(ValueError):
    """The value is computed, not written out."""


@dataclass(frozen=True)
class KeyHit:
    name: str
    value_pos: int  # first character after the colon
    obj_open: int  # position of the `{` of the object holding the key


class JsSource:
    def __init__(self, text: str) -> None:
        self.text = text
        self.close: dict[int, int] = {}
        self.parent: dict[int, int | None] = {}  # bracket open -> enclosing bracket open
        self.keys: list[KeyHit] = []
        self._scan()

    # --- scanning ---------------------------------------------------------------------------

    def _skip_string(self, i: int) -> int:
        quote, t, n = self.text[i], self.text, len(self.text)
        i += 1
        while i < n and t[i] != quote:
            i += 2 if t[i] == "\\" else 1
        return i + 1

    def _skip_regex(self, i: int) -> int:
        t, n = self.text, len(self.text)
        i += 1
        in_class = False
        while i < n and t[i] != "\n":
            c = t[i]
            if c == "\\":
                i += 2
                continue
            if c == "[":
                in_class = True
            elif c == "]":
                in_class = False
            elif c == "/" and not in_class:
                i += 1
                while i < n and t[i].isalpha():
                    i += 1
                return i
            i += 1
        return i

    def _scan(self) -> None:
        t, n = self.text, len(self.text)
        stack: list[int] = []
        last = ""  # last significant character, to tell a regex literal from a division
        i = 0
        while i < n:
            c = t[i]
            if c in " \t\r\n":
                i += 1
                continue
            if t.startswith("//", i):
                j = t.find("\n", i)
                i = n if j < 0 else j
                continue
            if t.startswith("/*", i):
                j = t.find("*/", i + 2)
                i = n if j < 0 else j + 2
                continue
            if c in "'\"`":
                start = i
                i = self._skip_string(i)
                if stack and t[stack[-1]] == "{" and c != "`":
                    self._maybe_key(t[start + 1 : i - 1], i, stack[-1], last)
                last = c
                continue
            if c == "/" and (last == "" or last in _REGEX_BEFORE):
                i = self._skip_regex(i)
                last = "/"
                continue
            if c in "{[(":
                self.parent[i] = stack[-1] if stack else None
                stack.append(i)
            elif c in "}])":
                if stack:
                    self.close[stack.pop()] = i
            elif c in _IDENT_START:
                j = i
                while j < n and t[j] in _IDENT:
                    j += 1
                if stack and t[stack[-1]] == "{":
                    self._maybe_key(t[i:j], j, stack[-1], last)
                last = "a"
                i = j
                continue
            last = c
            i += 1

    def _maybe_key(self, name: str, end: int, obj_open: int, before: str) -> None:
        if before not in ("{", ","):
            return
        t, n = self.text, len(self.text)
        j = end
        while j < n and t[j] in " \t\r\n":
            j += 1
        if j < n and t[j] == ":":
            self.keys.append(KeyHit(name, j + 1, obj_open))

    # --- queries ----------------------------------------------------------------------------

    def find(self, *names: str) -> list[KeyHit]:
        """Every property whose key is one of `names`, in text order."""
        wanted = set(names)
        return [k for k in self.keys if k.name in wanted]

    def enclosing_objects(self, obj_open: int) -> list[int]:
        """`obj_open` and the `{` objects around it, innermost first (arrays in between are skipped)."""
        out: list[int] = []
        cur: int | None = obj_open
        while cur is not None:
            if self.text[cur] == "{":
                out.append(cur)
            cur = self.parent.get(cur)
        return out

    def keys_of(self, obj_open: int) -> dict[str, int]:
        """Direct property keys of one object -> value position (first occurrence wins)."""
        out: dict[str, int] = {}
        for k in self.keys:
            if k.obj_open == obj_open:
                out.setdefault(k.name, k.value_pos)
        return out

    def line_of(self, pos: int) -> int:
        return self.text.count("\n", 0, pos) + 1

    def value(self, pos: int) -> object:
        """The literal starting at `pos`; raises `NotLiteral` for computed values."""
        val, _ = _Parser(self.text).parse(pos)
        return val

    def value_or_none(self, pos: int) -> object | None:
        try:
            return self.value(pos)
        except NotLiteral:
            return None

    def list_items(self, pos: int) -> list[tuple[object, int]]:
        """Literal items and their source positions, or an empty list for computed values."""
        parser = _Parser(self.text)
        try:
            start = parser._ws(pos)
            if self.text[start:start + 1] == "[":
                return parser._array_items(start + 1)[0]
            value, _ = parser.parse(start)
            return [] if value is None else [(value, start)]
        except NotLiteral:
            return []


class _Parser:
    def __init__(self, text: str) -> None:
        self.t = text
        self.n = len(text)

    def _ws(self, i: int) -> int:
        t, n = self.t, self.n
        while i < n:
            if t[i] in " \t\r\n":
                i += 1
            elif t.startswith("//", i):
                j = t.find("\n", i)
                i = n if j < 0 else j
            elif t.startswith("/*", i):
                j = t.find("*/", i + 2)
                i = n if j < 0 else j + 2
            else:
                break
        return i

    def parse(self, i: int) -> tuple[object, int]:
        i = self._ws(i)
        if i >= self.n:
            raise NotLiteral("end of text")
        c = self.t[i]
        if c == "{":
            return self._object(i + 1)
        if c == "[":
            return self._array(i + 1)
        if c in "'\"`":
            return self._string(i)
        if c in "-0123456789":
            j = i + 1
            while j < self.n and (self.t[j].isalnum() or self.t[j] in "._"):
                j += 1
            try:
                return float(self.t[i:j]) if any(x in self.t[i:j] for x in ".eE") else int(self.t[i:j]), j
            except ValueError as exc:
                raise NotLiteral(self.t[i:j]) from exc
        for word, val in (("true", True), ("false", False), ("null", None), ("undefined", None)):
            if self.t.startswith(word, i) and (i + len(word) >= self.n or self.t[i + len(word)] not in _IDENT):
                return val, i + len(word)
        raise NotLiteral(self.t[i : i + 20])

    def _string(self, i: int) -> tuple[str, int]:
        quote = self.t[i]
        out: list[str] = []
        j = i + 1
        while j < self.n and self.t[j] != quote:
            if self.t[j] == "\\" and j + 1 < self.n:
                nxt = self.t[j + 1]
                out.append({"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt) if nxt in "ntr'\"`\\/" else "\\" + nxt)
                j += 2
                continue
            if quote == "`" and self.t.startswith("${", j):
                raise NotLiteral("template expression")
            out.append(self.t[j])
            j += 1
        return "".join(out), j + 1

    def _key(self, i: int) -> tuple[str, int]:
        i = self._ws(i)
        c = self.t[i] if i < self.n else ""
        if c in "'\"":
            return self._string(i)
        if c in _IDENT_START:
            j = i
            while j < self.n and self.t[j] in _IDENT:
                j += 1
            return self.t[i:j], j
        if c.isdigit():
            j = i
            while j < self.n and self.t[j].isdigit():
                j += 1
            return self.t[i:j], j
        raise NotLiteral(f"key {self.t[i:i + 10]!r}")

    def _object(self, i: int) -> tuple[dict, int]:
        out: dict = {}
        while True:
            i = self._ws(i)
            if i < self.n and self.t[i] == "}":
                return out, i + 1
            if self.t.startswith("...", i):
                raise NotLiteral("spread")
            key, i = self._key(i)
            i = self._ws(i)
            if i >= self.n or self.t[i] != ":":
                raise NotLiteral("shorthand or method")
            val, i = self.parse(i + 1)
            out[key] = val
            i = self._ws(i)
            if i < self.n and self.t[i] == ",":
                i += 1
            elif i < self.n and self.t[i] == "}":
                continue
            else:
                raise NotLiteral("object")

    def _array(self, i: int) -> tuple[list, int]:
        items, end = self._array_items(i)
        return [value for value, _ in items], end

    def _array_items(self, i: int) -> tuple[list[tuple[object, int]], int]:
        out: list[tuple[object, int]] = []
        while True:
            i = self._ws(i)
            if i < self.n and self.t[i] == "]":
                return out, i + 1
            if self.t.startswith("...", i):
                raise NotLiteral("spread")
            start = i
            val, i = self.parse(i)
            out.append((val, start))
            i = self._ws(i)
            if i < self.n and self.t[i] == ",":
                i += 1
            elif i < self.n and self.t[i] == "]":
                continue
            else:
                raise NotLiteral("array")
