import json

import pytest

from engine.core.code import SourceFile
from studio import compare, pipeline, server, source

OFFLINE = {"ai": False, "meaning": False}


def report(slug):
    return {name: json.loads((pipeline.DATA / f"{slug}{suffix}.json").read_text()) for name, suffix in
            (("main", ""), ("files", "-files"), ("code", "-code"))}


@pytest.fixture
def analysed(workspace, shop):
    slug = pipeline.run(local=str(shop), overrides=OFFLINE)
    return slug, report(slug)


@pytest.mark.parametrize("url", ["https://github.com/pallets/flask", "github.com/pallets/flask.git", "https://github.com/a/b/"])
def test_github_links_are_accepted(url):
    assert pipeline.parse_url(url)


@pytest.mark.parametrize("url", ["", "https://example.com/a/b", "file:///etc/passwd", "https://github.com/a/..", "--upload-pack=x"])
def test_other_links_are_refused(url):
    with pytest.raises(ValueError):
        pipeline.parse_url(url)


def test_imports_circle_and_copy_are_found(analysed):
    _, data = analysed
    paths = data["main"]["files"]["path"]
    edges = {(paths[s], paths[t]) for s, t, _ in data["main"]["edges"]}
    assert ("shop/orders/order.py", "shop/billing/invoice.py") in edges
    assert ("shop/billing/invoice.py", "shop/orders/order.py") in edges
    assert data["main"]["criteria"]["cycles"]["value"] > 0
    assert data["main"]["criteria"]["duplication"]["value"] > 0
    assert "tests/test_money.py" not in paths  # tests are evidence, not production files


def test_every_score_is_on_the_same_scale_and_explained(analysed):
    _, data = analysed
    cfg = pipeline.config()
    for c in cfg["criteria"]:
        row = data["main"]["criteria"][c["key"]]
        assert row["why"], c["key"]
        score = pipeline.score_of(c, row["value"])
        assert score is None or 0 <= score <= 100
    assert 0 <= data["main"]["meta"]["score"] <= 100


def test_every_finding_says_what_to_do_and_points_at_real_lines(analysed, shop):
    _, data = analysed
    findings = data["main"]["findings"]
    assert findings
    for finding in findings:
        assert finding["title"] and finding["why"] and finding["steps"], finding["id"]
        for block in finding["code"]:
            lines = (shop / block["file"]).read_text().split("\n")
            assert block["lines"] == lines[block["from"] - 1:block["from"] - 1 + len(block["lines"])]


def test_history_numbers_name_their_time_span(analysed):
    _, data = analysed
    assert data["main"]["window"]["commits"] == 1
    assert data["main"]["window"]["phrase"].startswith("between ")


def test_source_snapshot_holds_whole_files(analysed, shop):
    _, data = analysed
    files = data["code"]["files"]
    assert files
    for rel, text in files.items():
        assert (shop / rel).read_text().rstrip("\n") == ("\n".join(text) if isinstance(text, list) else text).rstrip("\n")


def test_comparison_marks_the_link_and_the_shared_passage(shop):
    units, lines = {}, {}
    for rel in ("shop/orders/order.py", "shop/billing/invoice.py"):
        units[rel] = source.parse(SourceFile(rel, shop / rel, "python", "", ""))
        lines[rel] = (shop / rel).read_text().split("\n")
    a, b = units
    edges = {(a, b): 2, (b, a): 1}
    result = compare.compare(units[a], units[b], lines[a], lines[b], edges)
    assert {use["name"] for use in result["links"]["a"]["uses"]} == {"Invoice"}
    assert {use["name"] for use in result["links"]["b"]["uses"]} == {"Order"}
    passage = result["same"][0]
    assert passage["kind"] == "identical" and passage["lines"] >= 6
    first_a = lines[a][passage["a"][0] - 1].strip()
    assert first_a == lines[b][passage["b"][0] - 1].strip()


@pytest.mark.parametrize("name,code,expected", [
    ("a.py", "def f(x):\n    if x:\n        for y in x:\n            if y:\n                return y\n    return None\n", 6),
    ("a.go", "package p\n\nfunc f(x []int) int {\n\tif len(x) > 0 {\n\t\tfor _, y := range x {\n\t\t\tif y > 0 {\n\t\t\t\treturn y\n\t\t\t}\n\t\t}\n\t}\n\treturn 0\n}\n", 6),
])
def test_nesting_makes_a_method_harder(tmp_path, name, code, expected):
    path = tmp_path / name
    path.write_text(code)
    unit = source.parse(SourceFile(name, path, {"py": "python", "go": "go"}[name.split(".")[1]], "", ""))
    assert [f["cog"] for f in unit.fns] == [expected]


def test_server_reads_only_files_of_the_analysis(analysed, shop):
    slug, _ = analysed
    (shop / "secret.txt").write_text("not part of the analysis")
    assert server.read_file(slug, "shop/billing/money.py")["text"].startswith('"""Rounding rules')
    for rel in ("secret.txt", "../outside.py", "/etc/hosts", ".git/config"):
        with pytest.raises(KeyError):
            server.read_file(slug, rel)
    with pytest.raises(KeyError):
        server.read_file("unknown", "shop/billing/money.py")
