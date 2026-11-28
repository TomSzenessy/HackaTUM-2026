"""Local app server: serves the page and runs analyses on this computer. The API key never leaves this process.

    python -m studio.server            then open http://127.0.0.1:4177

Binds to 127.0.0.1 only. Requests that read source, change something or cost money need a custom header,
which a foreign web page cannot send without a CORS preflight that this server never grants.
"""
import argparse
import copy
import json
import re
import threading
import time
import traceback
import uuid
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from engine.core.code import SourceFile
from studio import api, compare, handoff, pipeline, source
from studio.languages import LANGUAGES, language_of

HOME = pipeline.HOME
UI = HOME / "ui"
DATA_FILE = re.compile(r"^/data/[a-z0-9-]+\.json$")
UI_FILE = re.compile(r"^/(app\.css|js/[a-z]+\.js)$")
JOBS = {}
LOCK = threading.Lock()  # guards JOBS and every job dict: worker threads write while requests read (#69)
MODELS = {"at": 0, "list": []}
MODELS_LOCK = threading.Lock()
KEEP_JOBS = 20  # finished runs kept for /api/runs/<id>
TIMELINES = {}  # "owner/name" -> (time, timeline): typing a link asks again within seconds
TIMELINE_TTL = 120


class BusyError(Exception):
    pass


def page():
    return (UI / "index.html").read_bytes()  # index.html carries its own doctype, charset and viewport (#71)


def embedding_models():
    """Embedding models of the configured endpoint; a failure is retried after a minute, not ten (#69)."""
    with MODELS_LOCK:
        if time.time() < MODELS["at"]:
            return MODELS["list"]
        try:
            MODELS["list"] = sorted(m.id for m in api.client(timeout=5, max_retries=1).models.list() if "embed" in m.id)
            MODELS["at"] = time.time() + 600
        except Exception as exc:  # no key or no network: the page then offers the configured model only
            print("could not list models:", type(exc).__name__)
            MODELS["at"] = time.time() + 60
        return MODELS["list"]


def running_job():
    with LOCK:
        return next((j for j in JOBS.values() if j["state"] == "running"), None)


def find_job(job_id):
    with LOCK:
        return JOBS.get(job_id)


def timeline_of(url):
    """Commits per month and tags of a GitHub repository, for picking an earlier commit; cached for two minutes."""
    owner, name, _ = pipeline.parse_link(url)
    key = f"{owner}/{name}".lower()
    with LOCK:
        hit = TIMELINES.get(key)
    if hit and time.time() - hit[0] < TIMELINE_TTL:
        return hit[1]
    data = pipeline.timeline(url)
    with LOCK:
        TIMELINES[key] = (time.time(), data)
    return data


def start(url, options, ref=None):
    _, _, link_ref = pipeline.parse_link(url)  # reject anything that is not a GitHub link before doing work
    ref = pipeline.check_ref(ref) if ref else link_ref
    pipeline.options_for(options)  # and options it cannot use (bad dates) before a thread starts (#69)
    with LOCK:
        if any(j["state"] == "running" for j in JOBS.values()):
            raise BusyError()
        job = {"id": uuid.uuid4().hex[:12], "url": url, "ref": ref, "state": "running", "stage": "clone", "fraction": 0, "detail": "", "done": {},
               "metrics": {}, "started": time.time(), "ended": None, "slug": None, "error": None, "usage": None, "cancel": False}
        finished = [j["id"] for j in JOBS.values() if j["state"] != "running"]
        for old in finished[:max(0, len(finished) - KEEP_JOBS + 1)]:
            del JOBS[old]
        JOBS[job["id"]] = job

    def progress(stage, fraction, detail=""):
        with LOCK:
            if job["cancel"]:
                raise pipeline.Cancelled()
            job.update(stage=stage, fraction=round(fraction, 3), detail=detail)
            if fraction >= 1:
                job["done"][stage] = {"detail": detail, "at": round(time.time() - job["started"], 1)}

    def on_metrics(**kw):
        with LOCK:
            job["metrics"].update(kw)

    def set_usage(usage):
        with LOCK:
            job["usage"] = usage

    def cancelled():
        with LOCK:
            return job["cancel"]

    def work():
        try:
            slug = pipeline.run(url=url, ref=ref, overrides=options, progress=progress, on_usage=set_usage, on_metrics=on_metrics,
                                cancelled=cancelled)
            result = {"slug": slug, "state": "done"}
        except pipeline.Cancelled:
            result = {"state": "cancelled"}
        except Exception as exc:
            traceback.print_exc()
            result = {"state": "failed", "error": str(exc)[:500] or type(exc).__name__}
        with LOCK:
            job.update(result, ended=time.time())

    threading.Thread(target=work, daemon=True).start()
    return job


def public_job(job):
    """A deep copy taken under the lock, so json.dumps never sees a dict the worker is changing (#69)."""
    with LOCK:
        out = copy.deepcopy({k: v for k, v in job.items() if k not in ("usage", "cancel")})
        usage = job["usage"]
    out["elapsed"] = round((out["ended"] or time.time()) - out["started"], 1)
    out["usage"] = usage.report() if usage else None
    return out


def analysis_of(slug):
    """The stored report of a repository and the folder it was made from."""
    entry = pipeline.registry().get(slug)
    path = pipeline.DATA / f"{slug}.json"
    if not entry or not path.is_file():
        raise KeyError("unknown repository")
    return _report(str(path), path.stat().st_mtime_ns), Path(entry["path"]).resolve()


@lru_cache(maxsize=4)
def _report(path, _version):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def source_path(slug, rel):
    """A file of the analysis, or a test file it names. Nothing else on this computer can be read."""
    report, root = analysis_of(slug)
    allowed = set(report["files"]["path"])
    if rel not in allowed:
        detail = pipeline.read_json(pipeline.DATA / f"{slug}-files.json", {})
        if not any(rel in row for row in detail.get("tests", [])):
            raise KeyError("this file is not part of the analysis")
    path = (root / rel).resolve()
    if root not in path.parents or not path.is_file() or path.stat().st_size > 2_000_000:
        raise KeyError("file not available")
    return report, path


def read_file(slug, rel):
    _, path = source_path(slug, rel)
    return {"path": rel, "text": path.read_text(encoding="utf-8", errors="replace")}


def compare_files(slug, a, b):
    """Whole-file comparison of any two analysed files."""
    units, lines = {}, {}
    for rel in (a, b):
        report, path = source_path(slug, rel)
        language = language_of(rel)
        if not language:
            raise KeyError("this language cannot be compared")
        units[rel] = source.parse(SourceFile(rel, path, language.id, "", ""))
        lines[rel] = path.read_text(encoding="utf-8", errors="replace").split("\n")
    paths = report["files"]["path"]
    edges = {(paths[s], paths[t]): line for s, t, line in report["edges"] if {paths[s], paths[t]} == {a, b}}
    out = compare.compare(units[a], units[b], lines[a], lines[b], edges)
    out["text"] = {"a": "\n".join(lines[a]), "b": "\n".join(lines[b])}
    return out


def search(slug, query):
    analysis_of(slug)
    store = api.CACHE / f"vec-{slug}.npz"
    if not store.exists():
        raise KeyError("this repository was analysed without embeddings")
    with np.load(store) as z:  # closes the zip file handle (#69)
        vectors, model, paths = z["vectors"], str(z["model"]), z["paths"]
    cfg = pipeline.config()
    usage = api.Usage(cfg["prices"]["usdPerMillion"])
    q = api.embed([f"task: search result | query: {query}"], cfg["embedding"], model, vectors.shape[1], usage)[0]
    scores = vectors @ q
    top = np.argsort(-scores, kind="stable")[:30]
    return {"hits": [[str(paths[i]), round(float(scores[i]), 3)] for i in top], "usd": usage.report()["usd"]}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(UI), **kwargs)

    def log_message(self, fmt, *args):
        if "/api/runs/" not in self.path:
            super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin in {f"http://{h}" for h in hosts})

    def trusted(self):
        return self.local() and self.headers.get("X-CheckGPT") == "1"

    def do_GET(self):
        if not self.local():
            return self.reply(403, {"error": "local requests only"})
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self.reply(200, page(), "text/html; charset=utf-8")
            if url.path == "/api/status":
                cfg = pipeline.config()
                job = running_job()
                running = public_job(job) if job else None
                return self.reply(200, {"live": True, "llm": api.llm_model(), "embeddingModels": embedding_models(),
                                        "languages": [{"id": lang.id, "title": lang.title} for lang in LANGUAGES],
                                        "defaults": {**cfg["run"], **cfg["params"]}, "stages": pipeline.STAGES, "running": running})
            if url.path.startswith("/api/runs/"):
                job = find_job(url.path.rsplit("/", 1)[-1])
                return self.reply(200, public_job(job)) if job else self.reply(404, {"error": "unknown run"})
            if url.path == "/api/timeline":
                if not self.trusted():  # it reaches GitHub: only this page may ask
                    return self.reply(403, {"error": "missing header"})
                try:
                    return self.reply(200, timeline_of(query.get("url", "")))
                except ValueError as exc:
                    return self.reply(400, {"error": str(exc)[:300]})
                except RuntimeError as exc:
                    return self.reply(502, {"error": str(exc)[:300]})
            if url.path in ("/api/file", "/api/search", "/api/compare"):
                if not self.trusted():
                    return self.reply(403, {"error": "missing header"})
                repo = query.get("repo", "")
                if url.path == "/api/file":
                    return self.reply(200, read_file(repo, query.get("path", "")))
                if url.path == "/api/compare":
                    return self.reply(200, compare_files(repo, query.get("a", ""), query.get("b", "")))
                text = query.get("q", "").strip()[:300]
                return self.reply(200, search(repo, text) if text else {"hits": [], "usd": 0})
            if DATA_FILE.match(url.path):
                path = pipeline.DATA / url.path.rsplit("/", 1)[-1]
                return self.reply(200, path.read_bytes()) if path.is_file() else self.reply(404, {"error": "not found"})
            if UI_FILE.match(url.path):
                return super().do_GET()
            return self.reply(404, {"error": "not found"})
        except KeyError as exc:
            return self.reply(404, {"error": str(exc).strip("'")})
        except Exception as exc:
            traceback.print_exc()
            return self.reply(500, {"error": f"{type(exc).__name__}"})

    def do_HEAD(self):
        self.reply(405, {"error": "not allowed"})

    def do_POST(self):
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if not self.trusted() or content_type != "application/json":
            return self.reply(403, {"error": "local requests only"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 20_000:
                return self.reply(413, {"error": "request too large"})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                return self.reply(400, {"error": "the request body must be a JSON object"})
            if self.path == "/api/runs":
                options = body.get("options") if isinstance(body.get("options"), dict) else {}
                ref = body.get("ref")
                return self.reply(202, public_job(start(str(body.get("url", "")), options, str(ref) if ref else None)))
            if self.path == "/api/handoff":  # may cost money: POST with the header, like a run
                ids = body.get("ids")
                if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                    return self.reply(400, {"error": "ids must be a non-empty list of action ids"})
                report, _ = analysis_of(str(body.get("repo", "")))
                return self.reply(200, handoff.generate(report, ids[:handoff.MAX_FINDINGS], pipeline.config(), body.get("ai") is not False))
            if self.path.startswith("/api/runs/") and self.path.endswith("/cancel"):
                job = find_job(self.path.split("/")[-2])
                if not job:
                    return self.reply(404, {"error": "unknown run"})
                with LOCK:
                    job["cancel"] = True
                return self.reply(202, public_job(job))
            return self.reply(404, {"error": "not found"})
        except BusyError:
            return self.reply(409, {"error": "A run is already in progress."})
        except KeyError as exc:
            return self.reply(404, {"error": str(exc).strip("'")})
        except (ValueError, TypeError) as exc:
            return self.reply(400, {"error": str(exc)[:300]})
        except Exception as exc:
            traceback.print_exc()
            return self.reply(500, {"error": f"{type(exc).__name__}"})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=4177)
    args = parser.parse_args()
    pipeline.write_index(pipeline.config())          # a fresh checkout has no report yet
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"checkGPT studio on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
