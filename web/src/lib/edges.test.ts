import { describe, expect, it } from 'vitest'
import type { GraphEdge } from '../types'
import type { Layer } from '../types'
import { aggregateEdges, edgeLabel, edgeTone, labelWidth, routeEdges, spreadLabels, zoneEndpoint, zoneMapEndpoint } from './edges'

function edge(source: string, target: string, over: Partial<GraphEdge> = {}): GraphEdge {
  return {
    id: `mod:${source}->${target}`, source_id: source, target_id: target, weight: 1,
    edge_type: 'import', is_cycle: false, is_layer_violation: false, is_intended_mismatch: false, ...over,
  }
}

const zoneOf: Record<string, string> = { ui1: 'frontend', ui2: 'frontend', api: 'controller', svc: 'service' }
const endpointFor = (open: string[]) => (id: string) => {
  const zone = zoneOf[id]
  if (!zone) return null
  return open.includes(zone) ? id : zoneEndpoint(zone)
}

const graph: GraphEdge[] = [
  edge('ui1', 'api', { weight: 3 }),
  edge('ui2', 'api', { weight: 5 }),
  edge('ui1', 'ui2', { weight: 2 }),
  edge('api', 'svc', { weight: 4, is_cycle: true }),
  edge('ui1', 'api', { id: 'http:ui1->api', weight: 214, edge_type: 'http_call' }),
  edge('svc', 'api', { id: 'cochange:x', weight: 9, edge_type: 'co_change_hidden' }),
]

describe('aggregateEdges', () => {
  it('folds module edges onto zone cards, keeping imports and HTTP calls apart', () => {
    const flows = aggregateEdges(graph, endpointFor([]))
    expect(flows.map((f) => [f.source, f.target, f.tone, f.weight]).sort()).toEqual([
      ['zone:controller', 'zone:service', 'neutral', 4],
      ['zone:frontend', 'zone:controller', 'http', 214],
      ['zone:frontend', 'zone:controller', 'neutral', 8],
    ].sort())
    expect(flows.find((f) => f.tone === 'neutral' && f.source === 'zone:frontend')?.members).toHaveLength(2)
  })

  it('drops the edge inside a collapsed zone and shows it once the zone is open', () => {
    expect(aggregateEdges(graph, endpointFor([])).some((f) => f.members.includes('mod:ui1->ui2'))).toBe(false)
    const open = aggregateEdges(graph, endpointFor(['frontend']))
    expect(open.find((f) => f.source === 'ui1' && f.target === 'ui2')?.weight).toBe(2)
    expect(open.find((f) => f.source === 'ui1' && f.target === 'zone:controller')?.weight).toBe(3)
    expect(open.find((f) => f.source === 'ui2' && f.target === 'zone:controller')?.weight).toBe(5)
  })

  it('keeps cycle styling only between two modules', () => {
    const closed = aggregateEdges(graph, endpointFor([]))
    expect(closed.find((f) => f.target === 'zone:service')?.tone).toBe('neutral')
    const both = aggregateEdges(graph, endpointFor(['controller', 'service']))
    expect(both.find((f) => f.source === 'api' && f.target === 'svc')?.tone).toBe('cycle')
  })

  it('leaves out nodes that are not part of the level and co-change by default', () => {
    expect(aggregateEdges([edge('ui1', 'elsewhere')], endpointFor([]))).toEqual([])
    expect(aggregateEdges(graph, endpointFor([])).some((f) => f.tone === 'cochange')).toBe(false)
    expect(aggregateEdges(graph, endpointFor([]), { includeCoChange: true }).some((f) => f.tone === 'cochange')).toBe(true)
  })

  it('labels HTTP arrows with call counts', () => {
    expect(edgeLabel({ tone: 'http', weight: 214 })).toBe('HTTP · 214 calls')
    expect(edgeLabel({ tone: 'http', weight: 1 })).toBe('HTTP · 1 call')
    expect(edgeLabel({ tone: 'neutral', weight: 8 })).toBe('8 imports')
  })

  it('never lets http_call edges carry cycle or layer styling', () => {
    expect(edgeTone(edge('a', 'b', { edge_type: 'http_call', is_cycle: true }))).toBe('http')
  })
})

describe('http_call zone hints', () => {
  const known = new Set<Layer>(['frontend', 'controller', 'service', 'repository'])
  const open = (...layers: Layer[]) => new Set<Layer>(layers)
  // svc is a Java feature module that is mostly service code but holds REST resources.
  const call = edge('ui1', 'svc', {
    id: 'http:ui1->svc@frontend->controller', edge_type: 'http_call', weight: 7,
    source_zone: 'frontend', target_zone: 'controller',
  })
  const endpointOf = (openZones: Set<Layer>) => (id: string, hint?: Layer) =>
    zoneMapEndpoint(id, zoneOf[id] as Layer, openZones, known, hint)

  it('attaches to the card of the hinted zone while the module zone is collapsed', () => {
    const flows = aggregateEdges([call], endpointOf(open()))
    expect(flows.map((f) => [f.source, f.target, f.tone])).toEqual([['zone:frontend', 'zone:controller', 'http']])
  })

  it('attaches to the module when its own zone is expanded', () => {
    const flows = aggregateEdges([call], endpointOf(open('service')))
    expect(flows.map((f) => [f.source, f.target])).toEqual([['zone:frontend', 'svc']])
  })

  it('falls back to the module zone without a hint (legacy bundles) or with an unknown zone', () => {
    const legacy = { ...call, source_zone: undefined, target_zone: undefined }
    expect(aggregateEdges([legacy], endpointOf(open())).map((f) => [f.source, f.target])).toEqual([['zone:frontend', 'zone:service']])
    expect(zoneMapEndpoint('svc', 'service', open(), new Set<Layer>(['frontend', 'service']), 'controller')).toBe('zone:service')
  })

  it('keeps one arrow per zone pair for one module pair', () => {
    const second = { ...call, id: 'http:ui1->svc@frontend->repository', target_zone: 'repository' as const, weight: 2 }
    const flows = aggregateEdges([call, second], endpointOf(open()))
    expect(flows.map((f) => f.target).sort()).toEqual(['zone:controller', 'zone:repository'])
  })

  it('does not apply hints to imports', () => {
    const imp = edge('ui1', 'svc', { source_zone: 'frontend', target_zone: 'controller' })
    expect(aggregateEdges([imp], endpointOf(open())).map((f) => f.target)).toEqual(['zone:service'])
  })
})

describe('routeEdges', () => {
  const boxes = [
    { id: 'a', x: 0, y: 40, width: 100, height: 60, rank: 0 },
    { id: 'b', x: 200, y: 40, width: 100, height: 60, rank: 1 },
    { id: 'c', x: 400, y: 40, width: 100, height: 60, rank: 2 },
  ]

  it('leaves the right side and enters the left side for forward edges in x flow', () => {
    const [g] = routeEdges(boxes, [{ id: 'e', source: 'a', target: 'b' }])
    expect(g.route).toBe('forward')
    expect(g.path.startsWith('M 100.0 70.0')).toBe(true)
    expect(g.path.endsWith('200.0 70.0')).toBe(true)
  })

  it('spreads several ports along one side and bows rank-skipping edges around', () => {
    const geometries = routeEdges(boxes, [
      { id: '1', source: 'a', target: 'b' }, { id: '2', source: 'a', target: 'c' },
    ])
    expect(geometries.find((g) => g.id === '2')?.route).toBe('skip')
    const starts = geometries.map((g) => g.path.split(' ').slice(0, 3).join(' '))
    expect(new Set(starts).size).toBe(2)
  })

  it('supports the vertical flow and ignores edges to unknown boxes', () => {
    const stacked = boxes.map((b, i) => ({ ...b, x: 40, y: i * 140, rank: i }))
    const out = routeEdges(stacked, [{ id: 'e', source: 'a', target: 'b' }, { id: 'x', source: 'a', target: 'zz' }], { flow: 'y' })
    expect(out).toHaveLength(1)
    expect(out[0].path.startsWith('M 90.0 60.0')).toBe(true)
  })
})

describe('spreadLabels', () => {
  const box = (id: string, x: number, y: number) => ({ id, x, y, w: labelWidth('HTTP · 12 calls'), h: 20 })

  it('moves overlapping labels apart in reading order and leaves clear ones alone', () => {
    const placed = spreadLabels([box('a', 100, 50), box('b', 110, 54), box('c', 400, 50)])
    expect(placed.get('a')).toEqual({ x: 100, y: 50 })
    expect(placed.get('c')).toEqual({ x: 400, y: 50 })
    expect(placed.get('b')!.y).toBeGreaterThanOrEqual(50 + 20)
  })

  it('leaves no pair of labels overlapping, whatever their start', () => {
    const labels = Array.from({ length: 8 }, (_, i) => box(`l${i}`, 100 + i * 5, 60))
    const placed = [...spreadLabels(labels)].map(([id, p]) => ({ id, ...p, w: labels[0].w, h: 20 }))
    for (let i = 0; i < placed.length; i += 1) {
      for (let j = i + 1; j < placed.length; j += 1) {
        const overlap = Math.abs(placed[i].x - placed[j].x) < labels[0].w && Math.abs(placed[i].y - placed[j].y) < 20
        expect(overlap, `${placed[i].id}/${placed[j].id}`).toBe(false)
      }
    }
  })
})
