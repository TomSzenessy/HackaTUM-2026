export type Layer = 'frontend' | 'controller' | 'service' | 'repository'
export type Severity = 'critical' | 'high' | 'medium'
export type FindingCategory =
  | 'cycle'
  | 'layer_violation'
  | 'hotspot'
  | 'divergent_change'
  | 'misplaced_method'
  | 'docs_drift'
export type EdgeType = 'import' | 'co_change_hidden' | 'http_call'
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
  /** Statically detected HTTP links between frontend callers and backend routes. */
  http_links?: { calls: number; matched: number; routes: number }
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
  /** http_call only: zone of the calling file and of the matched route file. */
  source_zone?: Layer
  target_zone?: Layer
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

/** Git-declared AI assistance since the baseline (commit trailers and bot authors). */
export interface AiAssistance {
  since: string
  commits_total: number
  ai_commits: number
  ai_share_pct: number
  tools: Record<string, number>
  avg_lines_ai?: number
  avg_lines_other?: number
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
  /** Absent in live comparisons and legacy bundles. */
  ai_assistance?: AiAssistance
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
}

export type CodeSnippets = Record<string, string>

export interface RepoBundle {
  summary: RepoSummary
  report: RepositoryReport
  snippets: CodeSnippets
}

export type RouteName = 'atlas' | 'files' | 'findings' | 'finding' | 'evolution'
export type AtlasLayout = 'layers' | 'graph'
export type AtlasGroup = 'domain' | 'zone'

export interface Route {
  repo: string
  name: RouteName
  findingId?: string
  moduleId?: string
  fileId?: string
  symbolId?: string
  /** Zones expanded into their modules on the Atlas. */
  zones?: Layer[]
  /** Cluster (sub-directory of the module) the Atlas is zoomed into. */
  cluster?: string
  evidenceIndex?: number
  /** Start view: the layered overview (default) or the dependency graph of zones. */
  layout?: AtlasLayout
  /** Layers view: align same-named modules across zones (default) or list each zone alone. */
  group?: AtlasGroup
  /** Layers view: only modules with findings. */
  findingsOnly?: boolean
  /** Layers view: the selected domain (module name). */
  domain?: string
  /** Layers view: draw the selected domain's cross-domain links. */
  links?: boolean
  /** Layers view: columns that are expanded. Absent: every zone except Data & infra. */
  cols?: Layer[]
  /** Evolution: the commit (sha) the current snapshot is compared with. */
  base?: string
}
