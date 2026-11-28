"""What the analysis needs to know about each language, as data.

A language is a tree-sitter grammar plus the node types that mean "function", "type", "branch" and so
on. Adding a language is adding one entry here (and an import resolver in `resolve.py` if its imports
work differently from every family already there).
"""
import re
from dataclasses import dataclass

# Identifier-like and literal-like node types, shared by all grammars.
IDENTIFIERS = frozenset({
    "identifier", "type_identifier", "field_identifier", "property_identifier", "shorthand_property_identifier",
    "shorthand_property_identifier_pattern", "shorthand_field_identifier", "simple_identifier", "constant", "name",
    "namespace_identifier", "package_identifier", "private_property_identifier", "instance_variable",
})
STRINGS = frozenset({
    "string", "string_literal", "interpreted_string_literal", "raw_string_literal", "template_string", "encapsed_string",
    "line_string_literal", "multi_line_string_literal", "verbatim_string_literal",
})
LITERALS = STRINGS | frozenset({
    "character_literal", "char_literal", "number", "integer", "float", "int_literal", "float_literal", "integer_literal",
    "real_literal", "decimal_integer_literal", "decimal_floating_point_literal", "number_literal", "true", "false",
    "null", "null_literal", "nil", "none", "boolean_literal",
})
# Code we recognise by extension but cannot analyse: reported so that coverage is honest.
OTHER_CODE = {
    ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang", ".clj": "Clojure", ".hs": "Haskell", ".ml": "OCaml", ".fs": "F#",
    ".lua": "Lua", ".r": "R", ".jl": "Julia", ".m": "Objective-C", ".mm": "Objective-C++", ".groovy": "Groovy",
    ".pl": "Perl", ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell", ".sql": "SQL",
    ".zig": "Zig", ".nim": "Nim", ".cr": "Crystal", ".v": "Verilog", ".sol": "Solidity", ".astro": "Astro",
    ".elm": "Elm", ".f90": "Fortran", ".pas": "Pascal", ".asm": "Assembly", ".s": "Assembly",
}


@dataclass(frozen=True)
class Language:
    id: str
    title: str
    grammar: str
    extensions: tuple
    family: str                    # how imports resolve: jvm, js, python, go, rust, csharp, php, ruby, c, swift, dart
    functions: frozenset
    types: frozenset
    branches: frozenset            # add 1 plus the nesting depth
    lambdas: frozenset = frozenset()
    test: str = r"$^"              # matched against the repository-relative path
    doc: str = r"/\*\*"            # what a documentation comment starts with


def _set(words):
    return frozenset(words.split())


_C_BRANCHES = ("if_statement for_statement while_statement do_statement catch_clause conditional_expression "
               "switch_statement switch_expression ternary_expression")
_JS = dict(
    family="js",
    functions=_set("function_declaration method_definition arrow_function function_expression function generator_function_declaration generator_function"),
    types=_set("class_declaration abstract_class_declaration interface_declaration enum_declaration type_alias_declaration"),
    branches=_set(_C_BRANCHES + " for_in_statement"),
    lambdas=_set("arrow_function function_expression function"),
    # `/* … */` documents too (a file header above `const App = …`), but a tool directive is not prose (#93)
    doc=r"/\*(?!\s*(eslint|global\b|jshint|istanbul|prettier|webpack|[#@]__PURE__|@ts-))",
    test=r"(\.(test|spec|e2e|e2e-spec|integration-test|cy)\.[cm]?[jt]sx?$)|((^|/)(__tests__|__mocks__)/)|((^|/)(test|tests|e2e|cypress|playwright)/)",
)

LANGUAGES = (
    Language("java", "Java", "java", (".java",), "jvm",
             _set("method_declaration constructor_declaration compact_constructor_declaration"),
             _set("class_declaration interface_declaration enum_declaration record_declaration annotation_type_declaration"),
             _set(_C_BRANCHES + " enhanced_for_statement"), _set("lambda_expression"),
             r"((Test|Tests|IT|TestCase)\.java$)|((^|/)src/(test|testFixtures|integrationTest|it)/)|((^|/)(test|tests|testsuite)/)"),
    Language("typescript", "TypeScript", "typescript", (".ts", ".mts", ".cts"), **_JS),
    Language("tsx", "TSX", "tsx", (".tsx",), **_JS),
    Language("javascript", "JavaScript", "javascript", (".js", ".jsx", ".mjs", ".cjs"), **_JS),
    Language("vue", "Vue", "typescript", (".vue",), **_JS),
    Language("svelte", "Svelte", "typescript", (".svelte",), **_JS),
    Language("python", "Python", "python", (".py",), "python",
             _set("function_definition"), _set("class_definition"),
             _set("if_statement for_statement while_statement except_clause conditional_expression match_statement"),
             _set("lambda"), r"((^|/)(test_[^/]*|[^/]*_test|conftest)\.py$)|((^|/)(test|tests|testing)/)", doc="docstring"),
    Language("go", "Go", "go", (".go",), "go",
             _set("function_declaration method_declaration"), _set("type_spec type_alias"),
             _set("if_statement for_statement expression_switch_statement type_switch_statement select_statement"),
             _set("func_literal"), r"(_test\.go$)|((^|/)(testdata|testutil)/)", doc=r"//|/\*"),
    Language("rust", "Rust", "rust", (".rs",), "rust",
             _set("function_item"), _set("struct_item enum_item trait_item type_item union_item"),
             _set("if_expression for_expression while_expression loop_expression match_expression"),
             _set("closure_expression"), r"((^|/)(tests|benches)/)|(_test\.rs$)|((^|/)tests?\.rs$)", doc=r"///|//!|/\*\*"),
    Language("csharp", "C#", "csharp", (".cs",), "csharp",
             _set("method_declaration constructor_declaration local_function_statement"),
             _set("class_declaration interface_declaration struct_declaration record_declaration enum_declaration record_struct_declaration"),
             _set(_C_BRANCHES + " foreach_statement"), _set("lambda_expression anonymous_method_expression"),
             r"((Tests?|Specs?)\.cs$)|((^|/)([^/]*\.)?([A-Za-z]*Tests?|tests?)/)", doc=r"///|/\*\*"),
    Language("kotlin", "Kotlin", "kotlin", (".kt", ".kts"), "jvm",
             _set("function_declaration"), _set("class_declaration object_declaration type_alias"),
             _set("if_expression for_statement while_statement do_while_statement when_expression catch_block"),
             _set("lambda_literal anonymous_function"),
             r"((Test|Tests|Spec|IT)\.kts?$)|((^|/)src/[A-Za-z]*[Tt]est[A-Za-z]*/)|((^|/)(test|tests|[a-z]+Test)/)"),
    Language("scala", "Scala", "scala", (".scala",), "jvm",
             _set("function_definition"), _set("class_definition object_definition trait_definition enum_definition"),
             _set("if_expression for_expression while_expression do_while_expression match_expression catch_clause"),
             _set("lambda_expression"), r"((Test|Tests|Spec|Suite)\.scala$)|((^|/)(test|tests|it)/)"),
    Language("php", "PHP", "php", (".php",), "php",
             _set("method_declaration function_definition"),
             _set("class_declaration interface_declaration trait_declaration enum_declaration"),
             _set("if_statement for_statement foreach_statement while_statement do_statement catch_clause conditional_expression switch_statement match_expression"),
             _set("anonymous_function anonymous_function_creation_expression arrow_function"),
             r"((Test|TestCase)\.php$)|((^|/)(tests?|Tests?|spec)/)"),
    Language("ruby", "Ruby", "ruby", (".rb", ".rake"), "ruby",
             _set("method singleton_method"), _set("class module"),
             _set("if unless while until for case case_match rescue conditional if_modifier unless_modifier while_modifier until_modifier rescue_modifier"),
             _set("block do_block lambda"), r"((_spec|_test)\.rb$)|((^|/)(spec|test|tests|features)/)", doc=r"#"),
    Language("c", "C", "c", (".c", ".h"), "c",
             _set("function_definition"), _set("struct_specifier enum_specifier union_specifier type_definition"),
             _set(_C_BRANCHES), test=r"((^|/)(test|tests|testing|unittest)/)|((_test|_tests|_unittest)\.c$)|((^|/)test_[^/]*\.c$)",
             doc=r"/\*|//"),
    Language("cpp", "C++", "cpp", (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx", ".ipp", ".inl"), "c",
             _set("function_definition"), _set("class_specifier struct_specifier enum_specifier union_specifier"),
             _set(_C_BRANCHES + " for_range_loop"), _set("lambda_expression"),
             r"((^|/)(test|tests|testing|unittest|unittests)/)|((_test|_tests|_unittest|Test|Tests)\.(cpp|cc|cxx)$)", doc=r"///|/\*\*|//|/\*"),
    Language("swift", "Swift", "swift", (".swift",), "swift",
             _set("function_declaration init_declaration"), _set("class_declaration protocol_declaration"),
             _set("if_statement for_statement while_statement repeat_while_statement switch_statement catch_block ternary_expression guard_statement"),
             _set("lambda_literal"), r"((Tests?|Spec)\.swift$)|((^|/)[A-Za-z]*Tests?/)", doc=r"///|/\*\*"),
    Language("dart", "Dart", "dart", (".dart",), "dart",
             _set("function_signature getter_signature setter_signature constructor_signature"),
             _set("class_definition mixin_declaration enum_declaration extension_declaration"),
             _set(_C_BRANCHES), _set("function_expression"), r"(_test\.dart$)|((^|/)(test|integration_test)/)", doc=r"///|/\*\*"),
)

BY_ID = {l.id: l for l in LANGUAGES}
BY_EXTENSION = {ext: l for l in LANGUAGES for ext in l.extensions}
_TESTS = {l.id: re.compile(l.test) for l in LANGUAGES}


def language_of(path):
    dot = path.rfind(".")
    return BY_EXTENSION.get(path[dot:].lower()) if dot > path.rfind("/") else None


def is_test(path, language):
    return bool(_TESTS[language].search(path))
