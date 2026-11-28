"""#22: parser fixes for nested classes, static fields, records, and TS members."""

from __future__ import annotations

from pathlib import Path

from engine.core.code import SourceFile
from engine.analysis.parser import parse_source_file


def _parse(tmp_path: Path, rel: str, text: str, language: str):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return parse_source_file(SourceFile(rel_path=rel, abs_path=path, language=language, module="m", layer="service"))


def test_static_logger_does_not_inflate_lcom(tmp_path: Path) -> None:
    src = """package a;
class Svc {
    private static final Logger log = LoggerFactory.getLogger(Svc.class);
    private final Repo repo;
    void a() { repo.save(); }
    void b() { repo.load(); }
    void c() { repo.delete(); log.info("x"); }
}
"""
    pf = _parse(tmp_path, "Svc.java", src, "java")
    cls = pf.classes[0]
    assert cls.fields == {"repo"}
    assert cls.lcom <= 0.1


def test_outer_class_registered_before_inner_builder(tmp_path: Path) -> None:
    src = "package a;\nclass Big {\n  int x;\n  void m() { x++; }\n  static class Builder { int y; }\n}\n"
    pf = _parse(tmp_path, "Big.java", src, "java")
    assert [c.name for c in pf.classes] == ["Big", "Builder"]


def test_record_components_are_fields(tmp_path: Path) -> None:
    pf = _parse(tmp_path, "P.java", "package a;\nrecord Point(int x, int y) { int sum() { return x + y; } }\n", "java")
    assert pf.classes[0].fields == {"x", "y"}


def test_ts_constructor_properties_arrow_methods_and_private_fields(tmp_path: Path) -> None:
    src = """export class CourseService {
  #cache = new Map();
  config: { url: string; retries: number } = { url: '', retries: 1 };
  constructor(private api: ApiClient, readonly store: Store, plain: number) {}
  load = () => this.api.get(this.config.url);
  save() { return this.store.put(this.#cache); }
}
export const helper = (x: number) => x * 2;
"""
    pf = _parse(tmp_path, "course.service.ts", src, "typescript")
    cls = pf.classes[0]
    assert {"#cache", "config", "api", "store"} <= cls.fields
    assert "url" not in cls.fields and "retries" not in cls.fields and "plain" not in cls.fields
    names = {m.method_name for m in pf.methods}
    assert {"load", "save", "helper"} <= names


def test_cyclomatic_complexity_java_and_ts(tmp_path: Path) -> None:
    java = """package a;
class C {
  int f(int x, boolean b) {
    if (x > 0 && b) { return 1; }
    for (int i = 0; i < x; i++) { x--; }
    try { g(); } catch (Exception e) { return 2; }
    switch (x) { case 1: return 3; case 2: return 4; default: return x > 5 ? 6 : 7; }
  }
}
"""
    # 1 + if + && + for + catch + 3 switch labels (case, case, default) + ternary = 9
    pf = _parse(tmp_path, "C.java", java, "java")
    assert pf.methods[0].complexity == 9
    ts = "export function h(a: number, b?: string) {\n  if (a || b) { return 1; }\n  while (a) { a--; }\n  return b ?? 'x';\n}\n"
    # 1 + if + || + while + ?? = 5
    pf_ts = _parse(tmp_path, "h.ts", ts, "typescript")
    assert pf_ts.methods[0].complexity == 5
