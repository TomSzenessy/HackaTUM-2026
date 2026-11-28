import { describe, expect, it } from 'vitest'
import type { GraphModule } from '../types'
import { buildZones } from './atlas'
import { layoutZones, zoneHeadHeight } from './zoneLayout'

const mod = (id: string, layer: GraphModule['layer']): GraphModule => ({
  id, name: id, full_name: id, layer, loc: 100, file_count: 1, fan_in: 0, fan_out: 0,
  avg_churn: 0, health_score: 50, has_archunit_rule: false,
})
const modules = [
  ...Array.from({ length: 15 }, (_, i) => mod(`ui${i}`, 'frontend')),
  mod('api', 'controller'), mod('svc1', 'service'), mod('svc2', 'service'),
  ...Array.from({ length: 4 }, (_, i) => mod(`db${i}`, 'repository')),
]
const zones = buildZones(modules)

function overlaps(a: { x: number; y: number; width: number; height: number }, b: typeof a) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

describe('layoutZones', () => {
  it('lays four closed zones side by side on a wide stage and stacks them on a phone', () => {
    const wide = layoutZones(zones, [], [], 1160)
    expect(wide.flow).toBe('x')
    expect(wide.boxes.map((b) => b.id)).toEqual(['zone:frontend', 'zone:controller', 'zone:service', 'zone:repository'])
    const narrow = layoutZones(zones, [], [], 350)
    expect(narrow.flow).toBe('y')
    expect(narrow.width).toBeLessThanOrEqual(350 + 8)
  })

  it('replaces an open zone card by its modules and never overlaps boxes', () => {
    for (const width of [1160, 900, 350]) {
      const layout = layoutZones(zones, ['frontend', 'service'], [{ source: 'ui1', target: 'ui2' }], width)
      expect(layout.boxes.some((b) => b.id === 'zone:frontend')).toBe(false)
      expect(layout.boxes.filter((b) => b.id.startsWith('ui'))).toHaveLength(15)
      expect(layout.boxes.some((b) => b.id === 'zone:controller')).toBe(true)
      for (let i = 0; i < layout.boxes.length; i += 1) {
        for (let j = i + 1; j < layout.boxes.length; j += 1) {
          expect(overlaps(layout.boxes[i], layout.boxes[j]), `${layout.boxes[i].id}/${layout.boxes[j].id} at ${width}`).toBe(false)
        }
      }
      for (const b of layout.boxes) expect(b.x + b.width).toBeLessThanOrEqual(layout.width)
    }
  })

  it('is deterministic', () => {
    const a = layoutZones(zones, ['frontend'], [], 1160)
    expect(layoutZones(zones, ['frontend'], [], 1160)).toEqual(a)
  })

  it('makes the zone header as tall as its summary text needs, so modules never start under it', () => {
    expect(zoneHeadHeight('1 module', 220)).toBeLessThan(zoneHeadHeight('4 modules · 142k LOC · 3 findings', 190))
    const frames = (width: number) => layoutZones(zones, ['repository'], [], width).zones.find((z) => z.layer === 'repository')!
    for (const width of [1160, 700]) {
      const frame = frames(width)
      const head = zoneHeadHeight('4 modules · 400 LOC · 99 findings', frame.width)
      expect(Math.min(...frame.modules.map((m) => m.y)) - frame.y).toBeGreaterThanOrEqual(head)
    }
    // A custom summary shrinks the header.
    const short = layoutZones(zones, ['repository'], [], 1160, () => 'x').zones.find((z) => z.layer === 'repository')!
    expect(short.height).toBeLessThanOrEqual(frames(1160).height)
  })
})
