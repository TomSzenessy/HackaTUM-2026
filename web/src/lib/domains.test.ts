import { describe, expect, it } from 'vitest'
import type { Finding, GraphEdge, GraphFile, GraphModule, Layer } from '../types'
import {
  buildOverview, counterpartLinks, crossDomainLinks, domainSentence, findingsByModule, zoneFlows,
} from './domains'

const mod = (id: string, layer: Layer, loc = 100, name = id.split(':')[1]): GraphModule => ({
  id, name, full_name: id, layer, loc, file_count: 1, fan_in: 0, fan_out: 0,
  avg_churn: 0, health_score: 60, has_archunit_rule: false,
})
const edge = (source: string, target: string, over: Partial<GraphEdge> = {}): GraphEdge => ({
  id: `e:${source}>${target}:${over.edge_type ?? 'import'}`, source_id: source, target_id: target, weight: 1,
  edge_type: 'import', is_cycle: false, is_layer_violation: false, is_intended_mismatch: false, ...over,
})
const finding = (id: string, rank: number, nodes: string[]): Finding => ({
  id, rank, title: id, category: 'cycle', severity: 'high', impact_score: 50, deterministic_facts: [],
  diagnosis: '', actionable_fix: '', affected_node_ids: nodes, affected_edge_ids: [], evidence_refs: [],
})

const modules = [
  mod('web:account', 'frontend', 6300), mod('web:programming', 'frontend', 26300), mod('web:admin', 'frontend', 14100),
  mod('other:frontend', 'frontend', 128000, '+31 smaller'),
  mod('java:account', 'service', 16700), mod('java:programming', 'service', 36300), mod('java:hyperion', 'service', 52200),
  mod('other:service', 'service', 40700, '+9 smaller'),
  mod('java:api', 'controller', 155), mod('java:exercise', 'repository', 29000, 'exercise'), mod('web:exercise', 'frontend', 27000, 'exercise'),
]
const files: GraphFile[] = []
const edges = [
  edge('web:programming', 'java:programming', { edge_type: 'http_call', weight: 214 }),
  edge('web:programming', 'java:programming', { weight: 3 }),
  edge('web:account', 'java:account', { edge_type: 'http_call', weight: 51 }),
  edge('java:programming', 'java:hyperion', { weight: 40 }),
  edge('web:admin', 'java:hyperion', { edge_type: 'http_call', weight: 7 }),
]
const findings = [finding('f1', 1, ['java:programming', 'web:programming']), finding('f2', 2, ['java:programming'])]
const base = { modules, files, findings, expanded: ['frontend', 'service', 'controller'] as Layer[], group: 'domain' as const, findingsOnly: false }

describe('buildOverview', () => {
  it('aligns names present in two open zones as shared domains and keeps the rest per zone', () => {
    const overview = buildOverview(base)
    expect(overview.sharedNames).toEqual(['account', 'programming'])
    const [frontend, service, controller, data] = overview.columns
    expect(frontend.layer).toBe('frontend')
    expect(frontend.shared.map((m) => m.id)).toEqual(['web:account', 'web:programming'])
    expect(service.shared.map((m) => m.id)).toEqual(['java:account', 'java:programming'])
    expect(frontend.rest.map((m) => m.name)).toEqual(['admin', 'exercise'])
    expect(service.rest.map((m) => m.name)).toEqual(['hyperion'])
    expect(frontend.tail.map((m) => m.name)).toEqual(['+31 smaller'])
    expect(controller.rest.map((m) => m.name)).toEqual(['api'])
    expect([data.layer, data.expanded]).toEqual(['repository', false])
  })

  it('counts a name shared only once its second zone is open', () => {
    const open = buildOverview({ ...base, expanded: [...base.expanded, 'repository'] })
    expect(open.sharedNames).toContain('exercise')
  })

  it('reports modules, LOC and findings per column', () => {
    const [frontend, service] = buildOverview(base).columns
    expect([frontend.moduleCount, frontend.loc, frontend.findings]).toEqual([5, 6300 + 26300 + 14100 + 128000 + 27000, 1])
    expect(service.findings).toBe(2)
  })

  it('lists plain LOC-sorted columns without alignment when grouping by zone or when nothing is shared', () => {
    const byZone = buildOverview({ ...base, group: 'zone' })
    expect(byZone.grouped).toBe(false)
    expect(byZone.columns[1].rest.map((m) => m.name)).toEqual(['hyperion', 'programming', 'account'])
    const none = buildOverview({ ...base, modules: modules.filter((m) => m.layer !== 'service') })
    expect(none.sharedNames).toEqual([])
    expect(none.columns[0].rest.map((m) => m.name)).toEqual(['exercise', 'programming', 'admin', 'account'])
  })

  it('keeps only flagged modules (and shared rows with a flagged side) under "findings only"', () => {
    const only = buildOverview({ ...base, findingsOnly: true })
    expect(only.sharedNames).toEqual(['programming'])
    expect(only.columns[0].rest).toEqual([])
    expect(only.columns[1].shared.map((m) => m.name)).toEqual(['programming'])
  })
})

describe('findingsByModule', () => {
  it('assigns a finding to every module its nodes belong to', () => {
    const map = findingsByModule(findings, files, modules)
    expect(map.get('java:programming')?.map((f) => f.id)).toEqual(['f1', 'f2'])
    expect(map.get('web:programming')?.map((f) => f.id)).toEqual(['f1'])
    expect(map.has('web:admin')).toBe(false)
  })
})

describe('counterpart and cross-domain links', () => {
  const pair = modules.filter((m) => m.name === 'programming')

  it('joins counterparts with one link, HTTP before imports, in the dominant direction', () => {
    const [link] = counterpartLinks(pair, edges)
    expect([link.source.id, link.target.id, link.http, link.imports]).toEqual(['web:programming', 'java:programming', 214, 3])
    expect(counterpartLinks([modules[0], modules[1]], edges)).toEqual([])
  })

  it('lists neighbours of other domains with the direction of the traffic', () => {
    const cross = crossDomainLinks('programming', modules, edges)
    expect(cross.map((c) => [c.module.id, c.out, c.in])).toEqual([['java:hyperion', 40, 0]])
  })

  it('draws the strongest zone pairs only', () => {
    const flows = zoneFlows(modules, [...edges, edge('java:hyperion', 'java:api', { weight: 5 })], 2)
    expect(flows).toHaveLength(2)
    expect(flows[0]).toMatchObject({ source: 'frontend', target: 'service', http: 214 + 51 + 7 })
  })
})

describe('domainSentence', () => {
  const pair = modules.filter((m) => m.name === 'programming')
  it('is generated from the links', () => {
    const links = counterpartLinks(pair, edges)
    expect(domainSentence(pair, links, [])).toBe(
      'Present in 2 zones. Data flows from the frontend module into its business logic counterpart over HTTP.',
    )
    expect(domainSentence(pair, [], [])).toBe('Present in 2 zones. No direct link between the counterparts.')
  })

  it('describes a domain that lives in one zone', () => {
    const admin = [modules[2]]
    const cross = crossDomainLinks('admin', modules, edges)
    expect(domainSentence(admin, [], cross)).toBe('Only in the frontend zone. 0 modules depend on it; it depends on 1 module.')
    expect(domainSentence(admin, [], [])).toBe('Only in the frontend zone. No links to other modules.')
  })
})
