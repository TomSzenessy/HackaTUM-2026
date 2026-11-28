/**
 * Client of the local analysis server (`python -m engine.serve`): which commits can be compared,
 * a compare job and its progress. Without the server (a static deployment) `serverAvailable`
 * is false and the page offers only the baseline that ships in the bundle.
 *
 * Endpoints (the Vite dev server proxies `/api` to 127.0.0.1:8765):
 *   GET  /api/health              -> { ok, repos[] }
 *   GET  /api/<slug>/commits      -> { current, commits[] }
 *   POST /api/<slug>/compare {base} -> { job, status, result? }
 *   GET  /api/jobs/<id>           -> { status, stage, elapsed_sec, result?, error? }
 */
import type { HealthScores, SnapshotDiff } from '../types'

export interface CommitInfo {
  sha: string
  date: string
  subject: string
  /** "baseline" for the snapshot the bundle compares against. */
  label?: string
}

export interface CommitList {
  current: { sha: string; date: string; subject: string }
  commits: CommitInfo[]
}

export interface CompareSide {
  sha: string
  date: string
  health_scores: HealthScores
}

/** Numbers of the comparison; the lists in `snapshot_diff` for cycles and violations are empty. */
export interface CompareCounts {
  new_cycles: number
  resolved_cycles: number
  new_violations: number
  resolved_violations: number
  loc_delta?: number
  churn_delta_pct?: number
  health_delta?: number
}

export interface CompareResult {
  base: CompareSide
  current: CompareSide
  snapshot_diff: SnapshotDiff
  counts?: CompareCounts
  /** The server re-analysed the current commit and checks it against the bundle. */
  current_check?: { bundle_overall: number; recomputed_overall: number; matches: boolean }
}

export type JobState = 'queued' | 'running' | 'done' | 'error'

export interface JobStatus {
  status: JobState
  stage?: string
  elapsed_sec?: number
  result?: CompareResult
  error?: string
}

export interface Progress {
  status: 'queued' | 'running'
  stage: string
  elapsed: number
}

type Fetch = typeof fetch

const API = '/api'

export class AnalysisError extends Error {}

async function json<T>(fetcher: Fetch, path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetcher(`${API}${path}`, init)
  } catch {
    throw new AnalysisError('The analysis server is not reachable.')
  }
  if (!response.ok) {
    let detail = ''
    try {
      const body = (await response.json()) as { error?: string; message?: string }
      detail = String(body.error ?? body.message ?? '')
    } catch { /* not JSON */ }
    throw new AnalysisError(detail || `The analysis server answered ${response.status}.`)
  }
  return (await response.json()) as T
}

/** Is the local server there, and does it serve this repository? Never throws. */
export async function serverAvailable(slug: string, fetcher: Fetch = fetch): Promise<boolean> {
  try {
    const health = await json<{ ok?: boolean; repos?: string[] }>(fetcher, '/health')
    return health.ok === true && (!health.repos || health.repos.includes(slug))
  } catch {
    return false
  }
}

export const fetchCommits = (slug: string, fetcher: Fetch = fetch) =>
  json<CommitList>(fetcher, `/${encodeURIComponent(slug)}/commits`)

export interface CompareStart { job: string; status: JobState; result?: CompareResult; error?: string }

export const startCompare = (slug: string, base: string, fetcher: Fetch = fetch) =>
  json<CompareStart>(fetcher, `/${encodeURIComponent(slug)}/compare`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ base }),
  })

export const fetchJob = (id: string, fetcher: Fetch = fetch) =>
  json<JobStatus>(fetcher, `/jobs/${encodeURIComponent(id)}`)

export interface CompareOptions {
  fetcher?: Fetch
  signal?: AbortSignal
  intervalMs?: number
  onProgress?: (progress: Progress) => void
  sleep?: (ms: number) => Promise<void>
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/**
 * Starts the comparison with `base` and polls until the job is done. A cached result comes back
 * from the first call. Rejects with `AnalysisError` when the job fails or the server goes away.
 */
export async function runCompare(slug: string, base: string, options: CompareOptions = {}): Promise<CompareResult> {
  const { fetcher = fetch, signal, intervalMs = 1000, onProgress, sleep = wait } = options
  const started = await startCompare(slug, base, fetcher)
  if (started.status === 'done' && started.result) return started.result
  if (started.status === 'error') throw new AnalysisError(started.error || 'The comparison failed.')
  for (;;) {
    if (signal?.aborted) throw new DOMException('Comparison cancelled', 'AbortError')
    const job = await fetchJob(started.job, fetcher)
    if (job.status === 'done') {
      if (!job.result) throw new AnalysisError('The comparison finished without a result.')
      return job.result
    }
    if (job.status === 'error') throw new AnalysisError(job.error || 'The comparison failed.')
    onProgress?.({ status: job.status, stage: job.stage ?? (job.status === 'queued' ? 'Waiting' : 'Analysing'), elapsed: job.elapsed_sec ?? 0 })
    await sleep(intervalMs)
  }
}

/** "1:12" for 72 seconds. */
export function formatElapsed(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds))
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

const METRICS = ['overall_score', 'coupling_score', 'cohesion_score', 'modularity_score', 'evolutionary_stability'] as const

/** Health scores of the server with the deltas the web type expects (0 when the server sent none). */
export function withDeltas(scores: Partial<HealthScores> & Pick<HealthScores, 'overall_score'>, previous?: HealthScores): HealthScores {
  const filled = { ...scores } as HealthScores
  const deltas = { ...(scores.deltas ?? {}) } as HealthScores['deltas']
  for (const metric of METRICS) {
    filled[metric] = scores[metric] ?? 0
    deltas[metric] = deltas[metric] ?? (previous ? filled[metric] - previous[metric] : 0)
  }
  filled.deltas = deltas
  return filled
}
