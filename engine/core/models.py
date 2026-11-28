"""Strict Pydantic v2 contract for report.json and code_snippets.json.

The deprecated web app reads a projection of this contract written by engine/export/ui_export.py
(web/src/types.ts).
"""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

FindingCategory = Literal[
    "cycle",
    "hotspot",
    "layer_violation",
    "divergent_change",
    "misplaced_method",
]

SeverityLevel = Literal["critical", "high", "medium", "low"]
EdgeType = Literal["import", "cochange", "layer_violation", "archunit_violation"]
GraphLevel = Literal["module", "file"]
DriftClassification = Literal["Healthy Evolution", "AI-Induced Decay", "Mixed"]


class ReportMeta(BaseModel):
    repo_name: str
    commit_sha: str
    snapshot: str = "HEAD"
    analyzed_loc: int = Field(ge=0)
    analyzed_files: int = Field(ge=0)
    analyzed_modules: int = Field(ge=0)
    languages: list[str] = Field(default_factory=list)
    determinism_hash: str
    llm_model: str | None = None
    llm_input_tokens: int = Field(default=0, ge=0)
    llm_output_tokens: int = Field(default=0, ge=0)
    llm_cost_eur: float = Field(default=0.0, ge=0.0)
    archunit_rules_detected: int = Field(default=0, ge=0)
    pipeline_runtime_sec: float = Field(default=0.0, ge=0.0)
    # ~4 characters per token over every analysed source file: the 'whole repo into an LLM' baseline (#13)
    source_tokens_estimate: int = Field(default=0, ge=0)
    # {language: {"internal": n, "resolved": m}}: in-repo imports and how many resolved to a file (#15)
    import_resolution: dict[str, dict[str, int]] = Field(default_factory=dict)
    generated_at: str


class HealthScores(BaseModel):
    overall: float = Field(ge=0.0, le=100.0)
    coupling: float = Field(ge=0.0, le=100.0)
    cohesion: float = Field(ge=0.0, le=100.0)
    modularity: float = Field(ge=0.0, le=100.0)
    evolutionary_stability: float = Field(ge=0.0, le=100.0)


class ModuleNode(BaseModel):
    id: str
    label: str
    layer: str  # e.g. "web", "service", "repository", "domain", "client", "shared", "unknown"
    language: str
    file_count: int = Field(ge=0)
    loc: int = Field(ge=0)
    fan_in: int = Field(ge=0)
    fan_out: int = Field(ge=0)
    avg_lcom: float = Field(ge=0.0, le=1.0)
    churn: int = Field(ge=0)
    in_cycle: bool = False
    violation_count: int = Field(default=0, ge=0)
    health_score: float = Field(default=100.0, ge=0.0, le=100.0)


class FileNode(BaseModel):
    id: str  # repo-relative POSIX path
    label: str  # basename
    module: str  # parent ModuleNode.id
    layer: str
    language: str
    loc: int = Field(ge=0)
    class_count: int = Field(default=0, ge=0)
    method_count: int = Field(default=0, ge=0)
    lcom: float = Field(ge=0.0, le=1.0)
    fan_in: int = Field(ge=0)
    fan_out: int = Field(ge=0)
    churn: int = Field(ge=0)
    in_cycle: bool = False
    violation_count: int = Field(default=0, ge=0)


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    level: GraphLevel
    edge_type: EdgeType = "import"
    weight: int = Field(default=1, ge=1)
    is_cycle: bool = False
    is_violation: bool = False
    is_archunit_violation: bool = False
    is_cochange: bool = False
    rule_violated: str | None = None


class ArchitectureGraph(BaseModel):
    modules: list[ModuleNode] = Field(default_factory=list)
    files: list[FileNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class EvidenceRef(BaseModel):
    file: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    symbol: str | None = None
    note: str | None = None


class ScoreBreakdown(BaseModel):
    severity: float = Field(ge=0.0)
    reach: float = Field(ge=0.0)
    churn: float = Field(ge=0.0)


class Finding(BaseModel):
    id: str
    rank: int = Field(ge=1)
    category: FindingCategory
    severity: SeverityLevel
    title: str
    score: float = Field(ge=0.0)
    score_breakdown: ScoreBreakdown
    deterministic_facts: list[str] = Field(min_length=1)
    llm_diagnosis: str
    actionable_fix: str
    affected_nodes: list[str] = Field(default_factory=list)
    affected_edges: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class HotspotShift(BaseModel):
    target: str
    metric: str
    before: float
    after: float
    delta_pct: float
    interpretation: str


class SnapshotDiff(BaseModel):
    baseline_label: str  # e.g. "Pre-March 2025 (2025-02-28)"
    current_label: str  # e.g. "HEAD (2026-11)"
    baseline_sha: str
    current_sha: str
    new_cycles: int = Field(ge=0)
    resolved_cycles: int = Field(ge=0)
    new_violations: int = Field(ge=0)
    resolved_violations: int = Field(ge=0)
    churn_delta_pct: float
    loc_delta: int
    health_delta: float
    classification: DriftClassification
    summary: str
    hotspot_shifts: list[HotspotShift] = Field(default_factory=list)


class FileDependencyRef(BaseModel):
    file_id: str
    label: str
    module: str
    layer: str
    edge_type: EdgeType = "import"
    is_cycle: bool = False
    is_violation: bool = False
    rule_violated: str | None = None


class CoChangePartner(BaseModel):
    file_id: str
    label: str
    module: str
    shared_commits: int = Field(ge=1)
    confidence: float = Field(ge=0.0, le=1.0)


class SemanticNeighbor(BaseModel):
    file_id: str
    label: str
    module: str
    layer: str
    similarity: float = Field(ge=0.0, le=1.0)
    reason: str


class RelatedDoc(BaseModel):
    path: str
    title: str
    match_type: Literal["explicit", "semantic", "both"] = "semantic"
    similarity: float = Field(ge=0.0, le=1.0)
    excerpt: str


class FileSymbol(BaseModel):
    name: str
    kind: Literal["class", "method"]
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    loc: int = Field(ge=0)


class FileInspection(BaseModel):
    file_id: str
    imports: list[FileDependencyRef] = Field(default_factory=list)
    imported_by: list[FileDependencyRef] = Field(default_factory=list)
    co_changed_with: list[CoChangePartner] = Field(default_factory=list)
    similar_files: list[SemanticNeighbor] = Field(default_factory=list)
    related_docs: list[RelatedDoc] = Field(default_factory=list)
    symbols: list[FileSymbol] = Field(default_factory=list)
    embedding_source: str | None = None


class AiTouchedFile(BaseModel):
    file: str
    ai_commits: int = Field(ge=0)
    commits: int = Field(ge=0)
    tools: list[str] = Field(default_factory=list)


class AiAssistance(BaseModel):
    """Git-declared AI assistance since a date (#8): Co-authored-by trailers and AI agent authors."""

    since: str
    commits_total: int = Field(default=0, ge=0)
    ai_commits: int = Field(default=0, ge=0)
    ai_share_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    tools: dict[str, int] = Field(default_factory=dict)
    monthly: list[dict[str, int | str]] = Field(default_factory=list)
    avg_lines_ai: float = Field(default=0.0, ge=0.0)
    avg_lines_other: float = Field(default=0.0, ge=0.0)
    files: list[AiTouchedFile] = Field(default_factory=list)


class CommitTopicEntry(BaseModel):
    sha: str
    subject: str
    topic: int | None = None
    files: list[str] = Field(default_factory=list)
    skipped: Literal["mass_change", "no_files", "rename_only", "empty_subject", "generic_subject", "invalid_embedding"] | None = None


class CommitTopicFile(BaseModel):
    role: str
    fan_in: int


class CommitTopics(BaseModel):
    schema_version: Literal[1] = 1
    snapshot: str
    embedding_backend: str | None = None
    embedding_model: str | None = None
    commit_url_prefix: str | None = None
    shallow: bool = False
    commits: list[CommitTopicEntry]
    files: dict[str, CommitTopicFile]


class ImportSite(BaseModel):
    file: str
    line: int


class DependencyCycleHop(BaseModel):
    source: str
    target: str
    source_file: str
    target_file: str
    line: int


class DependencyCycle(BaseModel):
    id: str
    members: list[str]
    example: list[DependencyCycleHop]
    excepted: bool = False


class DependencyCycles(BaseModel):
    schema_version: Literal[1] = 1
    file_cycles: list[DependencyCycle]
    module_cycles: list[DependencyCycle]
    self_imports: list[ImportSite]
    unresolved_imports: list[ImportSite]
    unmatched_exceptions: list[str]


class DependentPath(BaseModel):
    file: str
    distance: int
    path: list[str]


class FileChangeReach(BaseModel):
    direct_dependents: list[str]
    dependent_count: int
    blast_ratio: float
    affected_components: list[str]
    paths: list[DependentPath]
    paths_truncated: bool


class ChangeReach(BaseModel):
    schema_version: Literal[1] = 1
    snapshot: str
    commit_sha: str
    denominator: int
    path_limit: int
    import_resolution: dict[str, dict[str, int]] = Field(default_factory=dict)
    external_import_count: int = 0
    files: dict[str, FileChangeReach]


class ArchitectureReport(BaseModel):
    meta: ReportMeta
    health_scores: HealthScores
    graph: ArchitectureGraph
    findings: list[Finding] = Field(default_factory=list)
    snapshot_diff: SnapshotDiff | None = None
    ai_assistance: AiAssistance | None = None
    file_inspections: dict[str, FileInspection] = Field(default_factory=dict)
    commit_topics: CommitTopics | None = None
    dependency_cycles: DependencyCycles | None = None
    change_reach: ChangeReach | None = None


# Type alias for code_snippets.json: { "<repo_relative_path>": "<full file content>" }
CodeSnippets = dict[str, str]
