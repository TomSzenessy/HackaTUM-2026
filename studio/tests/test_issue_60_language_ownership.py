"""One owner per language (#60): the engine parses every language it has a plugin for; Studio resolves their imports."""
import pytest

from engine.analysis.parser import parse_source_file
from engine.core.code import SourceFile
from studio import source

SAMPLES = {
    "go": ("a.go", "package p\n\ntype T struct{ n int }\n\nfunc (t T) F(x []int) int {\n\tif len(x) > 0 && t.n > 0 {\n\t\treturn 1\n\t}\n\treturn 0\n}\n"),
    "kotlin": ("A.kt", "package p\n\nclass A {\n    fun f(x: Int): Int { if (x > 0 && x < 9) return 1\n        return 0 }\n}\n"),
    "scala": ("A.scala", "package p\n\nclass A {\n  def f(x: Int): Int = if (x > 0 && x < 9) 1 else 0\n}\n"),
    "csharp": ("A.cs", "namespace P { class A { int F(int x) { if (x > 0 && x < 9) return 1; return 0; } } }\n"),
    "php": ("A.php", "<?php\nnamespace P;\nclass A { function f($x) { if ($x > 0 && $x < 9) { return 1; } return 0; } }\n"),
    "rust": ("a.rs", "pub struct A;\nimpl A {\n    pub fn f(&self, x: i32) -> i32 { if x > 0 && x < 9 { 1 } else { 0 } }\n}\n"),
    "ruby": ("a.rb", "class A\n  def f(x)\n    if x > 0 && x < 9\n      1\n    else\n      0\n    end\n  end\nend\n"),
    "swift": ("A.swift", "class A {\n    func f(_ x: Int) -> Int { if x > 0 && x < 9 { return 1 }\n        return 0 }\n}\n"),
}


@pytest.mark.parametrize("language", sorted(SAMPLES))
def test_studio_uses_the_engines_parse_for_languages_with_a_plugin(language, tmp_path):
    name, text = SAMPLES[language]
    (tmp_path / name).write_text(text)
    item = SourceFile(name, tmp_path / name, language, "", "")
    unit = source.parse(item)
    expected = parse_source_file(item)
    assert unit.parsed.methods == expected.methods and unit.parsed.classes == expected.classes
    assert unit.parsed.loc == expected.loc and unit.parsed.methods, language
    assert unit.fns, "Studio still reads its own references and per-method difficulty from its walk"


def test_rust_inline_tests_are_not_code_of_the_file_for_the_engine(tmp_path):
    text = "pub struct A;\n\n#[cfg(test)]\nmod tests {\n    use crate::helper::Helper;\n    fn t(_: Helper) {}\n}\n"
    (tmp_path / "a.rs").write_text(text)
    parsed = parse_source_file(SourceFile("a.rs", tmp_path / "a.rs", "rust", "", ""))
    assert parsed.loc == 1 and parsed.imports == [] and parsed.methods == []
