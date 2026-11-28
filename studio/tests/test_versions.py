"""Analysing an earlier commit: links with a commit, the history timeline, and a run pinned to a commit."""
import json
import os
import subprocess

import pytest

from studio import pipeline, server

OFFLINE = {"ai": False, "meaning": False}
URL = "https://github.com/acme/shop"


@pytest.mark.parametrize("link, ref", [
    ("https://github.com/acme/shop", None),
    ("https://github.com/acme/shop/tree/main", "main"),
    ("https://github.com/acme/shop/tree/release/8.5", "release/8.5"),
    ("https://github.com/acme/shop/commit/3f2c1ab9e0d1", "3f2c1ab9e0d1"),
    ("https://github.com/acme/shop/commit/3f2c1ab9e0d1#diff-12", "3f2c1ab9e0d1"),
    ("github.com/acme/shop/releases/tag/v1.2.0", "v1.2.0"),
    ("https://github.com/acme/shop.git/", None),
])
def test_links_name_the_repository_and_the_commit(link, ref):
    assert pipeline.parse_link(link) == ("acme", "shop", ref)
    assert pipeline.parse_url(link) == ("acme", "shop")


@pytest.mark.parametrize("ref", ["", "-x", "--upload-pack=touch", "a..b", "main@{1}", "HEAD~2", "v1^", "x y", "a/", "x.lock"])
def test_refs_git_could_misread_are_refused(ref):
    with pytest.raises(ValueError):
        pipeline.check_ref(ref)


def _commit(root, message, day, env_extra=None):
    env = {**os.environ, "GIT_AUTHOR_DATE": f"{day}T12:00:00", "GIT_COMMITTER_DATE": f"{day}T12:00:00",
           "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test",
           "GIT_COMMITTER_EMAIL": "test@example.invalid", **(env_extra or {})}
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(root), "-c", "commit.gpgsign=false", "commit", "-qm", message], check=True, env=env)
    return subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(workspace, tmp_path, monkeypatch):
    """A repository standing in for GitHub: version 1 (tagged v1) in January 2024, version 2 in June 2025,
    written with Claude as its Co-authored-by trailer says."""
    from conftest import FILES

    root = tmp_path / "remote"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    for key in ("uploadpack.allowFilter", "uploadpack.allowAnySHA1InWant"):
        subprocess.run(["git", "-C", str(root), "config", key, "true"], check=True)
    first = _commit(root, "first version", "2024-01-15")
    subprocess.run(["git", "-C", str(root), "tag", "v1"], check=True)
    (root / "shop/billing/tax.py").write_text("def vat(value):\n    return value * 0.19\n", encoding="utf-8")
    second = _commit(root, "add tax\n\nCo-authored-by: Claude <noreply@anthropic.com>", "2025-06-10")
    monkeypatch.setattr(pipeline, "REMOTE", str(root))  # every acme/shop fetch reads this folder
    monkeypatch.setattr(pipeline, "GIT_SAFE", [])  # the stand-in is a local path, which GIT_SAFE forbids for GitHub links
    return {"root": root, "first": first, "second": second}


def test_timeline_lists_months_with_their_last_commit_and_ai_commits(remote):
    data = pipeline.timeline(URL)
    assert data["commits"] == 2 and data["branch"] == "main"
    assert [(m["month"], m["commits"], m["sha"], m["ai"]) for m in data["months"]] == [
        ("2024-01", 1, remote["first"], 0), ("2025-06", 1, remote["second"], 1)]
    assert data["months"][1]["aiTools"] == ["Claude"] and data["aiCommits"] == 1
    assert data["firstAi"]["sha"] == remote["second"] and data["firstAi"]["date"] == "2025-06-10"
    assert data["head"]["sha"] == remote["second"]


def test_timeline_without_ai_commits_has_no_first(workspace, tmp_path, monkeypatch):
    root = tmp_path / "plain"
    (root / "a.py").parent.mkdir(parents=True)
    (root / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    _commit(root, "start\n\nCo-authored-by: Ada <ada@example.org>", "2024-03-01")  # a person, not an AI tool
    monkeypatch.setattr(pipeline, "REMOTE", str(root))
    monkeypatch.setattr(pipeline, "GIT_SAFE", [])
    data = pipeline.timeline("https://github.com/acme/plain")
    assert data["aiCommits"] == 0 and data["firstAi"] is None and data["months"][0]["ai"] == 0


def test_a_tag_or_a_commit_prefix_resolves_to_the_full_commit(remote):
    assert pipeline.resolve_ref(URL, "v1") == {"sha": remote["first"], "date": "2024-01-15", "subject": "first version", "label": "v1"}
    short = pipeline.resolve_ref(URL, remote["second"][:9])
    assert short["sha"] == remote["second"] and short["label"] == remote["second"][:8]
    with pytest.raises(ValueError, match="no commit, tag or branch"):
        pipeline.resolve_ref(URL, "v9")


def test_a_run_at_an_earlier_commit_gets_its_own_report(remote):
    slug_old = pipeline.run(url=f"{URL}/tree/v1", overrides={**OFFLINE, "baselineDate": "2025-02-28"})
    slug_new = pipeline.run(url=URL, overrides=OFFLINE)
    assert slug_old != slug_new and slug_old.endswith(remote["first"][:7])
    old = json.loads((pipeline.DATA / f"{slug_old}.json").read_text())
    new = json.loads((pipeline.DATA / f"{slug_new}.json").read_text())
    assert old["meta"]["sha"] == remote["first"] and old["meta"]["pin"]["label"] == "v1" and old["meta"]["branch"] is None
    assert new["meta"]["sha"] == remote["second"] and new["meta"]["pin"] is None
    assert "shop/billing/tax.py" not in old["files"]["path"] and "shop/billing/tax.py" in new["files"]["path"]
    assert old["evolution"] is None and any("no before/after comparison" in n for n in old["meta"]["notes"])
    # the two reports read their code from two folders, so neither shows the other's files
    known = pipeline.registry()
    assert known[slug_old]["pin"] == remote["first"] and "pin" not in known[slug_new]
    assert known[slug_old]["path"] != known[slug_new]["path"]
    rows = {r["slug"]: r for r in json.loads((pipeline.DATA / "index.json").read_text())["repos"]}
    assert rows[slug_old]["pin"]["sha"] == remote["first"] and rows[slug_new]["pin"] is None
    # running the same commit again replaces its report instead of adding a third one
    assert pipeline.run(url=URL, ref=remote["first"][:10], overrides=OFFLINE) == slug_old


def test_a_local_folder_cannot_be_pinned(workspace, shop):
    with pytest.raises(ValueError, match="GitHub link"):
        pipeline.run(local=str(shop), ref="v1", overrides=OFFLINE)


def test_the_server_refuses_a_bad_ref_before_starting(workspace):
    with pytest.raises(ValueError):
        server.start(URL, {}, "--upload-pack=touch /tmp/x")
    assert server.running_job() is None


def test_the_timeline_is_cached_briefly(monkeypatch):
    calls = []
    monkeypatch.setattr(server.pipeline, "timeline", lambda url: calls.append(url) or {"months": []})
    monkeypatch.setattr(server, "TIMELINES", {})
    server.timeline_of(URL)
    server.timeline_of(f"{URL}/tree/main")  # same repository, other link
    assert len(calls) == 1
