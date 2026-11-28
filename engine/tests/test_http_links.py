"""#41: static HTTP call edges. Each framework gets a hit, a miss and an ambiguous case."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import run_git
from engine.bundle_enrich import enrich
from engine.http_links import detect_http_links, segments, ui_edges
from engine.models import ArchitectureReport
from engine.run import main as cli_main
from engine.ui_export import build_ui_bundle

DATA = Path(__file__).resolve().parents[2] / "web" / "public" / "data"


def edges(*files: tuple[str, str]) -> dict[tuple[str, str], int]:
    return dict(detect_http_links(files).file_edges)


def call(url: str, extra: str = "") -> tuple[str, str]:
    return "app/svc.ts", f"export class S {{ resourceUrl = 'api/x'; get() {{ return this.http.get<A>({url}{extra}); }} }}"


SPRING = "import org.springframework.web.bind.annotation.*;\n@RestController\n@RequestMapping(\"api/exercise/\")\nclass {n} {{\n{body}\n}}\n"


def spring(name: str, body: str) -> tuple[str, str]:
    return f"java/{name}.java", SPRING.format(n=name, body=body)


def test_normalisation() -> None:
    assert segments("/api/v1/Courses/{id}/x/:y/${z}?q=1") == ("courses", "*", "x", "*", "*")
    assert segments("pages/[id]/[...rest]") == ("pages", "*", "**")


def test_spring_hit_miss_ambiguous() -> None:
    a = spring("ExerciseResource", '@GetMapping("exercises/{id}") Exercise get() {}\n@PostMapping({ "a/{b}", "c" }) void post() {}')
    b = spring("OtherResource", '@GetMapping("exercises/{id}") Exercise get() {}')
    assert edges(a, ("app/s.ts", "this.http.get(`api/exercise/exercises/${id}`)")) == {("app/s.ts", a[0]): 1}
    assert edges(a, ("app/s.ts", "this.http.post<void>(`api/exercise/a/${x}`, {})")) == {("app/s.ts", a[0]): 1}
    assert edges(a, ("app/s.ts", "this.http.get('api/exercise/unknown')")) == {}  # miss
    assert edges(a, ("app/s.ts", "this.http.delete(`api/exercise/exercises/${id}`)")) == {}  # wrong verb
    assert edges(a, b, ("app/s.ts", "this.http.get(`api/exercise/exercises/${id}`)")) == {}  # two route files


def test_class_field_urls_and_weak_matches() -> None:
    a = spring("ExerciseResource", '@GetMapping("exercises/{id}") Exercise get() {}\n@GetMapping("search") void s() {}')
    field = ("app/s.ts", "class S { private resourceUrl = 'api/exercise'; f(id) { return this.http.get(`${this.resourceUrl}/exercises/${id}`); } }")
    unknown = ("app/s.ts", "class S { f(id) { return this.http.get(`${this.resourceUrl}/exercises/${id}`); } }")  # unresolved field
    weak = ("app/s.ts", "this.http.get(`api/exercise/${kind}`)")  # a parameter standing in for the literal `search`
    commented = ("app/s.ts", "// this.http.get('api/exercise/search')\n")
    external = ("app/s.ts", "fetch('https://example.org/api/exercise/search')")
    assert edges(a, field) == {("app/s.ts", a[0]): 1}
    assert edges(a, unknown) == edges(a, weak) == edges(a, commented) == edges(a, external) == {}


JAXRS = """import jakarta.ws.rs.*;
{ann}
public class {n} {{
{body}
}}
"""


def test_jaxrs_sub_resource_locators() -> None:
    root = ("r/AdminRoot.java", JAXRS.format(ann='@Path("/admin")', n="AdminRoot", body='@Path("realms") public RealmsResource realms() {}'))
    realms = ("r/RealmsResource.java", JAXRS.format(ann="", n="RealmsResource", body='@GET public String list() {}\n@Path("{realm}") public RealmResource realm() {}'))
    realm = ("r/RealmResource.java", JAXRS.format(ann="", n="RealmResource", body='@GET @Path("events") @Produces({MediaType.X}) public String ev(@PathParam("realm") String r) {}'))
    other = ("r/OtherResource.java", JAXRS.format(ann='@Path("/admin/realms")', n="OtherResource", body='@GET @Path("{realm}/events") public String ev() {}'))
    client = ("js/clients.ts", 'class C { constructor() { super(client, { path: "/admin/realms/{realm}" }); }\n a = this.makeRequest({\n method: "GET",\n path: "/events",\n}); }')
    assert edges(root, realms, realm, client) == {("js/clients.ts", realm[0]): 1}
    assert edges(root, realms, realm, other, client) == {}  # two route files claim it
    miss = ("js/clients.ts", client[1].replace("/events", "/nothing"))
    assert edges(root, realms, realm, miss) == {}


def test_nest_hit_miss_ambiguous() -> None:
    ctl = lambda n, path: (f"api/{n}.controller.ts", f'@Controller({{ path: "{path}", version: "1" }})\nexport class C {{\n @Get("/:calendar/connect") a() {{}}\n @Post() b() {{}} }}')  # noqa: E731
    a, b = ctl("a", "/v2/calendars"), ctl("b", "/v2/calendars")
    hit = ("atoms/h.ts", "http.get(`/calendars/${calendar}/connect`)")
    assert edges(a, hit) == {("atoms/h.ts", a[0]): 1}
    assert edges(a, ("atoms/h.ts", "http.get('/nothing/here')")) == {}
    assert edges(a, ("atoms/h.ts", "http.post('/calendars')")) == {("atoms/h.ts", a[0]): 1}
    assert edges(a, b, hit) == {}


def test_next_hit_miss_ambiguous() -> None:
    route = ("apps/web/app/api/me/route.ts", "export async function GET() {}\nexport const POST = h;")
    page = ("apps/web/pages/api/me.ts", "export default function handler() {}")
    assert edges(route, ("ui/a.tsx", "await fetch('/api/me')")) == {("ui/a.tsx", route[0]): 1}
    assert edges(route, ("ui/a.tsx", "await fetch('/api/me', { method: 'POST' })")) == {("ui/a.tsx", route[0]): 1}
    assert edges(route, ("ui/a.tsx", "await fetch('/api/me', { method: 'DELETE' })")) == {}
    assert edges(route, ("ui/a.tsx", "await fetch('/api/nothing')")) == {}
    assert edges(route, page, ("ui/a.tsx", "await fetch('/api/me')")) == {}


TRPC = {
    "server/routers/_app.ts": "import { viewerRouter } from './viewer/_router';\nexport const appRouter = router({ viewer: viewerRouter });",
    "server/routers/viewer/_router.ts": "import { bookingsRouter as b } from './bookings/_router';\nexport const viewerRouter = router({ bookings: b, me });",
    "server/routers/viewer/bookings/_router.ts": "export const bookingsRouter = router({\n get: authedProcedure.input(z).query(async () => {}),\n create: p.mutation(h),\n});",
}


def test_trpc_hit_miss_ambiguous() -> None:
    files = list(TRPC.items())
    hit = ("web/a.tsx", "const q = trpc.viewer.bookings.get.useQuery(); utils.viewer.bookings.create.invalidate();")
    assert edges(*files, hit) == {("web/a.tsx", "server/routers/viewer/bookings/_router.ts"): 2}
    assert edges(*files, ("web/a.tsx", "trpc.viewer.bookings.nothing.useQuery()")) == {}  # miss
    assert edges(*files, ("web/a.tsx", "trpc.viewer.bookings.invalidate()")) == {}  # a router, not a procedure
    # a second, separate router tree serving the same procedure path makes it ambiguous
    twin = [(path.replace("server/", "other/"), text) for path, text in files]
    assert edges(*files, *twin, hit) == {}


def test_ui_edges_shape_zones_and_split() -> None:
    links = detect_http_links([
        spring("ExerciseResource", '@GetMapping("exercises") void g() {}'),
        ("java/ExerciseService.java", SPRING.format(n="ExerciseService", body='@GetMapping("svc") void s() {}')),
        ("app/s.ts", "this.http.get('api/exercise/exercises'); this.http.get('api/exercise/exercises'); this.http.get('api/exercise/svc')"),
    ])
    module = {"app/s.ts": "web:app", "java/ExerciseResource.java": "java:ex", "java/ExerciseService.java": "java:ex"}.get
    zones = {"app/s.ts": "frontend", "java/ExerciseResource.java": "controller", "java/ExerciseService.java": "service"}
    ids = {"app/s.ts", "java/ExerciseResource.java", "java/ExerciseService.java"}
    out = ui_edges(links, module, ids, {"web:app", "java:ex"}, zones.__getitem__)
    flags = {"edge_type": "http_call", "is_cycle": False, "is_layer_violation": False, "is_intended_mismatch": False}
    assert [(e["id"], e["weight"], e["source_zone"], e["target_zone"]) for e in out] == [
        ("http:web:app->java:ex@frontend->controller", 2, "frontend", "controller"),  # one module pair, two zone pairs
        ("http:web:app->java:ex@frontend->service", 1, "frontend", "service"),
        ("http:app/s.ts->java/ExerciseResource.java", 2, "frontend", "controller"),
        ("http:app/s.ts->java/ExerciseService.java", 1, "frontend", "service"),
    ]
    assert all({k: e[k] for k in flags} == flags for e in out)
    only = detect_http_links([spring("ExerciseResource", '@GetMapping("exercises") void g() {}'), ("app/s.ts", "this.http.get('api/exercise/exercises')")])
    single = ui_edges(only, module, ids, {"web:app", "java:ex"}, zones.__getitem__)
    assert single[0]["id"] == "http:web:app->java:ex" and single[0]["target_zone"] == "controller"  # one zone pair: no suffix
    assert ui_edges(links, lambda _: "web:app", set(), {"web:app"}, zones.__getitem__) == []  # self edges are dropped


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    files = {
        "src/main/java/de/tum/cit/aet/artemis/prog/web/ProgResource.java": (
            "package de.tum.cit.aet.artemis.prog.web;\n" + SPRING.format(n="ProgResource", body='@GetMapping("items/{id}") public int item() { return 1; }')),
        "src/main/java/de/tum/cit/aet/artemis/prog/service/ProgService.java":
            "package de.tum.cit.aet.artemis.prog.service;\npublic class ProgService { public int a() { return 1; } }\n",
        "src/main/java/de/tum/cit/aet/artemis/exam/service/ExamService.java":
            "package de.tum.cit.aet.artemis.exam.service;\npublic class ExamService { public int a() { return 1; } }\n",
        "src/main/webapp/app/prog/prog.service.ts":
            "export class ProgService { get(id: number) { return this.http.get(`api/exercise/items/${id}`); } }\n",
        "src/main/webapp/app/shared/format.ts": "export function fmt(x: string): string { return x.trim(); }\n",
    }
    repo.mkdir()
    run_git(repo, "init", "-q")
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    run_git(repo, "add", ".")
    run_git(repo, "commit", "-q", "-m", "init")
    return repo


def test_http_edges_never_feed_analysis(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    out = tmp_path / "out"
    assert cli_main(["--repo", str(repo), "--out", str(out), "--no-llm"]) == 0
    report = ArchitectureReport.model_validate_json((out / "report.json").read_text())
    snippets = json.loads((out / "code_snippets.json").read_text())
    assert all(e.edge_type != "http_call" for e in report.graph.edges)  # the analysis graph never sees them
    ui, _, _ = build_ui_bundle(report, snippets, slug="demo", name="a/demo", description="", repo_root=repo)
    http = [e for e in ui["graph"]["edges"] if e["edge_type"] == "http_call"]
    assert ui["meta"]["http_links"] == {"calls": 1, "matched": 1, "routes": 1}
    assert {e["id"] for e in http} >= {"http:web:prog->java:prog"}
    assert all(not (e["is_cycle"] or e["is_layer_violation"] or e["is_intended_mismatch"]) for e in http)
    ids = {e["id"] for e in http}
    for finding in ui["findings"]:
        assert not ids & set(finding["affected_edge_ids"])
    # module zones: the Java module is dominated by its service files, the TS module is frontend
    zone = {m["id"]: m["layer"] for m in ui["graph"]["modules"]}
    assert zone["web:prog"] == "frontend" and zone["java:prog"] in {"controller", "service"}
    # the same bundle without http edges is what the analysis produced
    assert ui["health_scores"]["overall_score"] == report.health_scores.overall


@pytest.mark.parametrize("slug", ["artemis", "keycloak", "calcom"])
def test_shipped_bundle_http_edges(slug: str) -> None:
    path = DATA / slug / "report.json"
    if not path.is_file():
        pytest.skip(f"{slug} bundle not generated")
    report = json.loads(path.read_text(encoding="utf-8"))
    graph = report["graph"]
    nodes = {m["id"] for m in graph["modules"]} | {f["id"] for f in graph["files"]}
    http = [e for e in graph["edges"] if e["edge_type"] == "http_call"]
    stats = report["meta"].get("http_links")
    if stats is None:
        pytest.skip(f"{slug} bundle predates #41")
    assert stats["matched"] <= stats["calls"] and stats["routes"] > 0
    assert http and len({e["id"] for e in graph["edges"]}) == len(graph["edges"])
    for e in http:
        assert e["id"].startswith(f"http:{e['source_id']}->{e['target_id']}") and e["source_id"] != e["target_id"]
        assert e["id"] == f"http:{e['source_id']}->{e['target_id']}" or e["id"].endswith(f"@{e['source_zone']}->{e['target_zone']}")
        assert {e["source_id"], e["target_id"]} <= nodes and e["weight"] >= 1
        assert not (e["is_cycle"] or e["is_layer_violation"] or e["is_intended_mismatch"])
        assert {e["source_zone"], e["target_zone"]} <= {"frontend", "controller", "service", "repository"}
    ids = {e["id"] for e in http}
    assert all(not ids & set(f["affected_edge_ids"]) for f in report["findings"])
    assert {m["layer"] for m in graph["modules"]} <= {"frontend", "controller", "service", "repository"}
    module_ids = {m["id"] for m in graph["modules"]}
    weight = sum(e["weight"] for e in http
                 if e["source_id"] in module_ids and (e["source_zone"], e["target_zone"]) == ("frontend", "controller"))
    assert weight > 0, "every repository has frontend -> API http calls"
    if slug == "calcom":
        assert len({m["layer"] for m in graph["modules"]}) >= 3


def test_enrich_is_idempotent_and_changes_nothing_else(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    run = tmp_path / "out"
    assert cli_main(["--repo", str(repo), "--out", str(run), "--no-llm"]) == 0
    report = ArchitectureReport.model_validate_json((run / "report.json").read_text())
    snippets = json.loads((run / "code_snippets.json").read_text())
    ui, _, _ = build_ui_bundle(report, snippets, slug="demo", name="a/demo", description="", repo_root=repo)
    first = json.loads(json.dumps(ui))
    enrich(ui, repo)
    assert json.dumps(ui, sort_keys=True) == json.dumps(first, sort_keys=True)
