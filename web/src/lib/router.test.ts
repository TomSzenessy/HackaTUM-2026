import { describe, expect, it } from 'vitest'
import { parseRoute, routeToHash } from './router'

describe('router', () => {
  it('defaults to the first repo overview', () => {
    expect(parseRoute('')).toEqual({ repo: 'artemis', name: 'overview' })
    expect(parseRoute('#/keycloak')).toEqual({ repo: 'keycloak', name: 'overview' })
  })

  it('parses the main views', () => {
    for (const name of ['overview', 'atlas', 'findings', 'evolution'] as const) {
      expect(parseRoute(`#/calcom/${name}`)).toEqual({ repo: 'calcom', name })
    }
  })

  it('parses a case id and round-trips it', () => {
    const route = parseRoute('#/artemis/case/art-cycle-1')
    expect(route).toEqual({ repo: 'artemis', name: 'finding', findingId: 'art-cycle-1' })
    expect(routeToHash(route)).toBe('#/artemis/case/art-cycle-1')
  })

  it('encodes module ids in the atlas route', () => {
    const hash = routeToHash({ repo: 'artemis', name: 'atlas', moduleId: 'java:a/b' })
    expect(hash).toBe('#/artemis/atlas/java%3Aa%2Fb')
    expect(parseRoute(hash)).toEqual({ repo: 'artemis', name: 'atlas', moduleId: 'java:a/b' })
  })

  it('falls back to overview for unknown sections', () => {
    expect(parseRoute('#/artemis/nonsense')).toEqual({ repo: 'artemis', name: 'overview' })
  })
})
