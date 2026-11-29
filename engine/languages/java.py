"""Java: package/FQN import resolution, same-package references, Maven/Gradle modules."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace
from pathlib import PurePosixPath

from tree_sitter import Node

from engine.languages.base import MIN_BUILD_ROOTS, ResolvedImport

from engine.core.code import (
    ClassInfo, MethodInfo, ParsedFile, SourceFile, _collect_identifiers, _count_non_blank_loc,
    _get_cached_parser, _node_text, compute_lcom, cyclomatic_complexity,
)
from engine.languages.conventions import infer_layer, infer_module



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
        # Keep line offsets while hiding explicit imports, comments and literals.
        text = re.sub(
            r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\bimport\s+[^;]+;""",
            lambda m: re.sub(r"[^\n]", " ", m.group(0)),
            text,
            flags=re.S,
        )
        explicit = {imp.rsplit(".", 1)[-1] for imp in pf.imports}
        first_line: dict[str, int] = {}
        for match in re.finditer(r"\b([A-Z][A-Za-z0-9_]*)\b", text):
            name = match.group(1)
            if name in names and name not in explicit and name != own and name not in first_line:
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
        return False  # the shared rules in engine.core.config cover Java (Test.java, IT.java, ...)

    def rule_file_kind(self, filename: str) -> str | None:
        """ArchUnit test classes carry declared architecture rules (`IntendedContext.config_files["archunit"]`)."""
        is_archunit = filename.endswith(".java") and any(w in filename for w in ("Architecture", "ArchUnit", "ArchTest"))
        return "archunit" if is_archunit else None

    def module_of(self, rel_path: str, language: str) -> str:
        return infer_module(rel_path, language)

    def layer_of(self, rel_path: str, language: str) -> str:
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
        return _parse_java(sf, raw, text)

    def resolver(self, parsed_files: list[ParsedFile]) -> JavaResolver:
        return JavaResolver(parsed_files)


# --- Parser (tree-sitter) -------------------------------------------------------------------

_CODE_NAMES = ("identifier", "type_identifier")


def _unused_import_lines(root: Node, raw_bytes: bytes, import_lines: dict[str, int]) -> frozenset[int]:
    """Lines of imports whose name no code uses: kept only for a Javadoc `{@link}` or not used at all (#93).

    The compiler drops such an import, so the class never loads the other one: like a type-only import in TypeScript it is
    a dependency on paper that cannot close a circle. Comments are single nodes in the tree, so a name that appears only
    in a comment is never an identifier here. Wildcard imports name nothing and always count.
    """
    used: set[str] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in ("import_declaration", "package_declaration"):
            continue
        if node.type in _CODE_NAMES:
            used.add(_node_text(node, raw_bytes))
        else:
            stack.extend(node.children)
    return frozenset(line for spec, line in import_lines.items() if not spec.endswith(".*") and spec.rsplit(".", 1)[-1] not in used)


def _parse_java(sf: SourceFile, raw_bytes: bytes, text: str) -> ParsedFile:
    parser = _get_cached_parser("java")
    tree = parser.parse(raw_bytes)
    root = tree.root_node

    package_name: str | None = None
    imports: list[str] = []
    import_lines: dict[str, int] = {}
    classes: list[ClassInfo] = []
    all_methods: list[MethodInfo] = []

    def walk(node: Node, current_class: ClassInfo | None = None) -> None:
        nonlocal package_name
        ntype = node.type

        if ntype == "package_declaration":
            # Extract scoped_identifier or identifier
            for child in node.children:
                if child.type in ("scoped_identifier", "identifier"):
                    package_name = _node_text(child, raw_bytes).strip()
                    break
            return

        if ntype == "import_declaration":
            raw_imp = _node_text(node, raw_bytes).strip()
            # Normalize "import static foo.Bar.baz;" -> "foo.Bar.baz"
            cleaned = re.sub(r"^import\s+(?:static\s+)?", "", raw_imp).rstrip(";").strip()
            if cleaned and cleaned not in import_lines:
                imports.append(cleaned)
                import_lines[cleaned] = node.start_point[0] + 1
            return

        if ntype in ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration"):
            name_node = node.child_by_field_name("name")
            cname = _node_text(name_node, raw_bytes) if name_node else "AnonymousClass"
            start_l = node.start_point[0] + 1
            end_l = node.end_point[0] + 1
            cls_text = _node_text(node, raw_bytes)
            cls = ClassInfo(
                name=cname,
                start_line=start_l,
                end_line=end_l,
                loc=_count_non_blank_loc(cls_text),
            )
            # Register the enclosing class before its nested classes (#22): the outer god class must
            # come first so DuckDB/Gatekeeper see it, not its inner Builder.
            classes.append(cls)
            if ntype == "record_declaration":
                params = node.child_by_field_name("parameters")
                for param in params.children if params is not None else []:
                    pname = param.child_by_field_name("name")
                    if param.type == "formal_parameter" and pname is not None:
                        cls.fields.add(_node_text(pname, raw_bytes))
            body = node.child_by_field_name("body")
            if body is not None:
                for child in body.children:
                    walk(child, cls)
            cls.lcom = compute_lcom(cls.fields, cls.methods)
            return

        if ntype == "field_declaration" and current_class is not None:
            modifiers = next((c for c in node.children if c.type == "modifiers"), None)
            if modifiers is not None and "static" in _node_text(modifiers, raw_bytes).split():
                return  # static members (loggers, constants) are not instance state (#22)
            for child in node.children:
                if child.type == "variable_declarator":
                    vname = child.child_by_field_name("name")
                    if vname is not None:
                        current_class.fields.add(_node_text(vname, raw_bytes))
            return

        if ntype in ("method_declaration", "constructor_declaration"):
            name_node = node.child_by_field_name("name")
            mname = _node_text(name_node, raw_bytes) if name_node else "<init>"
            start_l = node.start_point[0] + 1
            end_l = node.end_point[0] + 1
            mloc = _count_non_blank_loc(_node_text(node, raw_bytes))
            refs: set[str] = set()
            body = node.child_by_field_name("body")
            if body is not None:
                _collect_identifiers(body, raw_bytes, refs)
            minfo = MethodInfo(
                class_name=current_class.name if current_class else None,
                method_name=mname,
                start_line=start_l,
                end_line=end_l,
                loc=mloc,
                referenced_fields=refs,
                complexity=cyclomatic_complexity(body, raw_bytes),
            )
            all_methods.append(minfo)
            if current_class is not None:
                current_class.methods.append(minfo)
            return

        for child in node.children:
            walk(child, current_class)

    walk(root)

    file_lcom = max((c.lcom for c in classes), default=0.0)
    return ParsedFile(
        type_only_lines=_unused_import_lines(root, raw_bytes, import_lines),
        source=sf,
        package_name=package_name,
        imports=imports,
        import_lines=import_lines,
        classes=classes,
        methods=all_methods,
        loc=_count_non_blank_loc(text),
        total_lines=len(text.splitlines()) or 1,
        lcom=file_lcom,
    )
