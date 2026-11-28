import { describe, expect, it } from 'vitest'
import { parseRoute, routeToHash } from './router'

describe('router', () => {
  it('defaults to the first repo atlas', () => {
    expect(parseRoute('')).toEqual({ repo: 'artemis', name: 'atlas' })
    expect(parseRoute('#/keycloak')).toEqual({ repo: 'keycloak', name: 'atlas' })
  })

  it('parses the main views', () => {
    for (const name of ['atlas', 'findings', 'evolution'] as const) {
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

  it('sends unknown sections and the removed overview page to the Atlas', () => {
    expect(parseRoute('#/artemis/nonsense')).toEqual({ repo: 'artemis', name: 'atlas' })
    expect(parseRoute('#/calcom/overview')).toEqual({ repo: 'calcom', name: 'atlas' })
  })

  it('round-trips open zones in canonical order and drops unknown ones', () => {
    const route = parseRoute('#/artemis/atlas?zones=service,bogus,frontend,frontend')
    expect(route).toEqual({ repo: 'artemis', name: 'atlas', zones: ['frontend', 'service'] })
    expect(routeToHash(route)).toBe('#/artemis/atlas?zones=frontend%2Cservice')
    expect(parseRoute('#/artemis/atlas?zones=')).toEqual({ repo: 'artemis', name: 'atlas' })
  })

  it('keeps the cluster only together with a module', () => {
    const route = { repo: 'artemis', name: 'atlas', moduleId: 'java:core', cluster: 'domain/model', zones: ['repository'] } as const
    expect(parseRoute(routeToHash(route))).toEqual(route)
    expect(parseRoute('#/artemis/atlas?cluster=x')).toEqual({ repo: 'artemis', name: 'atlas' })
  })

  it('round-trips exact file, symbol and finding references through an Atlas URL', () => {
    const route = {
      repo: 'artemis',
      name: 'atlas',
      moduleId: 'java:core/account',
      fileId: 'accounts/Find+Update #1?.tsx',
      symbolId: 'method:12:15:foo & bar',
      cluster: 'domain',
      zones: ['controller', 'service'],
      findingId: 'finding/1',
      evidenceIndex: 2,
    } as const
    expect(parseRoute(routeToHash(route))).toEqual(route)
    expect(parseRoute('#/artemis/atlas/a%?evidence=bad')).toEqual({
      repo: 'artemis', name: 'atlas', moduleId: 'a%',
    })
  })
})
