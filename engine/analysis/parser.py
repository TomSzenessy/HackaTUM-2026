"""Stage 2: parse every discovered file with the plugin of its language (engine/languages).

The code model (`ParsedFile`, `ClassInfo`, `MethodInfo`) lives in `engine.core.code`; the Java and
TypeScript parsers in their plugins, ArchUnit extraction in `engine.intended.archunit_rules`.
"""

from __future__ import annotations

from engine.core.code import ParsedFile, SourceFile


def parse_source_file(sf: SourceFile) -> ParsedFile:
    """Parse a single source file deterministically with the plugin of its language.

    Raises ValueError for a language without a plugin, so a new extension can never fall through
    to another language's parser.
    """
    from engine.languages import plugin_for

    raw_bytes = sf.abs_path.read_bytes()
    text = raw_bytes.decode("utf-8", errors="replace")
    return plugin_for(sf.language).parse(sf, raw_bytes, text)


def parse_source_files(files: list[SourceFile]) -> list[ParsedFile]:
    """Parse every file, then let each plugin link what spans files (C++ out-of-line methods to their class)."""
    from engine.languages import plugins

    parsed = [parse_source_file(sf) for sf in files]
    for plugin in plugins():
        link = getattr(plugin, "link", None)
        if link is not None:
            parsed = link(parsed)
    return parsed
