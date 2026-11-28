import { useEffect, useRef, useState } from 'react'
import type { RepoBundle, RepoSummary } from '../types'

const bundleCache = new Map<string, RepoBundle>()
const inFlight = new Map<string, Promise<RepoBundle>>()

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
    fetchJson<RepoBundle['report']>(`data/${slug}/report.json`),
    fetchJson<RepoBundle['snippets']>(`data/${slug}/code_snippets.json`),
    fetchJson<RepoSummary[]>('data/repositories.json'),
  ]).then(([report, snippets, summaries]) => {
    const summary = summaries.find((item) => item.slug === slug)
    if (!summary) throw new Error(`Unknown repository: ${slug}`)
    const bundle = { report, snippets, summary }
    bundleCache.set(slug, bundle)
    inFlight.delete(slug)
    return bundle
  })

  inFlight.set(slug, request)
  return request
}

export function useRepoBundle(
  slug: string,
  repositories: RepoSummary[],
  enabled: boolean
): {
  bundle: RepoBundle | null
  loading: boolean
  error: string | null
} {
  const [bundle, setBundle] = useState<RepoBundle | null>(() => bundleCache.get(slug) ?? null)
  const [loading, setLoading] = useState(!bundleCache.has(slug))
  const [error, setError] = useState<string | null>(null)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    if (!enabled || !repositories.length) return
    const cached = bundleCache.get(slug)
    if (cached) {
      setBundle(cached)
      setLoading(false)
      setError(null)
      return
    }

    let alive = true
    setLoading(true)
    setBundle(null)
    loadBundle(slug)
      .then((next) => {
        if (!alive) return
        setBundle(next)
        setLoading(false)
        setError(null)
      })
      .catch((cause: Error) => {
        if (!alive) return
        setError(cause.message)
        setLoading(false)
      })

    return () => {
      alive = false
    }
  }, [slug, repositories, enabled])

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

  return { bundle, loading, error }
}
