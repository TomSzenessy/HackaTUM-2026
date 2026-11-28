"""Configuration, filter rules, layering rules, and scoring parameters."""

from __future__ import annotations

from dataclasses import dataclass

# Supported source file extensions mapped to tree-sitter language names.
EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".java": "java",
    ".ts": "typescript",
    ".tsx": "tsx",
}

# Directory segments aggressively excluded from analysis.
EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".github",
        ".gradle",
        ".idea",
        ".mvn",
        ".next",
        ".nuxt",
        ".venv",
        "__pycache__",
        "build",
        "coverage",
        "dist",
        "generated",
        "generated-sources",
        "i18n",
        "liquibase",
        "locales",
        "migrations",
        "node_modules",
        "out",
        "public",
        "resources",
        "static",
        "target",
        "test-fixtures",
        "fixtures",
        "__mocks__",
        "__snapshots__",
        "e2e",
        "cypress",
        "playwright",
        "vendor",
        "venv",
    }
)

# Path substrings that indicate test/generated/non-production files.
EXCLUDED_PATH_SUBSTRINGS: tuple[str, ...] = (
    "/src/test/",
    "/src/testFixtures/",
    "/test/",
    "/tests/",
    "/spec/",
    "/__tests__/",
    "/generated/",
    "/build/generated",
    "/target/generated",
    "/config/liquibase/",
    "/i18n/",
    "/assets/",
)

# Filename suffixes excluded from source analysis.
EXCLUDED_FILE_SUFFIXES: tuple[str, ...] = (
    ".spec.ts",
    ".spec.tsx",
    ".test.ts",
    ".test.tsx",
    ".d.ts",
    ".min.js",
    ".min.ts",
    ".generated.ts",
    ".pb.ts",
    "Test.java",
    "Tests.java",
    "IT.java",
    "Mock.java",
)

# Max file size to parse (skip huge generated/vendored blobs).
MAX_FILE_BYTES: int = 1_000_000  # 1 MB


@dataclass(frozen=True)
class LayerRule:
    name: str
    forbidden_source: str
    forbidden_target: str
    description: str


# Concrete intended architecture layering rules.
LAYER_RULES: tuple[LayerRule, ...] = (
    LayerRule(
        name="no-repository-to-web",
        forbidden_source="repository",
        forbidden_target="web",
        description="Repository layer must not depend on web/controller layer.",
    ),
    LayerRule(
        name="no-repository-to-service",
        forbidden_source="repository",
        forbidden_target="service",
        description="Repository layer must not depend on service layer.",
    ),
    LayerRule(
        name="no-domain-to-web",
        forbidden_source="domain",
        forbidden_target="web",
        description="Domain model must not depend on web/controller layer.",
    ),
    LayerRule(
        name="no-domain-to-service",
        forbidden_source="domain",
        forbidden_target="service",
        description="Domain model must not depend on service layer.",
    ),
    LayerRule(
        name="no-domain-to-repository",
        forbidden_source="domain",
        forbidden_target="repository",
        description="Domain model must not depend on repository/persistence layer.",
    ),
    LayerRule(
        name="no-client-to-backend",
        forbidden_source="client",
        forbidden_target="web",
        description="Frontend client must not directly import backend code.",
    ),
    LayerRule(
        name="no-client-to-service",
        forbidden_source="client",
        forbidden_target="service",
        description="Frontend client must not directly import backend services.",
    ),
    LayerRule(
        name="no-backend-to-client",
        forbidden_source="service",
        forbidden_target="client",
        description="Backend service must not import frontend client modules.",
    ),
)

# Severity weights used in Score = Severity * Reach * Churn.
SEVERITY_WEIGHTS: dict[str, float] = {
    "cycle": 9.0,
    "layer_violation": 8.0,
    "hotspot": 6.5,
    "divergent_change": 6.0,
    "misplaced_method": 5.5,
}

# Co-change coupling thresholds.
COCHANGE_MIN_COMMITS: int = 3
COCHANGE_MAX_FILES_PER_COMMIT: int = 25  # Ignore giant formatting/rename commits.
COCHANGE_MIN_CONFIDENCE: float = 0.35

# Hotspot thresholds.
# Complexity x churn hotspots (#16): a method this branchy, or a file this branchy in total.
HOTSPOT_MIN_METHOD_COMPLEXITY: int = 10
HOTSPOT_MIN_FILE_COMPLEXITY: int = 60
HOTSPOT_MIN_LCOM: float = 0.55

# LLM pricing (EUR per 1M tokens) for cost transparency.
DEFAULT_LLM_MODEL: str = "gpt-4o-mini"
LLM_PRICE_EUR_PER_1M_INPUT: float = 0.14
LLM_PRICE_EUR_PER_1M_OUTPUT: float = 0.56

# LLM Judge request bounds (#21): never hang a run or let one answer run away in cost.
JUDGE_TIMEOUT_SECONDS: float = 60.0
JUDGE_MAX_TOKENS: int = 2500
