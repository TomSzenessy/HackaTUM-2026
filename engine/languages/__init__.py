"""Language plugins: one place per language for everything the pipeline needs to know.

- `java.py`, `typescript.py` (TypeScript, TSX, JavaScript): dedicated plugins
- `cfamily.py`: C and C++ together (header language by content, one include resolver, out-of-line methods)
- `python.py`: Python (packages as modules, Python layers, imports by string)
- `generic.py`: one tree-sitter plugin driven by a small spec per language, covering Go,
  Kotlin, Scala, C#, PHP, Rust, Ruby and Swift (`GENERIC_SPECS`)

A new language is a new `LanguageSpec` (or a dedicated plugin) in `plugins()`; filters, parser
and graph ask `language_for` / `plugin_for` and need no change.
"""

from __future__ import annotations

from functools import lru_cache

from engine.languages.base import LanguageSupport, ResolvedImport, Resolver, marker_matches


@lru_cache(maxsize=1)
def plugins() -> tuple[LanguageSupport, ...]:
    from engine.languages.cfamily import CFamilyPlugin
    from engine.languages.generic import GENERIC_PLUGINS
    from engine.languages.java import JavaPlugin
    from engine.languages.python import PythonPlugin
    from engine.languages.typescript import TypeScriptPlugin

    return (JavaPlugin(), TypeScriptPlugin(), CFamilyPlugin(), PythonPlugin(), *GENERIC_PLUGINS)


@lru_cache(maxsize=1)
def _by_extension() -> dict[str, tuple[LanguageSupport, str]]:
    table: dict[str, tuple[LanguageSupport, str]] = {}
    for plugin in plugins():
        for ext, language in plugin.extensions.items():
            table.setdefault(ext, (plugin, language))
    return table


@lru_cache(maxsize=1)
def _by_language() -> dict[str, LanguageSupport]:
    return {language: plugin for plugin in plugins() for language in plugin.languages}


def language_for(filename: str) -> tuple[LanguageSupport, str] | None:
    """The plugin and language id of a source file name, by its extension; None if unsupported."""
    dot = filename.rfind(".")
    return _by_extension().get(filename[dot:].lower()) if dot > 0 else None


def plugin_for(language: str) -> LanguageSupport:
    try:
        return _by_language()[language]
    except KeyError:
        raise ValueError(f"No language plugin for {language!r}") from None


def supported_languages() -> list[str]:
    return sorted(_by_language())


__all__ = [
    "LanguageSupport",
    "ResolvedImport",
    "Resolver",
    "language_for",
    "marker_matches",
    "plugin_for",
    "plugins",
    "supported_languages",
]
