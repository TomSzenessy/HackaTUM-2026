import { describe, expect, it, vi } from 'vitest'
import type { HealthScores, SnapshotDiff } from '../types'
import {
  AnalysisError, fetchCommits, formatElapsed, runCompare, serverAvailable, withDeltas, type CompareResult,
} from './analysis'

const scores = (overall: number): HealthScores => ({
  overall_score: overall, coupling_score: 50, cohesion_score: 60, modularity_score: 70, evolutionary_stability: 80,
  deltas: { overall_score: 0, coupling_score: 0, cohesion_score: 0, modularity_score: 0, evolutionary_stability: 0 },
})
const diff = { classification: 'mixed', new_cycles: [], resolved_cycles: [], emerging_hotspots: [], new_layer_violations: [], healthy_refactors: [] } as unknown as SnapshotDiff
const result: CompareResult = {
  base: { sha: 'aaaa111', date: '2025-03-01', health_scores: scores(60) },
  current: { sha: 'bbbb222', date: '2026-11-28', health_scores: scores(66) },
  snapshot_diff: diff,
}
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** A scripted fetch: each call pops the next answer for its "METHOD /path". */
function server(script: Record<string, unknown[]>) {
  const calls: string[] = []
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`
    calls.push(key)
    const next = script[key]?.shift()
    if (next === undefined) return reply({ error: `unexpected ${key}` }, 404)
    return next instanceof Response ? next : reply(next)
  }) as unknown as typeof fetch
  return { fetcher, calls }
}

describe('serverAvailable', () => {
  it('is false when the server is not reachable (static deployment) or answers with a page', async () => {
    const offline = vi.fn(async () => { throw new TypeError('Failed to fetch') }) as unknown as typeof fetch
    expect(await serverAvailable('artemis', offline)).toBe(false)
    const html = vi.fn(async () => new Response('<!doctype html>', { status: 200 })) as unknown as typeof fetch
    expect(await serverAvailable('artemis', html)).toBe(false)
  })

  it('is true when the server is healthy and serves the repository', async () => {
    const { fetcher } = server({ 'GET /api/health': [{ ok: true, repos: ['artemis'] }, { ok: true, repos: ['calcom'] }] })
    expect(await serverAvailable('artemis', fetcher)).toBe(true)
    expect(await serverAvailable('artemis', fetcher)).toBe(false)
  })
})

describe('fetchCommits', () => {
  it('reads the commit list of a repository', async () => {
    const list = { current: { sha: 'bbbb222', date: '2026-11-28', subject: 'now' }, commits: [{ sha: 'aaaa111', date: '2025-03-01', subject: 'then', label: 'baseline' }] }
    const { fetcher, calls } = server({ 'GET /api/artemis/commits': [list] })
    expect(await fetchCommits('artemis', fetcher)).toEqual(list)
    expect(calls).toEqual(['GET /api/artemis/commits'])
  })

  it('turns a server error into a readable message', async () => {
    const { fetcher } = server({ 'GET /api/artemis/commits': [reply({ error: 'repository not served' }, 404)] })
    await expect(fetchCommits('artemis', fetcher)).rejects.toThrow('repository not served')
  })
})

describe('runCompare', () => {
  const noWait = { intervalMs: 0, sleep: async () => undefined }

  it('returns a cached result from the first answer without polling', async () => {
    const { fetcher, calls } = server({ 'POST /api/artemis/compare': [{ job: 'j1', status: 'done', result }] })
    expect(await runCompare('artemis', 'aaaa111', { ...noWait, fetcher })).toEqual(result)
    expect(calls).toEqual(['POST /api/artemis/compare'])
  })

  it('polls queued, running, done and reports each stage with its elapsed time', async () => {
    const { fetcher, calls } = server({
      'POST /api/artemis/compare': [{ job: 'j1', status: 'queued' }],
      'GET /api/jobs/j1': [
        { status: 'queued', stage: 'Waiting', elapsed_sec: 0 },
        { status: 'running', stage: 'Checking out', elapsed_sec: 3 },
        { status: 'running', stage: 'Analysing', elapsed_sec: 72 },
        { status: 'done', stage: 'Done', elapsed_sec: 80, result },
      ],
    })
    const progress: Array<[string, string, number]> = []
    const outcome = await runCompare('artemis', 'aaaa111', { ...noWait, fetcher, onProgress: (p) => progress.push([p.status, p.stage, p.elapsed]) })
    expect(outcome).toEqual(result)
    expect(progress).toEqual([['queued', 'Waiting', 0], ['running', 'Checking out', 3], ['running', 'Analysing', 72]])
    expect(calls.filter((c) => c.startsWith('GET /api/jobs/j1'))).toHaveLength(4)
  })

  it('sends only the chosen commit to the server', async () => {
    const { fetcher } = server({ 'POST /api/artemis/compare': [{ job: 'j1', status: 'done', result }] })
    await runCompare('artemis', 'aaaa111', { ...noWait, fetcher })
    const [, init] = (fetcher as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls[0]
    expect(JSON.parse(String(init.body))).toEqual({ base: 'aaaa111' })
  })

  it('fails with the job error', async () => {
    const { fetcher } = server({
      'POST /api/artemis/compare': [{ job: 'j2', status: 'queued' }],
      'GET /api/jobs/j2': [{ status: 'running', stage: 'Analysing', elapsed_sec: 1 }, { status: 'error', error: 'git checkout failed' }],
    })
    await expect(runCompare('artemis', 'aaaa111', { ...noWait, fetcher })).rejects.toThrow(new AnalysisError('git checkout failed'))
  })

  it('fails when the server disappears mid-job and when it is offline from the start', async () => {
    let calls = 0
    const dropped = vi.fn(async (input: RequestInfo | URL) => {
      calls += 1
      if (String(input).includes('/compare')) return reply({ job: 'j3', status: 'queued' })
      throw new TypeError('Failed to fetch')
    }) as unknown as typeof fetch
    await expect(runCompare('artemis', 'aaaa111', { ...noWait, fetcher: dropped })).rejects.toThrow('not reachable')
    expect(calls).toBe(2)
    const offline = vi.fn(async () => { throw new TypeError('Failed to fetch') }) as unknown as typeof fetch
    await expect(runCompare('artemis', 'aaaa111', { ...noWait, fetcher: offline })).rejects.toBeInstanceOf(AnalysisError)
  })

  it('stops polling when cancelled', async () => {
    const { fetcher } = server({ 'POST /api/artemis/compare': [{ job: 'j4', status: 'queued' }] })
    const controller = new AbortController()
    controller.abort()
    await expect(runCompare('artemis', 'aaaa111', { ...noWait, fetcher, signal: controller.signal })).rejects.toMatchObject({ name: 'AbortError' })
  })
})

describe('formatElapsed and withDeltas', () => {
  it('formats minutes and seconds', () => {
    expect(formatElapsed(72)).toBe('1:12')
    expect(formatElapsed(5.9)).toBe('0:05')
    expect(formatElapsed(-3)).toBe('0:00')
  })

  it('fills missing deltas from the previous side', () => {
    const { deltas: _deltas, ...bare } = scores(66)
    const filled = withDeltas(bare as HealthScores, scores(60))
    expect(filled.deltas.overall_score).toBe(6)
    expect(withDeltas(bare as HealthScores).deltas.overall_score).toBe(0)
  })
})
