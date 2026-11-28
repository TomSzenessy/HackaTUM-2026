import { useEffect, useState } from 'react'
import type { CodeSnippets, RepoBundle, RepoSummary } from '../types'
import { assertReport, assertSnippets, assertSummaries } from './validate'

const bundleCache = new Map<string, RepoBundle>()
const inFlight = new Map<string, Promise<RepoBundle>>()
const sourceCache = new Map<string, CodeSnippets>()
const sourceRequests = new Map<string, Promise<CodeSnippets>>()
const emptySnippets: CodeSnippets = {}

const base = import.meta.env.BASE_URL

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(`${base}${path.replace(/^\//, '')}`)
  if (!response.ok) {
    throw new Error(`Could not load ${path} (${response.status})`)
  }
  return (await response.json()) as T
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
    fetchJson<RepoSummary[]>('data/repositories.json'),
  ])
    .then(([report, summaries]) => {
      assertReport(report)
      assertSummaries(summaries)
      const summary = summaries.find((item) => item.slug === slug)
      if (!summary) throw new Error(`Unknown repository: ${slug}`)
      const bundle = { report, snippets: emptySnippets, summary }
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
  sourceCache.clear()
  sourceRequests.clear()
}

function loadSource(slug: string) {
  const active = sourceRequests.get(slug)
  if (active) return active
  const request = fetchJson<CodeSnippets>(`data/${encodeURIComponent(slug)}/code_snippets.json`)
    .then((snippets) => {
      assertSnippets(snippets)
      sourceCache.set(slug, snippets)
      return snippets
    })
    .finally(() => sourceRequests.delete(slug))
  sourceRequests.set(slug, request)
  return request
}

/** Fetch source only when an inspector needs it. Keep graph and findings usable if it fails. */
export function useSource(bundle: RepoBundle, filePath?: string) {
  const slug = bundle.summary.slug
  const provided = filePath !== undefined && Object.hasOwn(bundle.snippets, filePath)
  const enabled = Boolean(filePath) && !provided
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ slug: string; error: string | null }>()
  const cached = sourceCache.get(slug)
  const error = enabled && !cached && result?.slug === slug ? result.error : null

  useEffect(() => {
    if (!enabled || sourceCache.has(slug)) return
    let alive = true
    loadSource(slug).then(
      () => { if (alive) setResult({ slug, error: null }) },
      (cause: Error) => { if (alive) setResult({ slug, error: cause.message }) },
    )
    return () => { alive = false }
  }, [slug, enabled, attempt])

  return {
    snippets: provided ? bundle.snippets : cached ?? bundle.snippets,
    loading: enabled && !cached && !error,
    error,
    retry: () => {
      setResult(undefined)
      setAttempt((value) => value + 1)
    },
  }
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
