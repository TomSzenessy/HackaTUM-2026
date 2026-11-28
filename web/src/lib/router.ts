import { useEffect, useState } from 'react'
import type { Route, RouteName } from '../types'

const DEFAULT_REPO = 'artemis'
const routeNames: RouteName[] = ['overview', 'atlas', 'files', 'findings', 'finding', 'evolution']

function decodeId(encoded: string): string {
  try {
    return decodeURIComponent(encoded)
  } catch {
    return encoded
  }
}

export function parseRoute(hash = window.location.hash): Route {
  const [clean, query] = hash.replace(/^#\/?/, '').split(/\?(.*)/s, 2)
  const parts = clean.split('/')
  const repo = parts[0] || DEFAULT_REPO
  const section = parts[1] || 'atlas'
  const rest = parts.slice(2).join('/')

  if (section === 'case' && rest) {
    return { repo, name: 'finding', findingId: rest }
  }

  if (section === 'atlas') {
    const route: Route = { repo, name: 'atlas' }
    const params = new URLSearchParams(query)
    if (rest) route.moduleId = decodeId(rest)
    const fileId = params.get('file')
    const symbolId = params.get('symbol')
    const findingId = params.get('finding')
    const evidence = params.get('evidence')
    if (fileId) route.fileId = fileId
    if (symbolId && fileId) route.symbolId = symbolId
    if (findingId) route.findingId = findingId
    const view = params.get('view')
    if (view === 'files' || view === 'modules') route.atlasView = view
    if (findingId && evidence && /^\d+$/.test(evidence) && Number.isSafeInteger(Number(evidence))) {
      route.evidenceIndex = Number(evidence)
    }
    return route
  }

  if (section === 'files' && rest) {
    return { repo, name: 'files', fileId: decodeId(rest) }
  }

  const name = (routeNames.includes(section as RouteName) ? section : 'overview') as RouteName
  return { repo, name }
}

export function routeToHash(route: Route): string {
  if (route.name === 'finding' && route.findingId) {
    return `#/${route.repo}/case/${route.findingId}`
  }
  if (route.name === 'atlas') {
    const params = new URLSearchParams()
    if (route.fileId) params.set('file', route.fileId)
    if (route.fileId && route.symbolId) params.set('symbol', route.symbolId)
    if (route.findingId) params.set('finding', route.findingId)
    if (route.findingId && route.evidenceIndex !== undefined) {
      params.set('evidence', String(route.evidenceIndex))
    }
    if (route.atlasView) params.set('view', route.atlasView)
    const modulePath = route.moduleId ? `/${encodeURIComponent(route.moduleId)}` : ''
    return `#/${route.repo}/atlas${modulePath}${params.size ? `?${params}` : ''}`
  }
  if (route.name === 'files' && route.fileId) {
    return `#/${route.repo}/files/${encodeURIComponent(route.fileId)}`
  }
  return `#/${route.repo}/${route.name}`
}

export function useRoute(): {
  route: Route
  navigate: (next: Route, options?: { replace?: boolean }) => void
} {
  const [route, setRoute] = useState<Route>(() => parseRoute())

  useEffect(() => {
    const onChange = () => {
      setRoute(parseRoute())
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior })
    }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  useEffect(() => {
    if (!window.location.hash) {
      window.history.replaceState(null, '', routeToHash(route))
    }
  }, [route])

  const navigate = (next: Route, options?: { replace?: boolean }) => {
    const hash = routeToHash(next)
    if (hash === window.location.hash) {
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior })
      return
    }
    if (options?.replace) {
      window.history.replaceState(null, '', hash)
      setRoute(next)
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior })
    } else {
      window.location.hash = hash
    }
  }

  return { route, navigate }
}
