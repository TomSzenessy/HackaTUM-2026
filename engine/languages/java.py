"""Java: package/FQN import resolution, same-package references, Maven/Gradle modules."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from engine.languages.base import ResolvedImport

if TYPE_CHECKING:
    from engine.filters import SourceFile
    from engine.parser import ParsedFile

MIN_BUILD_ROOTS = 3


def build_java_index(parsed_files: list[ParsedFile]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Build FQN -> rel_path and package -> [rel_path] indices for Java files."""
    fqn_to_file: dict[str, str] = {}
    pkg_to_files: dict[str, list[str]] = defaultdict(list)
    for pf in parsed_files:
        if pf.source.language != "java" or not pf.package_name:
            continue
        pkg = pf.package_name
        pkg_to_files[pkg].append(pf.source.rel_path)
        stem = PurePosixPath(pf.source.rel_path).stem
        fqn_to_file[f"{pkg}.{stem}"] = pf.source.rel_path
        for cls in pf.classes:
            fqn_to_file[f"{pkg}.{cls.name}"] = pf.source.rel_path
    return fqn_to_file, pkg_to_files


class JavaResolver:
    def __init__(self, parsed_files: list[ParsedFile]) -> None:
        self.fqn_to_file, self.pkg_to_files = build_java_index(parsed_files)
        self.prefixes = {
            ".".join(pf.package_name.split(".")[:3]) for pf in parsed_files
            if pf.source.language == "java" and pf.package_name
        }
        self.class_names_by_pkg: dict[str, dict[str, str]] = defaultdict(dict)
        for pf in parsed_files:
            if pf.source.language == "java" and pf.package_name:
                self.class_names_by_pkg[pf.package_name][PurePosixPath(pf.source.rel_path).stem] = pf.source.rel_path

    def same_package_refs(self, pf: ParsedFile) -> list[str]:
        """Java types used from the same package need no import statement (#15)."""
        names = self.class_names_by_pkg.get(pf.package_name or "", {})
        own = PurePosixPath(pf.source.rel_path).stem
        if len(names) <= 1:
            return []
        try:
            text = pf.source.abs_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        # Blank comments and strings but keep newlines so match offsets give real line numbers.
        text = re.sub(
            r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"",
            lambda m: re.sub(r"[^\n]", " ", m.group(0)),
            text,
            flags=re.S,
        )
        first_line: dict[str, int] = {}
        for match in re.finditer(r"\b([A-Z][A-Za-z0-9_]*)\b", text):
            name = match.group(1)
            if name in names and name != own and name not in first_line:
                first_line[name] = text.count("\n", 0, match.start()) + 1
        return sorted(f"{names[n]}#{line}" for n, line in first_line.items())

    def resolve(self, pf: ParsedFile) -> list[ResolvedImport]:
        out: list[ResolvedImport] = []
        for imp in pf.imports:
            targets: list[str] = []
            if imp.endswith(".*"):
                # Cap wildcard expansion for determinism and to avoid exploding huge packages
                targets = sorted(self.pkg_to_files.get(imp[:-2], []))[:15]
            else:
                exact = self.fqn_to_file.get(imp)
                if exact:
                    targets = [exact]
                else:
                    # Static member import: foo.bar.ClassName.MEMBER -> foo.bar.ClassName
                    parent_fqn = imp.rsplit(".", 1)[0] if "." in imp else ""
                    if parent_fqn in self.fqn_to_file:
                        targets = [self.fqn_to_file[parent_fqn]]
            internal = any(imp.startswith(p + ".") for p in self.prefixes)
            out.append(ResolvedImport(targets, pf.import_lines.get(imp, 1), internal))
        for ref in self.same_package_refs(pf):
            ref_path, _, ref_line = ref.rpartition("#")
            out.append(ResolvedImport([ref_path], int(ref_line), False))
        return out


class JavaPlugin:
    name = "java"
    languages = ("java",)
    extensions = {".java": "java"}
    coverage_key = "java"
    build_markers: tuple[str, ...] = ()  # Maven/Gradle units are found by their `src/main/java` folder

    def is_excluded(self, rel_path: str, filename: str) -> bool:
        return False  # the shared rules in engine.config cover Java (Test.java, IT.java, ...)

    def module_of(self, rel_path: str, language: str) -> str:
        from engine.filters import infer_module

        return infer_module(rel_path, language)

    def layer_of(self, rel_path: str, language: str) -> str:
        from engine.filters import infer_layer

        return infer_layer(rel_path, language)

    def assign_modules(self, files: list[SourceFile], roots: set[str]) -> list[SourceFile]:
        """Every directory holding `src/main/java` is a Maven/Gradle module when there are several."""
        java_roots = {
            f.rel_path.split("/src/main/java/", 1)[0]
            for f in files
            if "/src/main/java/" in f"/{f.rel_path}"
        }
        java_roots = {"" if r.startswith("src/main/java") else r for r in java_roots}
        if len(java_roots) < MIN_BUILD_ROOTS:
            return files
        out = []
        for f in files:
            if "/src/main/java/" in f"/{f.rel_path}":
                root = f.rel_path.split("/src/main/java/", 1)[0] if not f.rel_path.startswith("src/main/java/") else ""
                module = f"java:{root or 'root'}"
                f = replace(f, module=module) if module != f.module else f
            out.append(f)
        return out

    def parse(self, sf: SourceFile, raw: bytes, text: str) -> ParsedFile:
        from engine.parser import _parse_java

        return _parse_java(sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]) -> JavaResolver:
        return JavaResolver(parsed_files)
