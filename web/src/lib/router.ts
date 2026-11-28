import { useEffect, useState } from 'react'
import type { Route, RouteName } from '../types'

const DEFAULT_REPO = 'artemis'
const routeNames: RouteName[] = ['overview', 'atlas', 'findings', 'finding', 'evolution']

export function parseRoute(hash = window.location.hash): Route {
  const clean = hash.replace(/^#\/?/, '')
  const [repo = DEFAULT_REPO, section = 'overview', identifier] = clean.split('/')

  if (section === 'case' && identifier) {
    return { repo, name: 'finding', findingId: identifier }
  }

  if (section === 'atlas' && identifier) {
    return { repo, name: 'atlas', moduleId: identifier }
  }

  const name = (routeNames.includes(section as RouteName) ? section : 'overview') as RouteName
  return { repo, name }
}

export function routeToHash(route: Route): string {
  if (route.name === 'finding' && route.findingId) {
    return `#/${route.repo}/case/${route.findingId}`
  }
  if (route.name === 'atlas' && route.moduleId) {
    return `#/${route.repo}/atlas/${route.moduleId}`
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
