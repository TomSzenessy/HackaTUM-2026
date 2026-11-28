"""Local analysis server for the Evolution page: compare the bundle snapshot with a chosen main-branch commit.

    python -m engine.serve --repo artemis=/path/to/clone [--repo calcom=...] [--port 8765] [--data web/public/data]

Standard library only. Binds 127.0.0.1, accepts nothing but a SHA from the repo's own commit list (never client
text to git), runs `compute_snapshot_diff` in a background job and caches finished results on disk.
Endpoints and shapes: docs/architecture/engine.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from engine.ui_export import ui_snapshot_diff

HOST = "127.0.0.1"
QUARTERS = 8
MAX_BODY = 4096
_SHA = re.compile(r"^[0-9a-f]{40}$")
_SHORT_SHA = re.compile(r"^[0-9a-f]{7,40}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d{1,5})?$")
_HOST_HEADER = re.compile(r"^(localhost|127\.0\.0\.1)(:\d{1,5})?$")
_HEALTH_FIELDS = (
    ("overall_score", "overall"), ("coupling_score", "coupling"), ("cohesion_score", "cohesion"),
    ("modularity_score", "modularity"), ("evolutionary_stability", "evolutionary_stability"),
)
Progress = Callable[[str], None]


class ServeError(Exception):
    """An error with an HTTP status and a message that is safe to show the client."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def cache_dir() -> Path:
    """Compare results live outside git: CHECKGPT_CACHE_DIR/compare or <project>/.cache/checkgpt/compare."""
    override = os.environ.get("CHECKGPT_CACHE_DIR")
    return (Path(override) if override else _project_root() / ".cache" / "checkgpt") / "compare"


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, timeout=timeout
    )
    return done.stdout.strip()


# --- repos and commit lists -------------------------------------------------------------------------------


def commit_info(repo: Path, sha: str) -> dict[str, str]:
    raw = _git(repo, "show", "-s", "--format=%H%x1f%cI%x1f%s", "--end-of-options", sha)
    full, date, subject = raw.split("\x1f", 2)
    return {"sha": full, "date": date, "subject": subject}


class Repo:
    """One served repository: its clone, the bundle facts it is compared against, and the commit whitelist."""

    def __init__(self, slug: str, path: Path, data_dir: Path) -> None:
        if not _SLUG.match(slug):
            raise ValueError(f"invalid repo slug {slug!r}")
        self.slug, self.path = slug, path.resolve()
        if not (self.path / ".git").exists():
            raise ValueError(f"{path} is not a git checkout")
        bundle = json.loads((data_dir / slug / "report.json").read_text(encoding="utf-8"))
        self.current_sha: str = bundle["meta"]["current_commit_sha"]
        self.baseline_sha: str = bundle["meta"].get("baseline_commit_sha") or ""
        self.bundle_health: float = bundle["health_scores"]["overall_score"]
        self.lock = threading.Lock()  # one analysis at a time per clone (a worktree add/remove each)
        self._commits: dict[str, Any] | None = None

    def verify_checkout(self) -> None:
        head = _git(self.path, "rev-parse", "HEAD")
        if head != self.current_sha:
            raise ServeError(
                409,
                f"clone of {self.slug} is at {head[:12]} but the bundle was built at {self.current_sha[:12]}; "
                f"run `git checkout --detach {self.current_sha}` in the clone",
            )

    def commits(self) -> dict[str, Any]:
        if self._commits is None:
            self.verify_checkout()
            self._commits = commit_list(self.path, self.current_sha, self.baseline_sha)
        return self._commits

    def allowed(self, sha: str) -> dict[str, str] | None:
        return next((c for c in self.commits()["commits"] if c["sha"] == sha), None)


def _utc(iso_date: str) -> datetime:
    return datetime.fromisoformat(iso_date).astimezone(timezone.utc)


def _quarter(iso_date: str) -> tuple[int, int]:
    """Calendar quarter in UTC, so a commit's committer time zone does not move it across a quarter edge."""
    when = _utc(iso_date)
    return when.year, (when.month - 1) // 3 + 1


def commit_list(repo: Path, current_sha: str, baseline_sha: str = "", quarters: int = QUARTERS) -> dict[str, Any]:
    """The last first-parent commit of each of the `quarters` calendar quarters before `current_sha`, plus the
    baseline, newest first. Only sha, date, subject and a label: no author names or emails."""
    current = commit_info(repo, current_sha)
    year, quarter = _quarter(current["date"])
    wanted = {}
    for _ in range(quarters):
        quarter -= 1
        if quarter == 0:
            year, quarter = year - 1, 4
        wanted[(year, quarter)] = f"{year} Q{quarter}"
    log = _git(repo, "log", "--first-parent", "--format=%H%x1f%cI%x1f%s", current_sha, timeout=120)
    picked: dict[str, dict[str, str]] = {}
    seen: set[tuple[int, int]] = set()
    for line in log.splitlines():  # newest first: the first hit per quarter is its last commit
        sha, date, subject = line.split("\x1f", 2)
        key = _quarter(date)
        if key in wanted and key not in seen:
            seen.add(key)
            picked[sha] = {"sha": sha, "date": date, "subject": subject, "label": wanted[key]}
    if baseline_sha and _SHORT_SHA.match(baseline_sha):
        try:
            base = commit_info(repo, baseline_sha)
            picked[base["sha"]] = {**base, "label": "baseline"}
        except subprocess.CalledProcessError:
            pass  # a baseline outside this clone's history is simply not offered
    ordered = sorted(picked.values(), key=lambda c: _utc(c["date"]), reverse=True)
    return {"current": current, "commits": ordered}


# --- analysis ---------------------------------------------------------------------------------------------


def prefetch_history_blobs(repo: Path, ref: str, max_commits: int = 2000) -> None:
    """In a blob-less partial clone every blob `git log --numstat` needs is fetched lazily, one network round trip per
    commit (about 20 minutes for 2000 commits); one batched request for exactly those blobs takes seconds. A full
    clone has nothing to fetch, and a failed prefetch only falls back to the lazy path."""
    promisor = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", "remote.origin.promisor"], capture_output=True, text=True
    )
    if promisor.stdout.strip() != "true":
        return
    raw = _git(repo, "log", f"-n{max_commits}", "--no-merges", "--no-renames", "--format=", "--raw", "--no-abbrev",
               "--end-of-options", ref, timeout=120)
    oids = {oid for line in raw.splitlines() if line.startswith(":")
            for oid in line.split()[2:4] if oid.strip("0")}
    if oids:
        subprocess.run(
            ["git", "-C", str(repo), "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags",
             "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin"],
            input="\n".join(sorted(oids)) + "\n", capture_output=True, text=True, timeout=900,
        )


def _native_current(repo: Repo, progress: Progress):
    """The native ArchitectureReport of the clone at the bundle commit: the deterministic pipeline, no LLM, no
    embedding server. Cached by sha because it is the slow half of the first compare."""
    from engine.models import ArchitectureReport

    path = cache_dir().parent / "native" / repo.slug / f"{repo.current_sha}.json"
    try:
        return ArchitectureReport.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    from engine.run import run_pipeline

    progress(f"Fetching history of {repo.current_sha[:7]}")
    prefetch_history_blobs(repo.path, repo.current_sha)
    progress(f"Analysing current checkout {repo.current_sha[:7]}")
    with tempfile.TemporaryDirectory(prefix="checkgpt_serve_") as tmp:
        report = run_pipeline(
            repo.path, Path(tmp), use_llm=False, enable_embeddings=False, ai_since=None, baseline_ref=None
        )
    if abs(report.health_scores.overall - repo.bundle_health) >= 0.05:
        # The usual cause is an incomplete git history (churn counts as zero), which would skew every comparison.
        raise ServeError(
            500,
            f"recomputed health {report.health_scores.overall} differs from the bundle's {repo.bundle_health}; "
            "check the clone's history (git log must succeed) and that it sits at the bundle commit",
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = path.with_suffix(".tmp")
    tmp_file.write_text(report.model_dump_json(), encoding="utf-8")
    tmp_file.replace(path)
    return report


def _health(scores: Any, base: Any = None) -> dict[str, Any]:
    out: dict[str, Any] = {ui: getattr(scores, native) for ui, native in _HEALTH_FIELDS}
    if base is not None:
        out["deltas"] = {ui: round(getattr(scores, native) - getattr(base, native), 1) for ui, native in _HEALTH_FIELDS}
    return out


def analyze_compare(repo: Repo, base: dict[str, str], progress: Progress) -> dict[str, Any]:
    """Compare the bundle snapshot with `base` (an entry of the commit list); returns the API `result`."""
    from engine.diff import compute_snapshot_diff

    repo.verify_checkout()
    current = _native_current(repo, progress)
    progress(f"Fetching history of {base['sha'][:7]}")
    prefetch_history_blobs(repo.path, base["sha"])
    progress(f"Analysing base {base['sha'][:7]}")
    native_diff = compute_snapshot_diff(
        repo_root=repo.path,
        current_report=current,
        baseline_ref=base["sha"],
        baseline_label=f"{base['label']} ({base['date'][:10]})",
        max_commits=2000,  # what engine.run uses for the bundle
    )
    diff, _classification, _sha, _date, _delta = ui_snapshot_diff(native_diff)
    base_health = native_diff.baseline_health
    cur = repo.commits()["current"]
    return {
        "base": {"sha": base["sha"], "date": base["date"], "health_scores": _health(base_health)},
        "current": {"sha": cur["sha"], "date": cur["date"], "health_scores": _health(current.health_scores, base_health)},
        "snapshot_diff": diff,
        "counts": {  # exact numbers: the UI diff lists carry only examples
            "new_cycles": native_diff.new_cycles, "resolved_cycles": native_diff.resolved_cycles,
            "new_violations": native_diff.new_violations, "resolved_violations": native_diff.resolved_violations,
            "loc_delta": native_diff.loc_delta, "churn_delta_pct": native_diff.churn_delta_pct,
            "health_delta": native_diff.health_delta,
        },
        "current_check": {
            "bundle_overall": repo.bundle_health,
            "recomputed_overall": current.health_scores.overall,
            "matches": abs(repo.bundle_health - current.health_scores.overall) < 0.05,
        },
    }


Analyzer = Callable[[Repo, dict[str, str], Progress], dict[str, Any]]


# --- jobs -------------------------------------------------------------------------------------------------


class Job:
    def __init__(self, slug: str, base: str) -> None:
        self.id, self.slug, self.base = uuid.uuid4().hex, slug, base
        self.status, self.stage = "queued", "queued"
        self.started = time.monotonic()
        self.finished: float | None = None
        self.result: dict[str, Any] | None = None
        self.error: str | None = None

    def view(self) -> dict[str, Any]:
        elapsed = (self.finished or time.monotonic()) - self.started
        out: dict[str, Any] = {"job": self.id, "status": self.status, "stage": self.stage, "elapsed_sec": round(elapsed, 1)}
        if self.result is not None:
            out["result"] = self.result
        if self.error is not None:
            out["error"] = self.error
        return out


class Jobs:
    def __init__(self, repos: dict[str, Repo], analyze: Analyzer) -> None:
        self.repos, self.analyze = repos, analyze
        self.jobs: dict[str, Job] = {}
        self._guard = threading.Lock()

    @staticmethod
    def _cache_file(slug: str, base: str) -> Path:
        return cache_dir() / slug / f"{base}.json"

    def _cached(self, repo: Repo, base: str) -> dict[str, Any] | None:
        try:
            result = json.loads(self._cache_file(repo.slug, base).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return result if result.get("current", {}).get("sha") == repo.current_sha else None  # stale after a new bundle

    def submit(self, repo: Repo, base: dict[str, str]) -> Job:
        with self._guard:
            for job in self.jobs.values():  # the same comparison already queued or running is shared
                if (job.slug, job.base) == (repo.slug, base["sha"]) and job.status in ("queued", "running"):
                    return job
            job = Job(repo.slug, base["sha"])
            self.jobs[job.id] = job
            cached = self._cached(repo, base["sha"])
            if cached is not None:
                job.status, job.stage, job.result, job.finished = "done", "cached", cached, time.monotonic()
            else:
                threading.Thread(target=self._run, args=(job, repo, base), daemon=True).start()
            return job

    def _run(self, job: Job, repo: Repo, base: dict[str, str]) -> None:
        try:
            with repo.lock:
                job.status = "running"
                job.stage = "starting"

                def progress(stage: str) -> None:
                    job.stage = stage

                result = self.analyze(repo, base, progress)
            path = self._cache_file(repo.slug, base["sha"])
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
            job.result, job.stage, job.status = result, "done", "done"
        except Exception as exc:  # a failed job reports itself; the server keeps serving
            job.error, job.stage, job.status = (str(exc) or type(exc).__name__)[:500], "failed", "error"
        finally:
            job.finished = time.monotonic()

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)


# --- HTTP -------------------------------------------------------------------------------------------------


def _handler(repos: dict[str, Repo], jobs: Jobs) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "checkgpt-serve"

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[checkgpt.serve] {self.address_string()} {fmt % args}\n")

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            return origin is None or bool(_ORIGIN.match(origin))

        def _send(self, status: int, payload: Any = None) -> None:
            body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            origin = self.headers.get("Origin")
            if origin and _ORIGIN.match(origin):
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            if status != 204:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _guarded(self, fn: Callable[[], Any]) -> None:
            # Host + Origin checks keep another site (or a rebinding DNS name) from driving the local server.
            if not _HOST_HEADER.match(self.headers.get("Host", "")) or not self._origin_ok():
                return self._send(403, {"error": "forbidden origin or host"})
            try:
                status, payload = fn()
            except ServeError as exc:
                status, payload = exc.status, {"error": str(exc)}
            except subprocess.SubprocessError as exc:
                status, payload = 500, {"error": f"git failed: {str(exc)[:200]}"}
            self._send(status, payload)

        def do_OPTIONS(self) -> None:  # noqa: N802
            if not self._origin_ok():
                return self._send(403, {"error": "forbidden origin"})
            self.send_response(204)
            origin = self.headers.get("Origin")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            self._guarded(self._get)

        def do_POST(self) -> None:  # noqa: N802
            self._guarded(self._post)

        def _repo(self, slug: str) -> Repo:
            if slug not in repos:
                raise ServeError(404, f"unknown repo {slug!r}")
            return repos[slug]

        def _get(self) -> tuple[int, Any]:
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                return 200, {"ok": True, "repos": sorted(repos)}
            if m := re.fullmatch(r"/api/jobs/([0-9a-f]{32})", path):
                job = jobs.get(m.group(1))
                if job is None:
                    raise ServeError(404, "unknown job")
                return 200, job.view()
            if m := re.fullmatch(r"/api/([a-z0-9][a-z0-9._-]*)/commits", path):
                return 200, self._repo(m.group(1)).commits()
            raise ServeError(404, "not found")

        def _post(self) -> tuple[int, Any]:
            m = re.fullmatch(r"/api/([a-z0-9][a-z0-9._-]*)/compare", self.path.split("?", 1)[0])
            if not m:
                raise ServeError(404, "not found")
            repo = self._repo(m.group(1))
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                raise ServeError(400, "body must be a small JSON object")
            try:
                body = json.loads(self.rfile.read(length))
            except ValueError:
                raise ServeError(400, "body is not valid JSON") from None
            base = body.get("base") if isinstance(body, dict) else None
            if not isinstance(base, str) or not _SHA.match(base):
                raise ServeError(400, "base must be a 40-hex commit sha from /commits")
            entry = repo.allowed(base)
            if entry is None:
                raise ServeError(400, "base is not in this repo's commit list")
            return 202, jobs.submit(repo, entry).view()

    return Handler


def make_server(
    repos: dict[str, Repo], host: str = HOST, port: int = 8765, analyze: Analyzer = analyze_compare
) -> ThreadingHTTPServer:
    """Build the server; refuses any host but loopback."""
    if host != HOST:
        raise ValueError(f"engine.serve binds {HOST} only, not {host!r}")
    server = ThreadingHTTPServer((host, port), _handler(repos, Jobs(repos, analyze)))
    server.daemon_threads = True
    return server


def _repo_arg(value: str) -> tuple[str, Path]:
    slug, sep, path = value.partition("=")
    if not sep or not slug or not path:
        raise argparse.ArgumentTypeError("expected slug=/path/to/clone")
    return slug, Path(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local analysis server for the Evolution page (127.0.0.1 only)")
    parser.add_argument("--repo", action="append", required=True, type=_repo_arg, help="slug=/path/to/clone (repeatable)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=_project_root() / "web" / "public" / "data")
    args = parser.parse_args(argv)
    try:
        repos = {slug: Repo(slug, path, args.data) for slug, path in args.repo}
        server = make_server(repos, port=args.port)
    except (ValueError, OSError, KeyError) as exc:
        print(f"[checkgpt.serve] {exc}", file=sys.stderr)
        return 2
    print(f"[checkgpt.serve] http://{HOST}:{args.port}  repos: {', '.join(sorted(repos))}", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
