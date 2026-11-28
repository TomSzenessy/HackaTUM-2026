import type { CommitTopicEntry, CommitTopicsExport, RepoSummary, RepositoryReport } from '../types'

/** Thrown when a data file parses as JSON but does not match the web contract (#29). */
export class ContractError extends Error {}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function need(condition: boolean, what: string): void {
  if (!condition) throw new ContractError(`Snapshot does not match the checkGPT contract: ${what}`)
}

/** Checks the fields every view dereferences, so a partial file shows the error screen, not a crash. */
export function assertReport(value: unknown): asserts value is RepositoryReport {
  need(isObject(value), 'report is not an object')
  const r = value as Record<string, unknown>
  need(isObject(r.meta) && typeof (r.meta as Record<string, unknown>).name === 'string', 'meta.name missing')
  need(isObject(r.health_scores) && typeof (r.health_scores as Record<string, unknown>).overall_score === 'number', 'health_scores missing')
  const graph = r.graph as Record<string, unknown>
  need(isObject(graph) && ['modules', 'files', 'edges'].every((k) => Array.isArray(graph[k])), 'graph.modules/files/edges missing')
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

const skipReasons: readonly CommitTopicEntry['skipped'][] = [
  'mass_change', 'no_files', 'rename_only', 'empty_subject', 'generic_subject', 'invalid_embedding', null,
]

export function assertCommitTopics(value: unknown): asserts value is CommitTopicsExport {
  need(isObject(value), 'commit topics are not an object')
  const data = value as Record<string, unknown>
  need(data.schema_version === 1 && typeof data.snapshot === 'string' && typeof data.shallow === 'boolean', 'invalid commit topics metadata')
  need([data.embedding_backend, data.embedding_model].every((item) => item === null || typeof item === 'string'), 'invalid commit embedding provenance')
  need(Array.isArray(data.commits), 'commit topics list missing')
  for (const commit of data.commits as unknown[]) {
    need(
      isObject(commit) && typeof commit.sha === 'string' && typeof commit.subject === 'string'
      && (commit.topic === null || (typeof commit.topic === 'number' && Number.isSafeInteger(commit.topic) && commit.topic > 0))
      && Array.isArray(commit.files) && commit.files.every((file) => typeof file === 'string')
      && skipReasons.includes(commit.skipped as CommitTopicEntry['skipped']),
      'invalid commit topics entry'
    )
  }
  need(isObject(data.files) && Object.values(data.files).every((file) =>
    isObject(file) && typeof file.role === 'string' && Number.isSafeInteger(file.fan_in)
    && (file.fan_in as number) >= 0
  ), 'invalid commit topics file metadata')
}
