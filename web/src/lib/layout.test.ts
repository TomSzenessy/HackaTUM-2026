import { describe, expect, it } from 'vitest'
import { findBackEdges, layeredLayout, shelfPack, type LayoutNode, type PlacedNode } from './layout'

const node = (id: string, width = 100, height = 40): LayoutNode => ({ id, width, height })

function overlaps(a: PlacedNode, b: PlacedNode) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

function expectNoOverlap(nodes: PlacedNode[]) {
  for (let i = 0; i < nodes.length; i += 1) {
    for (let j = i + 1; j < nodes.length; j += 1) {
      expect(overlaps(nodes[i], nodes[j]), `${nodes[i].id} overlaps ${nodes[j].id}`).toBe(false)
    }
  }
}

describe('layeredLayout', () => {
  const nodes = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => node(id))
  const edges = [
    { source: 'a', target: 'b' }, { source: 'a', target: 'c' }, { source: 'b', target: 'd' },
    { source: 'c', target: 'd' }, { source: 'd', target: 'e' },
  ]

  it('ranks along the longest path and leaves isolated nodes in the first rank', () => {
    const { nodes: placed } = layeredLayout(nodes, edges)
    const rank = Object.fromEntries(placed.map((n) => [n.id, n.rank]))
    expect(rank).toMatchObject({ a: 0, b: 1, c: 1, d: 2, e: 3, f: 0 })
  })

  it('is deterministic', () => {
    const first = layeredLayout(nodes, edges, { flow: 'y' })
    const second = layeredLayout([...nodes], [...edges], { flow: 'y' })
    expect(second).toEqual(first)
  })

  it('breaks cycles at the DFS back edge and still ranks every node', () => {
    const cyclic = [
      { source: 'a', target: 'b' }, { source: 'b', target: 'c' }, { source: 'c', target: 'a' },
    ]
    expect([...findBackEdges(['a', 'b', 'c'], cyclic)]).toEqual(['c->a'])
    const result = layeredLayout(['a', 'b', 'c'].map((id) => node(id)), cyclic)
    expect(result.nodes.map((n) => n.rank).sort()).toEqual([0, 1, 2])
    expect(result.backEdges.has('c->a')).toBe(true)
  })

  it('ignores self loops and unknown endpoints', () => {
    const result = layeredLayout([node('a'), node('b')], [
      { source: 'a', target: 'a' }, { source: 'a', target: 'x' }, { source: 'a', target: 'b' },
    ])
    expect(result.nodes.find((n) => n.id === 'b')?.rank).toBe(1)
  })

  it('never overlaps nodes, also for a dense graph with mixed sizes and wrapped ranks', () => {
    const many = Array.from({ length: 30 }, (_, i) => node(`n${i}`, 60 + (i % 5) * 20, 30 + (i % 3) * 12))
    const links = many.flatMap((n, i) => [
      { source: n.id, target: `n${(i * 7 + 3) % 30}` },
      { source: n.id, target: `n${(i + 1) % 30}` },
    ])
    for (const flow of ['x', 'y'] as const) {
      for (const maxCross of [Infinity, 220]) {
        const result = layeredLayout(many, links, { flow, maxCross })
        expect(result.nodes).toHaveLength(30)
        expectNoOverlap(result.nodes)
        for (const n of result.nodes) {
          expect(n.x).toBeGreaterThanOrEqual(0)
          expect(n.y).toBeGreaterThanOrEqual(0)
          expect(n.x + n.width).toBeLessThanOrEqual(result.width)
          expect(n.y + n.height).toBeLessThanOrEqual(result.height)
        }
      }
    }
  })

  it('wraps a crowded rank into lanes within maxCross', () => {
    const flat = Array.from({ length: 12 }, (_, i) => node(`f${i}`, 80, 40))
    const result = layeredLayout(flat, [], { maxCross: 200 })
    expect(result.height).toBeLessThanOrEqual(200 + 32)
    expectNoOverlap(result.nodes)
  })

  it('honours pinned ranks', () => {
    const result = layeredLayout(
      [{ ...node('x'), rank: 2 }, { ...node('y'), rank: 0 }],
      [{ source: 'x', target: 'y' }],
    )
    expect(result.nodes.find((n) => n.id === 'y')?.rank).toBe(0)
    expect(result.nodes.find((n) => n.id === 'x')?.rank).toBe(1)
  })
})

describe('shelfPack', () => {
  it('starts a new row when the width is used up', () => {
    const packed = shelfPack(
      [{ id: 'a', width: 50, height: 20 }, { id: 'b', width: 50, height: 30 }, { id: 'c', width: 50, height: 10 }],
      110,
      10,
    )
    expect(packed.items.map((i) => [i.x, i.y])).toEqual([[0, 0], [60, 0], [0, 40]])
    expect(packed.width).toBe(110)
    expect(packed.height).toBe(50)
  })
})
