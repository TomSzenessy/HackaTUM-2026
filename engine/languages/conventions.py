"""Path conventions of Java and TypeScript/JavaScript repositories: the layer and module of a file.

Used by `JavaPlugin` and `TypeScriptPlugin` (formerly `engine.filters.infer_layer/infer_module`; moved
here so engine/analysis no longer depends on the plugins and the plugins no longer on engine/analysis).
"""

from __future__ import annotations


def infer_layer(rel_path: str, language: str) -> str:
    """Infer architectural layer from POSIX path segments and filename."""
    lower = rel_path.lower()
    parts = set(lower.split("/"))
    filename = lower.rsplit("/", 1)[-1]

    is_ts = language in ("typescript", "tsx", "javascript")
    if "webapp" in parts or "frontend" in parts:
        return "shared" if parts & {"shared", "core"} else "client"
    if is_ts:
        stem = filename.rsplit(".", 1)[0]
        if parts & {"api", "route", "routes"} or stem.endswith(("controller", "resource", "router")):
            return "web"
        if stem.endswith("repository"):
            return "repository"
        if stem.endswith("service"):
            return "service"
        if stem.endswith((".entity", ".model", ".dto")):
            return "domain"

    # Java and Node backend layer conventions
    if "web" in parts or "controller" in parts or "controllers" in parts or "rest" in parts or "resource" in parts:
        return "web"
    if filename.endswith(("resource.java", "controller.java")):
        return "web"
    if "repository" in parts or "repositories" in parts or "dao" in parts or filename.endswith("repository.java"):
        return "repository"
    if "service" in parts or "services" in parts or filename.endswith("service.java"):
        return "service"
    if "domain" in parts or "model" in parts or "models" in parts or "entity" in parts or "entities" in parts or "dto" in parts:
        return "domain"
    if "security" in parts or "config" in parts or "shared" in parts or "util" in parts or (is_ts and "core" in parts):
        return "shared"
    return "client" if is_ts else "unknown"

def infer_module(rel_path: str, language: str) -> str:
    """Infer intended module from folder hierarchy.

    Handles:
    - Java standard layouts: src/main/java/<tld>/<org>/<project>/<module>/...
      (e.g. src/main/java/de/tum/cit/aet/artemis/programming/... -> java:programming)
    - Angular/React webapp layouts: src/main/webapp/app/<module>/... -> web:<module>
    - Generic monorepo layouts: <top>/<subpkg>/...
    """
    parts = rel_path.split("/")

    # Java: find src/main/java anchor
    if language == "java":
        for i in range(len(parts) - 2):
            if parts[i] == "src" and parts[i + 1] == "main" and parts[i + 2] == "java":
                pkg_parts = parts[i + 3 : -1]  # exclude filename
                if not pkg_parts:
                    return "java:root"
                # Skip common reverse-DNS prefixes (e.g. de/tum/cit/aet/artemis or com/acme/app)
                skip = 0
                if pkg_parts[0] in {"com", "org", "net", "io", "de", "edu", "dev"}:
                    # Find first domain/module segment after org/project prefix
                    if len(pkg_parts) >= 5 and pkg_parts[0] == "de" and pkg_parts[1] == "tum":
                        # e.g. de/tum/cit/aet/artemis/<module> or de/tum/in/www1/artemis/<module>
                        skip = 5
                    elif len(pkg_parts) >= 4:
                        skip = 3
                    elif len(pkg_parts) >= 3:
                        skip = 2
                module_parts = pkg_parts[skip:]
                if module_parts:
                    return f"java:{module_parts[0]}"
                return f"java:{pkg_parts[-1]}"
        # Fallback for non-standard Java layout
        dirs = parts[:-1]
        if dirs:
            return f"java:{dirs[0]}"
        return "java:root"

    # TypeScript / TSX
    for marker in ("webapp/app", "src/app", "src/features", "src/modules", "src"):
        marker_parts = marker.split("/")
        for i in range(len(parts) - len(marker_parts)):
            if parts[i : i + len(marker_parts)] == marker_parts:
                after = parts[i + len(marker_parts) : -1]
                if after:
                    return f"web:{after[0]}"
                return "web:root"

    dirs = parts[:-1]
    if dirs:
        return f"web:{dirs[0]}"
    return "web:root"
