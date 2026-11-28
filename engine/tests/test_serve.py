"""#44: engine.serve lists quarterly main commits, accepts only listed SHAs, runs jobs, caches, binds loopback."""

from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from engine.models import HealthScores, SnapshotDiff
from engine.serve import Repo, ServeError, analyze_compare, commit_list, make_server, prefetch_history_blobs
from engine.ui_export import ui_snapshot_diff

from conftest import GIT_ISOLATION

AUTHOR = "Alice Secretname"
EMAIL = "alice.secret@example.org"


def _commit(repo: Path, name: str, when: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    env = {
        "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when,
        "GIT_AUTHOR_NAME": AUTHOR, "GIT_AUTHOR_EMAIL": EMAIL,
        "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
    }
    subprocess.run(["git", "add", name], cwd=repo, check=True, env=env)
    subprocess.run(["git", *GIT_ISOLATION, "commit", "-q", "-m", f"subject {name}"], cwd=repo, check=True, env=env)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def clone(tmp_path: Path) -> dict[str, Any]:
    """main: Jan 2025, Feb 2025 (baseline = Jan), May, Jun (side branch merged), Nov 2025 = current."""
    repo = tmp_path / "clone"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    shas = {
        "jan": _commit(repo, "jan", "2025-01-15T10:00:00+00:00"),
        "feb": _commit(repo, "feb", "2025-02-20T10:00:00+00:00"),
        "may": _commit(repo, "may", "2025-05-10T10:00:00+00:00"),
    }
    subprocess.run(["git", "checkout", "-q", "-b", "side"], cwd=repo, check=True)
    shas["side"] = _commit(repo, "side", "2025-06-29T10:00:00+00:00")
    subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, check=True)
    shas["jun"] = _commit(repo, "jun", "2025-06-28T10:00:00+00:00")
    env = {"GIT_COMMITTER_DATE": "2025-06-30T10:00:00+00:00", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    subprocess.run(["git", *GIT_ISOLATION, "merge", "-q", "--no-ff", "side", "-m", "merge side"], cwd=repo, check=True, env=env)
    shas["merge"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    shas["nov"] = _commit(repo, "nov", "2025-11-02T10:00:00+00:00")
    return {"path": repo, "shas": shas}


def _bundle(tmp_path: Path, slug: str, current: str, baseline: str) -> Path:
    data = tmp_path / "data"
    (data / slug).mkdir(parents=True)
    report = {
        "meta": {"current_commit_sha": current, "baseline_commit_sha": baseline[:7]},
        "health_scores": {"overall_score": 61.5},
    }
    (data / slug / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return data


def test_commit_list_quarters_baseline_and_no_authors(clone: dict[str, Any]) -> None:
    shas = clone["shas"]
    out = commit_list(clone["path"], shas["nov"], shas["jan"][:7])
    by_label = {c["label"]: c["sha"] for c in out["commits"]}
    assert out["current"]["sha"] == shas["nov"]
    assert by_label["2025 Q2"] == shas["merge"]  # the last first-parent commit, not the side-branch commit
    assert by_label["2025 Q1"] == shas["feb"]  # Feb, not Jan
    assert by_label["baseline"] == shas["jan"]  # the baseline is offered next to the quarters
    assert shas["side"] not in {c["sha"] for c in out["commits"]}
    assert shas["nov"] not in {c["sha"] for c in out["commits"]}  # the current quarter is not offered
    dates = [c["date"] for c in out["commits"]]
    assert dates == sorted(dates, reverse=True)
    blob = json.dumps(out)
    assert AUTHOR not in blob and EMAIL not in blob
    assert all(set(c) == {"sha", "date", "subject", "label"} for c in out["commits"])


def test_commit_list_dedups_baseline_and_ignores_foreign_baseline(clone: dict[str, Any]) -> None:
    shas = clone["shas"]
    same = commit_list(clone["path"], shas["nov"], shas["feb"])
    assert [c["sha"] for c in same["commits"]].count(shas["feb"]) == 1
    foreign = commit_list(clone["path"], shas["nov"], "deadbeefcafe")
    assert "baseline" not in {c["label"] for c in foreign["commits"]}


def test_commit_list_caps_at_eight_quarters(tmp_path: Path) -> None:
    repo = tmp_path / "long"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    for i, month in enumerate(range(1, 13)):
        for year in (2023, 2024):
            _commit(repo, f"c{year}{month}", f"{year}-{month:02d}-15T10:00:00+00:00")
    tip = _commit(repo, "tip", "2025-02-01T10:00:00+00:00")
    out = commit_list(repo, tip)
    assert len(out["commits"]) == 8
    assert out["commits"][0]["label"] == "2024 Q4" and out["commits"][-1]["label"] == "2023 Q1"


# --- server -----------------------------------------------------------------------------------------------


class Api:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"

    def call(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None) -> tuple[int, Any, Any]:
        data = body if isinstance(body, bytes) else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                raw = res.read()
                return res.status, (json.loads(raw) if raw else None), res.headers
        except urllib.error.HTTPError as err:
            raw = err.read()
            return err.code, (json.loads(raw) if raw else None), err.headers


class Harness:
    def __init__(self, tmp_path: Path, clone: dict[str, Any], current: str | None = None) -> None:
        shas = clone["shas"]
        data = _bundle(tmp_path, "demo", current or shas["nov"], shas["jan"])
        self.repo = Repo("demo", clone["path"], data)
        self.shas = shas
        self.calls: list[str] = []
        self.gate = threading.Event()
        self.gate.set()
        self.fail = False

    def analyze(self, repo: Repo, base: dict[str, str], progress: Any) -> dict[str, Any]:
        self.calls.append(base["sha"])
        progress("stub analysis")
        assert self.gate.wait(10)
        if self.fail:
            raise RuntimeError("boom")
        cur = repo.commits()["current"]
        return {"base": {"sha": base["sha"]}, "current": {"sha": cur["sha"]}, "snapshot_diff": {}}


@pytest.fixture()
def served(tmp_path: Path, clone: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Api, Harness, Path]]:
    cache = tmp_path / "cache"
    monkeypatch.setenv("CHECKGPT_CACHE_DIR", str(cache))
    h = Harness(tmp_path, clone)
    server = make_server({"demo": h.repo}, port=0, analyze=h.analyze)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield Api(server.server_address[1]), h, cache
    finally:
        h.gate.set()
        server.shutdown()
        server.server_close()


def _wait(api: Api, job: str, want: str, timeout: float = 10) -> dict[str, Any]:
    end = time.time() + timeout
    while time.time() < end:
        _, view, _ = api.call("GET", f"/api/jobs/{job}")
        if view["status"] == want:
            return view
        time.sleep(0.02)
    raise AssertionError(f"job never reached {want}: {view}")


def test_health_and_commits(served: tuple[Api, Harness, Path]) -> None:
    api, h, _ = served
    assert api.call("GET", "/api/health")[:2] == (200, {"ok": True, "repos": ["demo"]})
    status, body, _ = api.call("GET", "/api/demo/commits")
    assert status == 200 and body["current"]["sha"] == h.shas["nov"]
    assert api.call("GET", "/api/nope/commits")[0] == 404
    assert api.call("GET", "/api/jobs/" + "0" * 32)[0] == 404


@pytest.mark.parametrize(
    "body",
    [
        {"base": "not-a-sha"},
        {"base": "abc1234"},  # abbreviated
        {"base": "main"},  # a ref name is not a sha
        {"base": "--output=/tmp/x"},
        {"base": "A" * 40},  # not lowercase hex
        {"base": 123},
        {"base": None},
        {},
        [],
    ],
)
def test_compare_rejects_non_sha_input(served: tuple[Api, Harness, Path], body: Any) -> None:
    api, h, _ = served
    status, payload, _ = api.call("POST", "/api/demo/compare", body)
    assert status == 400 and "error" in payload
    assert h.calls == []


def test_compare_rejects_valid_sha_outside_the_list(served: tuple[Api, Harness, Path]) -> None:
    api, h, _ = served
    for sha in (h.shas["side"], h.shas["nov"], h.shas["may"], "0" * 40):  # side branch, current, mid-quarter, unknown
        status, payload, _ = api.call("POST", "/api/demo/compare", {"base": sha})
        assert status == 400 and "commit list" in payload["error"]
    assert h.calls == []


def test_compare_rejects_bad_bodies_and_unknown_repo(served: tuple[Api, Harness, Path]) -> None:
    api, h, _ = served
    assert api.call("POST", "/api/demo/compare", b"{not json")[0] == 400
    assert api.call("POST", "/api/demo/compare")[0] == 400  # no body
    assert api.call("POST", "/api/demo/compare", b"x" * 5000)[0] == 400  # oversized
    assert api.call("POST", "/api/other/compare", {"base": h.shas["feb"]})[0] == 404
    assert api.call("POST", "/api/demo/commits", {"base": h.shas["feb"]})[0] == 404
    assert h.calls == []


def test_job_lifecycle_then_cache_hit(served: tuple[Api, Harness, Path]) -> None:
    api, h, cache = served
    h.gate.clear()
    status, first, _ = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]})
    assert status == 202 and first["status"] in ("queued", "running")
    running = _wait(api, first["job"], "running")
    assert running["stage"] == "stub analysis" and "result" not in running and running["elapsed_sec"] >= 0
    status, shared, _ = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]})  # in flight: same job
    assert shared["job"] == first["job"]
    h.gate.set()
    done = _wait(api, first["job"], "done")
    assert done["result"]["base"]["sha"] == h.shas["feb"]
    assert (cache / "compare" / "demo" / f"{h.shas['feb']}.json").is_file()

    status, again, _ = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]})
    assert again["status"] == "done" and again["result"] == done["result"]  # immediately, from disk
    assert h.calls == [h.shas["feb"]]  # the analysis ran once


def test_stale_cache_for_another_current_commit_is_ignored(served: tuple[Api, Harness, Path]) -> None:
    api, h, cache = served
    stale = cache / "compare" / "demo" / f"{h.shas['feb']}.json"
    stale.parent.mkdir(parents=True)
    stale.write_text(json.dumps({"current": {"sha": "f" * 40}}), encoding="utf-8")
    _, view, _ = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]})
    _wait(api, view["job"], "done")
    assert h.calls == [h.shas["feb"]]


def test_failed_job_reports_error_and_server_survives(served: tuple[Api, Harness, Path]) -> None:
    api, h, cache = served
    h.fail = True
    _, view, _ = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]})
    failed = _wait(api, view["job"], "error")
    assert failed["error"] == "boom" and "result" not in failed
    assert not (cache / "compare" / "demo" / f"{h.shas['feb']}.json").exists()  # failures are not cached
    assert api.call("GET", "/api/health")[0] == 200


def test_cors_allows_only_local_origins(served: tuple[Api, Harness, Path]) -> None:
    api, h, _ = served
    for origin in ("http://localhost:5173", "http://127.0.0.1:4173"):
        status, _, headers = api.call("GET", "/api/health", headers={"Origin": origin})
        assert status == 200 and headers["Access-Control-Allow-Origin"] == origin
        status, _, headers = api.call("OPTIONS", "/api/demo/compare", headers={"Origin": origin})
        assert status == 204 and "POST" in headers["Access-Control-Allow-Methods"]
    for origin in ("https://evil.example", "http://localhost.evil.example", "http://127.0.0.1.evil.example:80", "null"):
        status, payload, headers = api.call("POST", "/api/demo/compare", {"base": h.shas["feb"]}, headers={"Origin": origin})
        assert status == 403 and "Access-Control-Allow-Origin" not in headers
        assert api.call("OPTIONS", "/api/demo/compare", headers={"Origin": origin})[0] == 403
    assert h.calls == []  # a foreign page cannot start an analysis


def test_foreign_host_header_is_refused(served: tuple[Api, Harness, Path]) -> None:
    api, _, _ = served
    assert api.call("GET", "/api/health", headers={"Host": "evil.example"})[0] == 403  # DNS rebinding


@pytest.mark.parametrize("host", ["0.0.0.0", "", "::", "localhost", "192.168.1.5"])
def test_server_refuses_non_loopback_bind(host: str) -> None:
    with pytest.raises(ValueError, match="127.0.0.1"):
        make_server({}, host=host, port=0)


def test_bound_address_is_loopback(served: tuple[Api, Harness, Path]) -> None:
    api, _, _ = served
    assert api.base.startswith("http://127.0.0.1:")


def test_clone_at_wrong_commit_is_a_clear_409(tmp_path: Path, clone: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHECKGPT_CACHE_DIR", str(tmp_path / "cache"))
    h = Harness(tmp_path, clone, current=clone["shas"]["may"])  # bundle says "may" but the clone sits on "nov"
    server = make_server({"demo": h.repo}, port=0, analyze=h.analyze)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        status, payload, _ = Api(server.server_address[1]).call("GET", "/api/demo/commits")
        assert status == 409 and "checkout --detach" in payload["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_repo_requires_checkout_and_bundle(tmp_path: Path, clone: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="not a git checkout"):
        Repo("demo", tmp_path / "nowhere", tmp_path)
    with pytest.raises(ValueError, match="invalid repo slug"):
        Repo("../x", clone["path"], tmp_path)


# --- projection -------------------------------------------------------------------------------------------


def test_ui_snapshot_diff_projection_matches_web_shape() -> None:
    native = SnapshotDiff(
        baseline_label="baseline (2025-02-28)", current_label="HEAD", baseline_sha="a" * 40, current_sha="b" * 40,
        new_cycles=2, resolved_cycles=1, new_violations=3, resolved_violations=0, churn_delta_pct=4.0,
        loc_delta=120, health_delta=-3.2, classification="AI-Induced Decay", summary="s",
        baseline_health=HealthScores(overall=70, coupling=70, cohesion=70, modularity=70, evolutionary_stability=70),
    )
    diff, classification, sha, date, delta = ui_snapshot_diff(native)
    assert classification == "ai_induced_decay" and (sha, date, delta) == ("aaaaaaa", "2025-02-28", -3.2)
    assert set(diff) == {
        "classification", "summary", "verdict_headline", "verdict_note", "new_cycles", "resolved_cycles",
        "emerging_hotspots", "new_layer_violations", "healthy_refactors",
    }
    assert ui_snapshot_diff(None)[1] == "mixed"


# --- analysis guards --------------------------------------------------------------------------------------


def test_recomputed_current_health_must_match_the_bundle(
    tmp_path: Path, clone: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    import engine.run

    class FakeReport:
        health_scores = HealthScores(overall=60.0, coupling=1, cohesion=1, modularity=1, evolutionary_stability=1)

    cache = tmp_path / "cache"
    monkeypatch.setenv("CHECKGPT_CACHE_DIR", str(cache))
    monkeypatch.setattr(engine.run, "run_pipeline", lambda *a, **k: FakeReport())
    monkeypatch.setattr("engine.serve.prefetch_history_blobs", lambda *a, **k: None)
    h = Harness(tmp_path, clone)  # the bundle says 61.5
    base = h.repo.allowed(h.shas["feb"])
    assert base is not None
    with pytest.raises(ServeError, match="differs from the bundle"):
        analyze_compare(h.repo, base, lambda stage: None)
    assert not (cache / "native").exists()  # a wrong baseline is never cached


def test_prefetch_is_a_noop_for_a_full_clone(clone: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    real = subprocess.run
    monkeypatch.setattr("engine.serve.subprocess.run", lambda cmd, *a, **k: (calls.append(cmd), real(cmd, *a, **k))[1])
    prefetch_history_blobs(clone["path"], clone["shas"]["nov"])
    assert not any("fetch" in c for c in calls)
