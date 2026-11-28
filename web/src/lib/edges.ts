/**
 * Edge geometry and aggregation shared by every Atlas level (zones, module, cluster).
 * Boxes carry the rank assigned by `layeredLayout`; ports are spread along the box sides,
 * and each edge becomes one cubic Bezier that leaves and enters perpendicular to the sides.
 */
import type { GraphEdge, Layer } from '../types'

export type EdgeTone = 'neutral' | 'cycle' | 'layer' | 'cochange' | 'http'

export function edgeTone(
  edge: Pick<GraphEdge, 'edge_type' | 'is_cycle' | 'is_layer_violation' | 'is_intended_mismatch'>,
): EdgeTone {
  if (edge.edge_type === 'http_call') return 'http'
  if (edge.is_cycle) return 'cycle'
  if (edge.is_layer_violation || edge.is_intended_mismatch) return 'layer'
  if (edge.edge_type === 'co_change_hidden') return 'cochange'
  return 'neutral'
}

export function edgeToneLabel(tone: EdgeTone): string {
  if (tone === 'cycle') return 'cycle'
  if (tone === 'layer') return 'layer break'
  if (tone === 'cochange') return 'co-change'
  if (tone === 'http') return 'HTTP call'
  return 'import'
}

/** Log-scaled stroke width: heavy edges stay readable, light ones stay visible. */
export function edgeStrokeWidth(weight: number): number {
  return 1 + Math.min(3, Math.log2(Math.max(1, weight)) / 3)
}

// ---- aggregation ---------------------------------------------------------------------

export interface FlowEdge {
  id: string
  source: string
  target: string
  weight: number
  tone: EdgeTone
  /** Ids of the underlying graph edges. */
  members: string[]
  is_intended_mismatch: boolean
  isHttp: boolean
}

export const ZONE_PREFIX = 'zone:'
export const zoneEndpoint = (layer: string) => `${ZONE_PREFIX}${layer}`
export const isZoneEndpoint = (id: string) => id.startsWith(ZONE_PREFIX)

/**
 * Folds graph edges onto the visible endpoints. `endpointOf` maps a graph node id to the
 * endpoint that is drawn for it (a module, or its zone card while the zone is closed) or
 * `null` when the node is not part of this level. `zoneHint` is the `source_zone` /
 * `target_zone` of an HTTP edge (undefined for imports and legacy bundles). Edges inside one endpoint disappear.
 * Imports and HTTP calls stay separate arrows; cycle and layer-break flags survive only
 * between two modules, where one arrow still stands for one dependency.
 */
export function aggregateEdges(
  edges: GraphEdge[],
  endpointOf: (nodeId: string, zoneHint?: Layer) => string | null,
  options: { includeCoChange?: boolean } = {},
): FlowEdge[] {
  const groups = new Map<string, FlowEdge & { flags: GraphEdge[] }>()
  for (const edge of edges) {
    if (edge.edge_type === 'co_change_hidden' && !options.includeCoChange) continue
    const http = edge.edge_type === 'http_call'
    const source = endpointOf(edge.source_id, http ? edge.source_zone : undefined)
    const target = endpointOf(edge.target_id, http ? edge.target_zone : undefined)
    if (!source || !target || source === target) continue
    const isHttp = edge.edge_type === 'http_call'
    const kind = isHttp ? 'http' : edge.edge_type === 'co_change_hidden' ? 'cochange' : 'import'
    const key = `${kind}|${source}|${target}`
    let group = groups.get(key)
    if (!group) {
      group = {
        id: key, source, target, weight: 0, tone: 'neutral', members: [], flags: [],
        is_intended_mismatch: false, isHttp,
      }
      groups.set(key, group)
    }
    group.weight += edge.weight
    group.members.push(edge.id)
    group.flags.push(edge)
  }
  const result: FlowEdge[] = []
  for (const { flags, ...group } of groups.values()) {
    const fine = !isZoneEndpoint(group.source) && !isZoneEndpoint(group.target)
    if (group.isHttp) group.tone = 'http'
    else if (flags[0].edge_type === 'co_change_hidden') group.tone = 'cochange'
    else if (fine) {
      group.tone = flags.some((e) => e.is_cycle)
        ? 'cycle'
        : flags.some((e) => e.is_layer_violation || e.is_intended_mismatch)
          ? 'layer'
          : 'neutral'
      group.is_intended_mismatch = flags.some((e) => e.is_intended_mismatch)
    }
    result.push(group)
  }
  return result
}

/**
 * Which node a module's edge end attaches to on the zone map. An open zone shows the module;
 * a collapsed one shows its card. HTTP edges may name the zone the call or route really sits
 * in (`zoneHint`), which can differ from the module's dominant zone: a Java feature module
 * that is mostly service code still holds its REST resources. Without a hint (legacy
 * bundles, imports) the module's own zone applies.
 */
export function zoneMapEndpoint(
  moduleId: string,
  moduleZone: Layer,
  openZones: ReadonlySet<Layer>,
  knownZones: ReadonlySet<Layer>,
  zoneHint?: Layer,
): string {
  if (openZones.has(moduleZone)) return moduleId
  return zoneEndpoint(zoneHint && knownZones.has(zoneHint) ? zoneHint : moduleZone)
}

export function edgeLabel(edge: Pick<FlowEdge, 'tone' | 'weight'>): string {
  const n = edge.weight.toLocaleString('en-US')
  if (edge.tone === 'http') return `HTTP · ${n} ${edge.weight === 1 ? 'call' : 'calls'}`
  if (edge.tone === 'cochange') return `${n} shared commits`
  return `${n} ${edge.weight === 1 ? 'import' : 'imports'}`
}

// ---- label placement -----------------------------------------------------------------

export interface LabelBox { id: string; x: number; y: number; w: number; h: number }

/** Width of an edge label in px, from its text (mono 11 px plus padding). */
export const labelWidth = (text: string) => text.length * 6.4 + 14

/**
 * Moves labels down until none overlaps another (centre coordinates). Labels are placed in
 * reading order, so the result is deterministic and a label never jumps over a neighbour.
 */
export function spreadLabels(labels: LabelBox[], gap = 3): Map<string, { x: number; y: number }> {
  const placed: LabelBox[] = []
  const result = new Map<string, { x: number; y: number }>()
  const sorted = [...labels].sort((a, b) => a.y - b.y || a.x - b.x || a.id.localeCompare(b.id))
  for (const label of sorted) {
    let y = label.y
    for (let guard = 0; guard < 40; guard += 1) {
      const hit = placed.find((other) =>
        Math.abs(label.x - other.x) < (label.w + other.w) / 2 && Math.abs(y - other.y) < (label.h + other.h) / 2 + gap)
      if (!hit) break
      y = hit.y + (hit.h + label.h) / 2 + gap
    }
    placed.push({ ...label, y })
    result.set(label.id, { x: label.x, y })
  }
  return result
}

// ---- geometry ------------------------------------------------------------------------

export interface EdgeBox {
  id: string
  x: number
  y: number
  width: number
  height: number
  rank: number
}

export interface RoutedEdge {
  id: string
  source: string
  target: string
}

export interface EdgeGeometry {
  id: string
  path: string
  midpoint: { x: number; y: number }
  route: 'forward' | 'back' | 'same' | 'skip'
}

type Side = 'start' | 'end' | 'low' | 'high'

interface Point { x: number; y: number }

/**
 * `flow` is the direction ranks advance in. For `x`, edges leave the right side of a box and
 * enter the left side of the next rank; for `y` they leave the bottom and enter the top.
 * Edges that skip a rank bow around the drawing (above for `x`, to the right for `y`).
 */
export function routeEdges(
  boxes: EdgeBox[],
  edges: RoutedEdge[],
  options: { flow?: 'x' | 'y' } = {},
): EdgeGeometry[] {
  const flow = options.flow ?? 'x'
  const byId = new Map(boxes.map((box) => [box.id, box]))
  const main = (box: EdgeBox) => (flow === 'x' ? box.x : box.y)
  const mainSize = (box: EdgeBox) => (flow === 'x' ? box.width : box.height)
  const cross = (box: EdgeBox) => (flow === 'x' ? box.y : box.x)
  const crossSize = (box: EdgeBox) => (flow === 'x' ? box.height : box.width)
  const centerCross = (box: EdgeBox) => cross(box) + crossSize(box) / 2
  const centerMain = (box: EdgeBox) => main(box) + mainSize(box) / 2

  interface Plan {
    edge: RoutedEdge
    source: EdgeBox
    target: EdgeBox
    sourceSide: Side
    targetSide: Side
    route: EdgeGeometry['route']
  }
  const plans: Plan[] = []
  for (const edge of edges) {
    const source = byId.get(edge.source)
    const target = byId.get(edge.target)
    if (!source || !target) continue
    const delta = target.rank - source.rank
    let sourceSide: Side
    let targetSide: Side
    let route: EdgeGeometry['route']
    if (delta === 0) {
      route = 'same'
      const dMain = centerMain(target) - centerMain(source)
      const dCross = centerCross(target) - centerCross(source)
      if (Math.abs(dMain) > Math.abs(dCross)) {
        // Side by side along the flow: connect the facing sides.
        sourceSide = dMain > 0 ? 'end' : 'start'
        targetSide = dMain > 0 ? 'start' : 'end'
      } else {
        sourceSide = dCross >= 0 ? 'high' : 'low'
        targetSide = dCross >= 0 ? 'low' : 'high'
      }
    } else if (delta > 0) {
      route = delta > 1 ? 'skip' : 'forward'
      sourceSide = 'end'
      targetSide = 'start'
    } else {
      route = delta < -1 ? 'skip' : 'back'
      sourceSide = 'start'
      targetSide = 'end'
    }
    plans.push({ edge, source, target, sourceSide, targetSide, route })
  }

  // Spread the ports of one side along it, ordered by where the other end sits.
  const ports = new Map<string, Array<{ edgeId: string; role: 'source' | 'target'; other: number }>>()
  const addPort = (box: EdgeBox, side: Side, edgeId: string, role: 'source' | 'target', other: EdgeBox) => {
    const key = `${box.id}|${side}`
    const list = ports.get(key) ?? []
    list.push({ edgeId, role, other: side === 'start' || side === 'end' ? centerCross(other) : centerMain(other) })
    ports.set(key, list)
  }
  for (const plan of plans) {
    addPort(plan.source, plan.sourceSide, plan.edge.id, 'source', plan.target)
    addPort(plan.target, plan.targetSide, plan.edge.id, 'target', plan.source)
  }
  const portAt = new Map<string, Point>()
  for (const [key, list] of ports) {
    const [boxId, side] = key.split('|') as [string, Side]
    const box = byId.get(boxId)!
    list.sort((a, b) => a.other - b.other || a.edgeId.localeCompare(b.edgeId))
    list.forEach((port, index) => {
      const ratio = list.length === 1 ? 0.5 : 0.2 + (index / (list.length - 1)) * 0.6
      let m: number
      let c: number
      if (side === 'start' || side === 'end') {
        m = side === 'start' ? main(box) : main(box) + mainSize(box)
        c = cross(box) + crossSize(box) * ratio
      } else {
        m = main(box) + mainSize(box) * ratio
        c = side === 'low' ? cross(box) : cross(box) + crossSize(box)
      }
      portAt.set(`${port.edgeId}|${port.role}`, flow === 'x' ? { x: m, y: c } : { x: c, y: m })
    })
  }

  const normal = (side: Side): Point => {
    if (flow === 'x') {
      return side === 'start' ? { x: -1, y: 0 } : side === 'end' ? { x: 1, y: 0 } : { x: 0, y: side === 'low' ? -1 : 1 }
    }
    return side === 'start' ? { x: 0, y: -1 } : side === 'end' ? { x: 0, y: 1 } : { x: side === 'low' ? -1 : 1, y: 0 }
  }
  const minCross = Math.min(...boxes.map(cross))
  const maxCross = Math.max(...boxes.map((box) => cross(box) + crossSize(box)))
  let skipIndex = 0

  const result: EdgeGeometry[] = []
  for (const plan of plans) {
    const p0 = portAt.get(`${plan.edge.id}|source`)
    const p3 = portAt.get(`${plan.edge.id}|target`)
    if (!p0 || !p3) continue
    const distance = Math.hypot(p3.x - p0.x, p3.y - p0.y)
    const reach = Math.min(150, Math.max(26, distance * 0.42))
    const ns = normal(plan.sourceSide)
    const nt = normal(plan.targetSide)
    let c1 = { x: p0.x + ns.x * reach, y: p0.y + ns.y * reach }
    let c2 = { x: p3.x + nt.x * reach, y: p3.y + nt.y * reach }
    if (plan.route === 'skip') {
      const lane = (skipIndex % 4) * 9
      skipIndex += 1
      if (flow === 'x') {
        const y = minCross - 16 - lane
        c1 = { x: c1.x, y }
        c2 = { x: c2.x, y }
      } else {
        const x = maxCross + 16 + lane
        c1 = { x, y: c1.y }
        c2 = { x, y: c2.y }
      }
    }
    const mid = {
      x: 0.125 * p0.x + 0.375 * c1.x + 0.375 * c2.x + 0.125 * p3.x,
      y: 0.125 * p0.y + 0.375 * c1.y + 0.375 * c2.y + 0.125 * p3.y,
    }
    const f = (n: number) => n.toFixed(1)
    result.push({
      id: plan.edge.id,
      path: `M ${f(p0.x)} ${f(p0.y)} C ${f(c1.x)} ${f(c1.y)}, ${f(c2.x)} ${f(c2.y)}, ${f(p3.x)} ${f(p3.y)}`,
      midpoint: mid,
      route: plan.route,
    })
  }
  return result
}
