"""Architecture zones (#41): the four areas the Atlas shows (Frontend, API, Business logic, Data).

A zone is a UI `layer` value. Java keeps the engine's layer mapping; TypeScript/JavaScript, which the
engine's `infer_layer` treats as client code wholesale, is classified from its path (cal.com keeps its
tRPC routers, Prisma schema and shared libraries in TypeScript too). A module's zone is the zone
holding the most lines of its files, so one stray file never relabels a module.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

FRONTEND, CONTROLLER, SERVICE, REPOSITORY = "frontend", "controller", "service", "repository"
ZONES = (FRONTEND, CONTROLLER, SERVICE, REPOSITORY)  # data flow order; also the tie-break

# The engine layer (filters.infer_layer) mapped onto the four zones; Java keeps this mapping.
LAYER_MAP = {
    "client": FRONTEND,
    "web": CONTROLLER,
    "service": SERVICE,
    "shared": SERVICE,
    "unknown": SERVICE,
    "repository": REPOSITORY,
    "domain": REPOSITORY,
}

_TS_LANGUAGES = ("typescript", "tsx")
_API_DIRS = {"api", "trpc", "routers", "controllers", "routes", "handlers"}
_API_SUFFIXES = (".controller.ts", ".router.ts", ".handler.ts")
_DATA_DIRS = {"prisma", "db", "database", "repository", "repositories", "migrations"}
_VIEW_DIRS = {"components", "pages", "app", "ui"}
_LOGIC_DIRS = {"lib", "services", "server", "domain", "features"}


def ui_layer(layer: str, language: str) -> str:
    """The pre-#41 mapping from the engine layer; kept for the folded "+N smaller" nodes."""
    if language in _TS_LANGUAGES and layer in ("client", "shared"):
        return FRONTEND
    return LAYER_MAP.get(layer, SERVICE)


def file_zone(path: str, engine_layer: str, language: str) -> str:
    """Zone of one file. First matching rule wins; TypeScript defaults to the frontend."""
    if language not in _TS_LANGUAGES:
        return LAYER_MAP.get(engine_layer, SERVICE)
    *dirs, name = path.lower().split("/")
    dirs = set(dirs)
    if dirs & {"webapp", "frontend"}:
        return FRONTEND
    if dirs & _API_DIRS or name.endswith(_API_SUFFIXES):
        return CONTROLLER
    if dirs & _DATA_DIRS or name.endswith(".repository.ts"):
        return REPOSITORY
    if name.endswith(".tsx") or dirs & _VIEW_DIRS:
        return FRONTEND
    if dirs & _LOGIC_DIRS:
        return SERVICE
    return FRONTEND


def module_zones(files: Iterable[tuple[str, str, str, str, int]]) -> dict[str, str]:
    """module id -> zone with the largest LOC, from (module, path, engine layer, language, loc) rows."""
    loc: dict[str, Counter] = {}
    for module, path, layer, language, lines in files:
        loc.setdefault(module, Counter())[file_zone(path, layer, language)] += lines
    return {
        module: max(ZONES, key=lambda z: (counts[z], -ZONES.index(z)))
        for module, counts in loc.items()
    }
