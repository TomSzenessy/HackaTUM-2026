/**
 * A small deterministic layered (Sugiyama-style) layout for the Atlas graphs.
 *
 * Cycles are broken at the DFS back edges, ranks follow the longest path, and the order
 * inside a rank is improved by barycenter sweeps. Same input, same output: no randomness,
 * all ties fall back to the input order. Graphs here stay under ~40 nodes, so the
 * straightforward algorithm is plenty.
 */
export interface LayoutNode {
  id: string
  width: number
  height: number
  /** Pin the node to a rank (for example a fixed zone order). */
  rank?: number
}

export interface LayoutEdge {
  source: string
  target: string
  weight?: number
}

export interface LayoutOptions {
  /** `x`: ranks are columns, left to right. `y`: ranks are rows, top to bottom. */
  flow?: 'x' | 'y'
  /** Space between nodes inside a rank. */
  nodeGap?: number
  /** Space between ranks. */
  rankGap?: number
  /** Space around the whole drawing. */
  padding?: number
  /** Wrap a rank into more lanes once it would grow past this extent (cross axis). */
  maxCross?: number
}

export interface PlacedNode {
  id: string
  x: number
  y: number
  width: number
  height: number
  rank: number
  /** Position inside the rank, after crossing reduction. */
  order: number
}

export interface LayoutResult {
  nodes: PlacedNode[]
  width: number
  height: number
  rankCount: number
  /** Edges that point against the flow (they close a cycle). Keyed `source->target`. */
  backEdges: Set<string>
}

export const edgeKey = (source: string, target: string) => `${source}->${target}`

/** DFS back edges: the edges that close a cycle when nodes are visited in input order. */
export function findBackEdges(ids: string[], edges: LayoutEdge[]): Set<string> {
  const index = new Map(ids.map((id, i) => [id, i]))
  const out = new Map<string, string[]>(ids.map((id) => [id, []]))
  for (const edge of edges) {
    if (edge.source === edge.target || !index.has(edge.source) || !index.has(edge.target)) continue
    out.get(edge.source)!.push(edge.target)
  }
  for (const list of out.values()) list.sort((a, b) => index.get(a)! - index.get(b)!)
  const state = new Map<string, 1 | 2>()
  const back = new Set<string>()
  const visit = (start: string) => {
    // Iterative DFS keeps deep chains off the call stack.
    const stack: Array<{ id: string; next: number }> = [{ id: start, next: 0 }]
    state.set(start, 1)
    while (stack.length) {
      const frame = stack[stack.length - 1]
      const targets = out.get(frame.id)!
      if (frame.next >= targets.length) {
        state.set(frame.id, 2)
        stack.pop()
        continue
      }
      const target = targets[frame.next++]
      const seen = state.get(target)
      if (seen === 1) back.add(edgeKey(frame.id, target))
      else if (!seen) {
        state.set(target, 1)
        stack.push({ id: target, next: 0 })
      }
    }
  }
  for (const id of ids) if (!state.has(id)) visit(id)
  return back
}

function assignRanks(nodes: LayoutNode[], edges: LayoutEdge[], back: Set<string>): Map<string, number> {
  const rank = new Map(nodes.map((node) => [node.id, 0]))
  const indegree = new Map(nodes.map((node) => [node.id, 0]))
  const out = new Map<string, string[]>(nodes.map((node) => [node.id, []]))
  for (const edge of edges) {
    if (back.has(edgeKey(edge.source, edge.target))) continue
    out.get(edge.source)!.push(edge.target)
    indegree.set(edge.target, indegree.get(edge.target)! + 1)
  }
  const queue = nodes.filter((node) => indegree.get(node.id) === 0).map((node) => node.id)
  for (let head = 0; head < queue.length; head += 1) {
    const id = queue[head]
    for (const target of out.get(id)!) {
      rank.set(target, Math.max(rank.get(target)!, rank.get(id)! + 1))
      indegree.set(target, indegree.get(target)! - 1)
      if (indegree.get(target) === 0) queue.push(target)
    }
  }
  for (const node of nodes) if (node.rank !== undefined) rank.set(node.id, node.rank)
  // Pinned ranks can leave gaps; close them so the drawing stays compact.
  const used = [...new Set(rank.values())].sort((a, b) => a - b)
  const compact = new Map(used.map((value, i) => [value, i]))
  for (const [id, value] of rank) rank.set(id, compact.get(value)!)
  return rank
}

function reduceCrossings(
  ranks: string[][],
  edges: LayoutEdge[],
  rankOf: Map<string, number>,
): void {
  const neighbours = new Map<string, { up: string[]; down: string[] }>()
  const entry = (id: string) => {
    if (!neighbours.has(id)) neighbours.set(id, { up: [], down: [] })
    return neighbours.get(id)!
  }
  for (const edge of edges) {
    const a = rankOf.get(edge.source)
    const b = rankOf.get(edge.target)
    if (a === undefined || b === undefined || a === b) continue
    // `up` holds neighbours in lower ranks, `down` in higher ranks, whatever the edge direction.
    if (a < b) {
      entry(edge.source).down.push(edge.target)
      entry(edge.target).up.push(edge.source)
    } else {
      entry(edge.source).up.push(edge.target)
      entry(edge.target).down.push(edge.source)
    }
  }
  const position = new Map<string, number>()
  const refresh = () => ranks.forEach((rank) => rank.forEach((id, i) => position.set(id, i)))
  refresh()
  const sweep = (rankIndex: number, side: 'up' | 'down') => {
    const rank = ranks[rankIndex]
    const score = new Map<string, number>()
    for (const id of rank) {
      const list = neighbours.get(id)?.[side] ?? []
      score.set(
        id,
        list.length
          ? list.reduce((sum, other) => sum + position.get(other)!, 0) / list.length
          : position.get(id)!,
      )
    }
    rank.sort((a, b) => score.get(a)! - score.get(b)! || position.get(a)! - position.get(b)!)
    rank.forEach((id, i) => position.set(id, i))
  }
  for (let pass = 0; pass < 4; pass += 1) {
    for (let r = 1; r < ranks.length; r += 1) sweep(r, 'up')
    for (let r = ranks.length - 2; r >= 0; r -= 1) sweep(r, 'down')
  }
}

export function layeredLayout(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  options: LayoutOptions = {},
): LayoutResult {
  const { flow = 'x', nodeGap = 18, rankGap = 56, padding = 16, maxCross = Infinity } = options
  const ids = new Set(nodes.map((node) => node.id))
  const seen = new Set<string>()
  const clean = edges.filter((edge) => {
    const key = edgeKey(edge.source, edge.target)
    if (edge.source === edge.target || !ids.has(edge.source) || !ids.has(edge.target) || seen.has(key)) {
      return false
    }
    seen.add(key)
    return true
  })
  if (!nodes.length) {
    return { nodes: [], width: padding * 2, height: padding * 2, rankCount: 0, backEdges: new Set() }
  }

  const back = findBackEdges(nodes.map((node) => node.id), clean)
  const rankOf = assignRanks(nodes, clean, back)
  const rankCount = Math.max(...rankOf.values()) + 1
  const ranks: string[][] = Array.from({ length: rankCount }, () => [])
  for (const node of nodes) ranks[rankOf.get(node.id)!].push(node.id)
  reduceCrossings(ranks, clean, rankOf)

  const byId = new Map(nodes.map((node) => [node.id, node]))
  const along = (node: LayoutNode) => (flow === 'x' ? node.width : node.height)
  const across = (node: LayoutNode) => (flow === 'x' ? node.height : node.width)

  // Split each rank into lanes so one crowded rank does not stretch the drawing.
  const lanesPerRank = ranks.map((rank) => {
    const lanes: string[][] = [[]]
    let used = 0
    for (const id of rank) {
      const size = across(byId.get(id)!)
      const current = lanes[lanes.length - 1]
      if (current.length && used + nodeGap + size > maxCross) {
        lanes.push([])
        used = 0
      }
      const lane = lanes[lanes.length - 1]
      used += (lane.length ? nodeGap : 0) + size
      lane.push(id)
    }
    return lanes
  })

  const laneExtent = (lane: string[]) =>
    lane.reduce((sum, id, i) => sum + across(byId.get(id)!) + (i ? nodeGap : 0), 0)
  const crossSize = Math.max(...lanesPerRank.flat().map(laneExtent))

  const placed: PlacedNode[] = []
  let cursor = padding
  lanesPerRank.forEach((lanes, rankIndex) => {
    let order = 0
    lanes.forEach((lane, laneIndex) => {
      const thickness = Math.max(...lane.map((id) => along(byId.get(id)!)))
      let offset = padding + (crossSize - laneExtent(lane)) / 2
      for (const id of lane) {
        const node = byId.get(id)!
        const alongStart = cursor + (thickness - along(node)) / 2
        placed.push({
          id,
          x: flow === 'x' ? alongStart : offset,
          y: flow === 'x' ? offset : alongStart,
          width: node.width,
          height: node.height,
          rank: rankIndex,
          order: order++,
        })
        offset += across(node) + nodeGap
      }
      cursor += thickness + (laneIndex < lanes.length - 1 ? nodeGap : 0)
    })
    cursor += rankGap
  })
  const alongSize = cursor - rankGap + padding
  return {
    nodes: placed,
    width: flow === 'x' ? alongSize : crossSize + padding * 2,
    height: flow === 'x' ? crossSize + padding * 2 : alongSize,
    rankCount,
    backEdges: back,
  }
}

export interface ShelfItem {
  id: string
  width: number
  height: number
}

/** Packs boxes left to right in rows no wider than `maxWidth` (a simple shelf pack). */
export function shelfPack<T extends ShelfItem>(
  items: T[],
  maxWidth: number,
  gap: number,
): { items: Array<T & { x: number; y: number }>; width: number; height: number } {
  const out: Array<T & { x: number; y: number }> = []
  let x = 0
  let y = 0
  let rowHeight = 0
  let width = 0
  for (const item of items) {
    if (x > 0 && x + item.width > maxWidth) {
      x = 0
      y += rowHeight + gap
      rowHeight = 0
    }
    out.push({ ...item, x, y })
    x += item.width + gap
    width = Math.max(width, x - gap)
    rowHeight = Math.max(rowHeight, item.height)
  }
  return { items: out, width, height: out.length ? y + rowHeight : 0 }
}
