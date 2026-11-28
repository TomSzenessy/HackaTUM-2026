import type { RepoSummary, RepositoryReport } from '../types'

/** Thrown when a data file parses as JSON but does not match the web contract (#29). */
export class ContractError extends Error {}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function need(condition: boolean, what: string): void {
  if (!condition) throw new ContractError(`Snapshot does not match the checkgtp contract: ${what}`)
}

/** Checks the fields every view dereferences, so a partial file shows the error screen, not a crash. */
export function assertReport(value: unknown): asserts value is RepositoryReport {
  need(isObject(value), 'report is not an object')
  const r = value as Record<string, unknown>
  need(isObject(r.meta) && typeof (r.meta as Record<string, unknown>).name === 'string', 'meta.name missing')
  need(isObject(r.health_scores) && typeof (r.health_scores as Record<string, unknown>).overall_score === 'number', 'health_scores missing')
  const graph = r.graph as Record<string, unknown>
  need(isObject(graph) && ['modules', 'files', 'edges'].every((k) => Array.isArray(graph[k])), 'graph.modules/files/edges missing')
  const edgeTypes = ['import', 'co_change_hidden', 'http_call']
  const zones = ['frontend', 'controller', 'service', 'repository']
  for (const edge of graph.edges as unknown[]) {
    need(isObject(edge) && typeof edge.source_id === 'string' && typeof edge.target_id === 'string', 'edge without endpoints')
    const type = (edge as Record<string, unknown>).edge_type
    need(typeof type === 'string' && edgeTypes.includes(type), `unknown edge_type ${String(type)}`)
    for (const key of ['source_zone', 'target_zone']) {
      const zone = (edge as Record<string, unknown>)[key]
      need(zone === undefined || (typeof zone === 'string' && zones.includes(zone)), `unknown ${key} ${String(zone)}`)
    }
  }
  need(Array.isArray(r.findings), 'findings missing')
  for (const f of r.findings as unknown[]) {
    need(isObject(f) && typeof f.id === 'string' && Array.isArray(f.evidence_refs), 'finding without id or evidence_refs')
  }
  need(isObject(r.snapshot_diff), 'snapshot_diff missing')
}

export function assertSummaries(value: unknown): asserts value is RepoSummary[] {
  need(Array.isArray(value), 'repositories.json is not a list')
  for (const s of value as unknown[]) {
    need(isObject(s) && typeof s.slug === 'string' && typeof s.name === 'string', 'repository entry without slug/name')
  }
}

export function assertSnippets(value: unknown): asserts value is Record<string, string> {
  need(isObject(value) && Object.values(value).every((v) => typeof v === 'string'), 'code_snippets.json is not a path -> text map')
}
