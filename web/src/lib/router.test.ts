import { describe, expect, it } from 'vitest'
import { parseRoute, routeToHash, sameAtlasLevel } from './router'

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

  it('round-trips the Layers parameters and ignores invalid ones', () => {
    const route = {
      repo: 'artemis', name: 'atlas', layout: 'layers', group: 'zone', findingsOnly: true,
      domain: 'programming', links: true, cols: ['frontend', 'repository'],
    } as const
    const hash = routeToHash(route)
    expect(hash).toBe('#/artemis/atlas?layout=layers&group=zone&findings=1&domain=programming&links=1&cols=frontend%2Crepository')
    expect(parseRoute(hash)).toEqual(route)
    expect(parseRoute('#/artemis/atlas?layout=bogus&group=nope&findings=0&links=1&cols=x')).toEqual({ repo: 'artemis', name: 'atlas' })
  })

  it('keeps links only together with a domain and defaults to no layout', () => {
    expect(parseRoute('#/artemis/atlas?links=1')).toEqual({ repo: 'artemis', name: 'atlas' })
    expect(parseRoute('#/artemis/atlas?layout=graph&zones=service')).toEqual({ repo: 'artemis', name: 'atlas', layout: 'graph', zones: ['service'] })
    expect(routeToHash({ repo: 'artemis', name: 'atlas', links: true })).toBe('#/artemis/atlas')
  })

  it('carries the Evolution comparison commit and rejects anything that is not a sha', () => {
    expect(parseRoute('#/calcom/evolution?base=AB12cd34')).toEqual({ repo: 'calcom', name: 'evolution', base: 'ab12cd34' })
    expect(routeToHash({ repo: 'calcom', name: 'evolution', base: 'ab12cd34' })).toBe('#/calcom/evolution?base=ab12cd34')
    expect(routeToHash({ repo: 'calcom', name: 'evolution' })).toBe('#/calcom/evolution')
    expect(parseRoute('#/calcom/evolution?base=main;rm')).toEqual({ repo: 'calcom', name: 'evolution' })
  })

  it('keeps the scroll position only when a Layers control changes', () => {
    const base = { repo: 'artemis', name: 'atlas' } as const
    expect(sameAtlasLevel(base, { ...base, domain: 'core' })).toBe(true)
    expect(sameAtlasLevel(base, { ...base, group: 'zone', findingsOnly: true })).toBe(true)
    expect(sameAtlasLevel(base, { ...base, moduleId: 'java:core' })).toBe(false)
    expect(sameAtlasLevel(base, { ...base, layout: 'graph' })).toBe(false)
    expect(sameAtlasLevel(base, { repo: 'calcom', name: 'atlas' })).toBe(false)
    expect(sameAtlasLevel(base, { repo: 'artemis', name: 'findings' })).toBe(false)
  })
})
