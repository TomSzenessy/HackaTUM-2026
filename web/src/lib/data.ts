import { useEffect, useState } from 'react'
import type { CommitTopicsExport, RepoBundle, RepoSummary } from '../types'
import { assertCommitTopics, assertReport, assertSnippets, assertSummaries } from './validate'

const bundleCache = new Map<string, RepoBundle>()
const inFlight = new Map<string, Promise<RepoBundle>>()

const base = import.meta.env.BASE_URL

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = `${base}${path.replace(/^\//, '')}`
  const response = signal ? await fetch(url, { signal }) : await fetch(url)
  if (!response.ok) {
    throw new Error(`Could not load ${path} (${response.status})`)
  }
  return (await response.json()) as T
}

export async function loadCommitTopics(
  slug: string,
  snapshot: string,
  signal: AbortSignal
): Promise<CommitTopicsExport> {
  const value = await fetchJson<unknown>(`data/${encodeURIComponent(slug)}/commit_topics.json`, signal)
  assertCommitTopics(value)
  if (!value.snapshot.startsWith(snapshot)) throw new Error('Commit topics are from a different snapshot')
  return value
}

export function useRepositories(): {
  repositories: RepoSummary[]
  loading: boolean
  error: string | null
} {
  const [repositories, setRepositories] = useState<RepoSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    fetchJson<RepoSummary[]>('data/repositories.json')
      .then((data) => {
        assertSummaries(data)
        if (!alive) return
        setRepositories(data)
        setLoading(false)
      })
      .catch((cause: Error) => {
        if (!alive) return
        setError(cause.message)
        setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])

  return { repositories, loading, error }
}

export async function loadBundle(slug: string): Promise<RepoBundle> {
  const cached = bundleCache.get(slug)
  if (cached) return cached

  const active = inFlight.get(slug)
  if (active) return active

  const request = Promise.all([
    fetchJson<RepoBundle['report']>(`data/${encodeURIComponent(slug)}/report.json`),
    fetchJson<RepoBundle['snippets']>(`data/${encodeURIComponent(slug)}/code_snippets.json`),
    fetchJson<RepoSummary[]>('data/repositories.json'),
  ])
    .then(([report, snippets, summaries]) => {
      assertReport(report)
      assertSnippets(snippets)
      assertSummaries(summaries)
      const summary = summaries.find((item) => item.slug === slug)
      if (!summary) throw new Error(`Unknown repository: ${slug}`)
      const bundle = { report, snippets, summary }
      bundleCache.set(slug, bundle)
      return bundle
    })
    .finally(() => {
      // A failed request must not be remembered, or a retry would replay the rejection.
      inFlight.delete(slug)
    })

  inFlight.set(slug, request)
  return request
}

/** Test hook: forget cached and in-flight bundles. */
export function resetBundleCache(): void {
  bundleCache.clear()
  inFlight.clear()
}

interface BundleState {
  slug: string
  bundle: RepoBundle | null
  error: string | null
}

/**
 * Loads the bundle for `slug`. Results are keyed by slug, so a slow response for an
 * earlier repo can never be shown for the current one, and a render that already has a
 * new slug never exposes the previous repo's bundle.
 */
export function useRepoBundle(
  slug: string,
  repositories: RepoSummary[],
  enabled: boolean
): {
  bundle: RepoBundle | null
  loading: boolean
  error: string | null
} {
  const [state, setState] = useState<BundleState | null>(null)

  useEffect(() => {
    if (!enabled || !repositories.length || bundleCache.has(slug)) return
    let alive = true
    loadBundle(slug)
      .then((bundle) => {
        if (alive) setState({ slug, bundle, error: null })
      })
      .catch((cause: Error) => {
        if (alive) setState({ slug, bundle: null, error: cause.message })
      })
    return () => {
      alive = false
    }
  }, [slug, repositories, enabled])

  const cached = bundleCache.get(slug) ?? null
  const current = state && state.slug === slug ? state : null
  const bundle = cached ?? current?.bundle ?? null
  const error = bundle ? null : (current?.error ?? null)

  // Warm the other two repositories after the first paint so switching is instant.
  useEffect(() => {
    if (!enabled) return
    const timer = window.setTimeout(() => {
      for (const repo of repositories) {
        if (repo.slug !== slug && !bundleCache.has(repo.slug)) {
          void loadBundle(repo.slug).catch(() => undefined)
        }
      }
    }, 1200)
    return () => window.clearTimeout(timer)
  }, [slug, repositories, enabled])

  return { bundle, loading: !bundle && !error, error }
}
