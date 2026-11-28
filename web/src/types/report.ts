/**
 * Strict TypeScript contract for report.json and code_snippets.json.
 * Exact 1:1 mirror of engine/models.py.
 */

export type FindingCategory =
  | "cycle"
  | "hotspot"
  | "layer_violation"
  | "divergent_change"
  | "misplaced_method";

export type SeverityLevel = "critical" | "high" | "medium" | "low";
export type EdgeType =
  | "import"
  | "cochange"
  | "layer_violation"
  | "archunit_violation";
export type GraphLevel = "module" | "file";
export type DriftClassification =
  | "Healthy Evolution"
  | "AI-Induced Decay"
  | "Mixed";

export interface ReportMeta {
  repo_name: string;
  commit_sha: string;
  snapshot: string;
  analyzed_loc: number;
  analyzed_files: number;
  analyzed_modules: number;
  languages: string[];
  determinism_hash: string;
  llm_model: string | null;
  llm_input_tokens: number;
  llm_output_tokens: number;
  llm_cost_eur: number;
  archunit_rules_detected: number;
  generated_at: string;
}

export interface HealthScores {
  overall: number;
  coupling: number;
  cohesion: number;
  modularity: number;
  evolutionary_stability: number;
}

export interface ModuleNode {
  id: string;
  label: string;
  layer: string;
  language: string;
  file_count: number;
  loc: number;
  fan_in: number;
  fan_out: number;
  avg_lcom: number;
  churn: number;
  in_cycle: boolean;
  violation_count: number;
  health_score: number;
}

export interface FileNode {
  id: string;
  label: string;
  module: string;
  layer: string;
  language: string;
  loc: number;
  class_count: number;
  method_count: number;
  lcom: number;
  fan_in: number;
  fan_out: number;
  churn: number;
  in_cycle: boolean;
  violation_count: number;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  level: GraphLevel;
  edge_type: EdgeType;
  weight: number;
  is_cycle: boolean;
  is_violation: boolean;
  is_archunit_violation: boolean;
  is_cochange: boolean;
  rule_violated: string | null;
}

export interface ArchitectureGraph {
  modules: ModuleNode[];
  files: FileNode[];
  edges: GraphEdge[];
}

export interface EvidenceRef {
  file: string;
  start_line: number;
  end_line: number;
  symbol?: string | null;
  note?: string | null;
}

export interface ScoreBreakdown {
  severity: number;
  reach: number;
  churn: number;
}

export interface Finding {
  id: string;
  rank: number;
  category: FindingCategory;
  severity: SeverityLevel;
  title: string;
  score: number;
  score_breakdown: ScoreBreakdown;
  deterministic_facts: string[];
  llm_diagnosis: string;
  actionable_fix: string;
  affected_nodes: string[];
  affected_edges: string[];
  evidence_refs: EvidenceRef[];
}

export interface HotspotShift {
  target: string;
  metric: string;
  before: number;
  after: number;
  delta_pct: number;
  interpretation: string;
}

export interface SnapshotDiff {
  baseline_label: string;
  current_label: string;
  baseline_sha: string;
  current_sha: string;
  new_cycles: number;
  resolved_cycles: number;
  new_violations: number;
  resolved_violations: number;
  churn_delta_pct: number;
  loc_delta: number;
  health_delta: number;
  classification: DriftClassification;
  summary: string;
  hotspot_shifts: HotspotShift[];
}

export interface ArchitectureReport {
  meta: ReportMeta;
  health_scores: HealthScores;
  graph: ArchitectureGraph;
  findings: Finding[];
  snapshot_diff: SnapshotDiff | null;
}

export type CodeSnippets = Record<string, string>;

export interface RepoManifestEntry {
  id: string;
  label: string;
  subtitle: string;
  health: number;
  drift: DriftClassification | null;
}

export interface GraphOverlays {
  cycles: boolean;
  violations: boolean;
  hotspots: boolean;
  cochange: boolean;
}

