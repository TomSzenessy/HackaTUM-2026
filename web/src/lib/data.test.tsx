// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { RepoSummary } from '../types'
import { resetBundleCache, useRepoBundle, useSource } from './data'

const summary = (slug: string): RepoSummary =>
  ({ slug, name: `org/${slug}`, short_name: slug }) as unknown as RepoSummary
const repositories = [summary('slow'), summary('fast')]

type Resolver = (response: Response) => void
let pending: Map<string, Resolver>
let calls: string[]

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

beforeEach(() => {
  resetBundleCache()
  pending = new Map()
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      calls.push(url)
      if (url.endsWith('data/repositories.json')) return Promise.resolve(json(repositories))
      // Reports are held until the test releases them, so ordering is explicit.
      if (url.endsWith('report.json')) {
        return new Promise<Response>((resolve) => pending.set(url, resolve))
      }
      return Promise.resolve(json({}))
    })
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const reportUrl = (slug: string) => `/data/${slug}/report.json`
const validReport = (slug: string) => ({
  meta: { slug, name: slug },
  health_scores: { overall_score: 50 },
  graph: { modules: [], files: [], edges: [] },
  findings: [],
  snapshot_diff: {},
})
const release = (slug: string, body: unknown = validReport(slug), status = 200) =>
  act(async () => {
    pending.get(reportUrl(slug))!(json(body, status))
    await Promise.resolve()
  })

describe('useRepoBundle', () => {
  it('does not show a slow earlier response after switching repos', async () => {
    const { result, rerender } = renderHook(({ slug }) => useRepoBundle(slug, repositories, true), {
      initialProps: { slug: 'slow' },
    })
    await waitFor(() => expect(pending.has(reportUrl('slow'))).toBe(true))

    rerender({ slug: 'fast' })
    await waitFor(() => expect(pending.has(reportUrl('fast'))).toBe(true))
    expect(result.current.bundle).toBeNull()

    await release('fast')
    await waitFor(() => expect(result.current.bundle?.summary.slug).toBe('fast'))

    // The earlier, slower request finally answers: it must not replace the latest repo.
    await release('slow')
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20))
    })
    expect(result.current.bundle?.summary.slug).toBe('fast')
    expect(result.current.error).toBeNull()
  })

  it('never exposes the previous repo bundle for the new slug', async () => {
    const { result, rerender } = renderHook(({ slug }) => useRepoBundle(slug, repositories, true), {
      initialProps: { slug: 'slow' },
    })
    await waitFor(() => expect(pending.has(reportUrl('slow'))).toBe(true))
    await release('slow')
    await waitFor(() => expect(result.current.bundle?.summary.slug).toBe('slow'))

    rerender({ slug: 'fast' })
    // Same render pass as the slug change: no stale bundle, loading is reported.
    expect(result.current.bundle).toBeNull()
    expect(result.current.loading).toBe(true)
  })

  it('reports an error for malformed JSON and recovers on retry', async () => {
    const { result } = renderHook(() => useRepoBundle('slow', repositories, true))
    await waitFor(() => expect(pending.has(reportUrl('slow'))).toBe(true))
    await act(async () => {
      pending.get(reportUrl('slow'))!(new Response('{not json', { status: 200 }))
      await new Promise((resolve) => setTimeout(resolve, 20))
    })
    await waitFor(() => expect(result.current.error).toBeTruthy())
    expect(result.current.bundle).toBeNull()

    // A failed request is not cached: mounting again issues a new request.
    pending.clear()
    renderHook(() => useRepoBundle('slow', repositories, true))
    await waitFor(() => expect(pending.has(reportUrl('slow'))).toBe(true))
  })

  it('url-encodes the slug', async () => {
    renderHook(() => useRepoBundle('a b/c', repositories, true))
    await waitFor(() => expect(calls.some((url) => url.includes('a%20b%2Fc'))).toBe(true))
  })

  it('loads source only when selected and reuses it for another file in the same snapshot', async () => {
    const { result } = renderHook(() => useRepoBundle('slow', repositories, true))
    await waitFor(() => expect(pending.has(reportUrl('slow'))).toBe(true))
    await release('slow')
    await waitFor(() => expect(result.current.bundle).not.toBeNull())
    const bundle = result.current.bundle!
    const sourceUrl = '/data/slow/code_snippets.json'
    expect(calls).not.toContain(sourceUrl)

    const source = renderHook(({ file }) => useSource(bundle, file), {
      initialProps: { file: 'src/a.ts' },
    })
    await waitFor(() => expect(source.result.current.loading).toBe(false))
    source.rerender({ file: 'src/b.ts' })
    expect(calls.filter((url) => url === sourceUrl)).toHaveLength(1)
    expect(source.result.current.error).toBeNull()
  })
})
