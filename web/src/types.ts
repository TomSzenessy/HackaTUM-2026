export type Layer = 'frontend' | 'controller' | 'service' | 'repository'
export type Severity = 'critical' | 'high' | 'medium'
export type FindingCategory =
  | 'cycle'
  | 'layer_violation'
  | 'hotspot'
  | 'divergent_change'
  | 'misplaced_method'
  | 'docs_drift'
export type EdgeType = 'import' | 'co_change_hidden'
export type DiffClassification = 'healthy_evolution' | 'mixed' | 'ai_induced_decay'

export interface RepoSummary {
  slug: string
  name: string
  short_name: string
  description: string
  languages: string[]
  snapshot_label: string
  overall_score: number
  delta: number
  classification: DiffClassification
}

export interface HealthScores {
  overall_score: number
  coupling_score: number
  cohesion_score: number
  modularity_score: number
  evolutionary_stability: number
  deltas: {
    overall_score: number
    coupling_score: number
    cohesion_score: number
    modularity_score: number
    evolutionary_stability: number
  }
}

export interface RepoMeta {
  name: string
  short_name: string
  org: string
  description: string
  languages: string[]
  total_loc: number
  total_files: number
  total_modules: number
  current_commit_sha: string
  current_date: string
  baseline_commit_sha: string
  baseline_date: string
  determinism_hash: string
  llm_cost_eur: number
  llm_tokens_used: number
  pipeline_runtime_sec: number
  /** Share of in-repo imports resolved to a file, per language (0-100). */
  import_resolution?: Record<string, number>
  /** Reading the whole analysed source with the judge model, for contrast with llm_cost_eur. */
  naive_llm?: { tokens: number; cost_eur: number; context_windows: number }
  snapshot_label: string
  headline: string
  headline_emphasis: string
  lede: string
}

export interface GraphModule {
  id: string
  name: string
  full_name: string
  layer: Layer
  loc: number
  file_count: number
  fan_in: number
  fan_out: number
  avg_churn: number
  health_score: number
  has_archunit_rule: boolean
}

export interface GraphFile {
  id: string
  path: string
  module_id: string
  loc: number
  lcom: number
  fan_in: number
  fan_out: number
  churn: number
  hotspot_score: number
  has_test_file: boolean
  language: string
  /** Everything that transitively imports this file, from the full graph (#14). */
  blast_radius?: { files: number; direct: number; modules: string[] }
}

export interface GraphEdge {
  id: string
  source_id: string
  target_id: string
  weight: number
  edge_type: EdgeType
  is_cycle: boolean
  is_layer_violation: boolean
  is_intended_mismatch: boolean
}

export interface EvidenceRef {
  file_path: string
  start_line: number
  end_line: number
  annotation: string
}

export interface Finding {
  rank: number
  id: string
  title: string
  category: FindingCategory
  severity: Severity
  impact_score: number
  deterministic_facts: string[]
  diagnosis: string
  actionable_fix: string
  affected_node_ids: string[]
  affected_edge_ids: string[]
  evidence_refs: EvidenceRef[]
}

export interface SnapshotCycle {
  title: string
  path: string[]
  introduced_in: string
  weight: number
}

export interface EmergingHotspot {
  file_path: string
  module: string
  hotspot_score: number
  churn_growth: string
  note: string
}

export interface LayerViolationDiff {
  title: string
  path: string
  introduced_in: string
  weight: number
}

export interface HealthyRefactor {
  module: string
  loc_delta: string
  coupling_delta: string
  note: string
}

export interface SnapshotDiff {
  classification: DiffClassification
  summary: string
  verdict_headline: string
  verdict_note: string
  new_cycles: SnapshotCycle[]
  resolved_cycles: SnapshotCycle[]
  emerging_hotspots: EmergingHotspot[]
  new_layer_violations: LayerViolationDiff[]
  healthy_refactors: HealthyRefactor[]
}

export interface FileDependencyRef {
  file_id: string
  label: string
  module: string
  layer: string
  edge_type: string
  is_cycle: boolean
  is_violation: boolean
  rule_violated?: string | null
}

export interface ModuleDependencyRef {
  module_id: string
  name: string
  layer: string
  weight: number
  is_cycle: boolean
  is_violation: boolean
}

export interface CoChangePartner {
  file_id: string
  label: string
  module: string
  shared_commits: number
  confidence: number
}

export interface SemanticNeighbor {
  file_id: string
  label: string
  module: string
  layer: string
  similarity: number
  reason: string
}

export interface RelatedDoc {
  path: string
  title: string
  match_type: 'explicit' | 'semantic' | 'both'
  similarity: number
  excerpt: string
}

export interface FileSymbol {
  name: string
  kind: 'class' | 'method'
  start_line: number
  end_line: number
  loc: number
}

export interface FileInspection {
  file_id: string
  imports: FileDependencyRef[]
  imported_by: FileDependencyRef[]
  module_imports?: ModuleDependencyRef[]
  module_imported_by?: ModuleDependencyRef[]
  co_changed_with: CoChangePartner[]
  similar_files: SemanticNeighbor[]
  related_docs: RelatedDoc[]
  symbols?: FileSymbol[]
  embedding_source?: string | null
}

export interface SemanticTwin {
  file_a: string
  module_a: string
  module_a_name: string
  file_b: string
  module_b: string
  module_b_name: string
  similarity: number
  has_direct_import: boolean
  blast_files_combined: number
  why: string
}

export interface UndocumentedHotspot {
  file_id: string
  module_id: string
  module_name: string
  hotspot_score: number
  churn: number
  loc: number
  blast_files: number
  blast_modules: number
  has_test_file: boolean
  has_explicit_doc: boolean
  best_doc_sim: number
  best_doc_path: string | null
  best_doc_title: string | null
}

export interface SemanticConceptHit {
  file_id: string
  module_id: string
  module_name: string
  similarity: number
  blast_files: number
  hotspot_score: number
}

export interface SemanticConceptQuery {
  label: string
  query: string
  hits: SemanticConceptHit[]
}

export interface SemanticInsights {
  backend: string
  model: string
  dimensions: number
  embedded_files: number
  embedded_docs: number
  cross_module_twins: SemanticTwin[]
  undocumented_hotspots: UndocumentedHotspot[]
  concept_queries: SemanticConceptQuery[]
}

export interface CommitTopicEntry {
  sha: string
  subject: string
  topic: number | null
  files: string[]
  skipped: 'mass_change' | 'no_files' | 'rename_only' | 'empty_subject' | 'generic_subject' | 'invalid_embedding' | null
}

export interface CommitTopicsExport {
  schema_version: 1
  snapshot: string
  embedding_backend: string | null
  embedding_model: string | null
  commit_url_prefix?: string | null
  shallow: boolean
  commits: CommitTopicEntry[]
  files: Record<string, { role: string; fan_in: number }>
}

export interface RepositoryReport {
  meta: RepoMeta
  health_scores: HealthScores
  graph: {
    modules: GraphModule[]
    files: GraphFile[]
    edges: GraphEdge[]
  }
  findings: Finding[]
  snapshot_diff: SnapshotDiff
  file_inspections?: Record<string, FileInspection>
  semantic_insights?: SemanticInsights
  commit_topics_available?: boolean
}

export type CodeSnippets = Record<string, string>

export interface RepoBundle {
  summary: RepoSummary
  report: RepositoryReport
  snippets: CodeSnippets
}

export type RouteName = 'overview' | 'atlas' | 'files' | 'findings' | 'finding' | 'evolution'

export interface Route {
  repo: string
  name: RouteName
  findingId?: string
  moduleId?: string
  fileId?: string
}
