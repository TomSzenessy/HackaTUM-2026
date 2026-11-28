import { describe, expect, it } from 'vitest'
import type { FileSymbol, GraphFile, GraphModule } from '../types'
import { buildZones, clusterFiles, effectiveOpenZones, symbolTree, toggleZone } from './atlas'

const file = (path: string): GraphFile => ({
  id: path, path, module_id: 'm', loc: 10, lcom: 0, fan_in: 0, fan_out: 0, churn: 0,
  hotspot_score: 0, has_test_file: false, language: 'java',
})
const mod = (id: string, layer: GraphModule['layer']): GraphModule => ({
  id, name: id, full_name: id, layer, loc: 100, file_count: 1, fan_in: 0, fan_out: 0,
  avg_churn: 0, health_score: 50, has_archunit_rule: false,
})

describe('zones', () => {
  const modules = [mod('a', 'service'), mod('b', 'frontend'), mod('c', 'service')]
  it('lists populated zones in flow order and hides empty ones', () => {
    const zones = buildZones(modules)
    expect(zones.map((z) => [z.layer, z.modules.length])).toEqual([['frontend', 1], ['service', 2]])
  })
  it('opens the zone of the inspected module and toggles in canonical order', () => {
    const zones = buildZones(modules)
    expect(effectiveOpenZones(['frontend'], modules[0], zones)).toEqual(['frontend', 'service'])
    expect(effectiveOpenZones(['data' as never, 'controller'], undefined, zones)).toEqual([])
    expect(toggleZone(['service'], 'frontend')).toEqual(['frontend', 'service'])
    expect(toggleZone(['frontend', 'service'], 'frontend')).toEqual(['service'])
  })
})

describe('clusterFiles', () => {
  it('groups by the first directory below the shared prefix', () => {
    const clusters = clusterFiles([
      file('src/main/java/x/account/domain/User.java'),
      file('src/main/java/x/account/domain/Role.java'),
      file('src/main/java/x/account/web/UserResource.java'),
      file('src/main/java/x/account/AccountConfig.java'),
    ])
    expect(clusters.map((c) => [c.id, c.files.length])).toEqual([['.', 1], ['domain', 2], ['web', 1]])
  })
  it('descends when everything shares one sub-directory', () => {
    const clusters = clusterFiles([
      file('a/b/only/one/A.ts'), file('a/b/only/one/B.ts'), file('a/b/only/two/C.ts'),
    ])
    expect(clusters.map((c) => c.id)).toEqual(['one', 'two'])
  })
  it('returns a single cluster for flat modules and none for empty ones', () => {
    expect(clusterFiles([file('x/A.ts'), file('x/B.ts')]).map((c) => c.id)).toEqual(['.'])
    expect(clusterFiles([])).toEqual([])
  })
})

describe('symbolTree', () => {
  const sym = (name: string, kind: FileSymbol['kind'], s: number, e: number): FileSymbol =>
    ({ name, kind, start_line: s, end_line: e, loc: e - s + 1 })
  it('nests methods in their class, in code order, and keeps free functions at the top', () => {
    const tree = symbolTree([
      sym('Box.open', 'method', 12, 15), sym('Box', 'class', 10, 30), sym('Box.close', 'method', 20, 25),
      sym('helper', 'method', 40, 50), sym('Box.open', 'method', 12, 15),
    ])
    expect(tree.map((n) => n.label)).toEqual(['Box', 'helper'])
    expect(tree[0].children.map((n) => n.label)).toEqual(['open', 'close'])
  })
  it('returns nothing without symbol data', () => {
    expect(symbolTree(undefined)).toEqual([])
  })
})
