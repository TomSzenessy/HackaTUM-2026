import type { GraphModule, Layer } from '../types'
import type { EdgeBox } from './edges'
import type { Zone } from './atlas'
import { compactNumber } from './format'
import { layeredLayout, type LayoutEdge } from './layout'

export const MODULE_W = 156
export const MODULE_H = 60
const MODULE_GAP = 10
const HEAD_BASE = 44
const HEAD_LINE = 16
const META_CHAR = 6.6
const HEAD_SIDE = 28
const PAD = 12
const CLOSED_X = { w: 188, h: 196 }
const CLOSED_Y_H = 148
const PAGE_PAD = 20
const MAX_COLUMN_HEIGHT = 520

export interface ModuleBox { module: GraphModule; x: number; y: number; width: number; height: number }

export interface ZoneBox {
  layer: Layer
  rank: number
  open: boolean
  x: number
  y: number
  width: number
  height: number
  modules: ModuleBox[]
}

export interface ZoneLayout {
  /** `x`: zones side by side, flow left to right. `y`: zones stacked, flow top to bottom. */
  flow: 'x' | 'y'
  zones: ZoneBox[]
  /** Boxes the edges attach to: a card for a closed zone, each module of an open one. */
  boxes: EdgeBox[]
  width: number
  height: number
}

/** Modules of one zone in layered order, so linked modules sit near each other. */
function orderedModules(zone: Zone, edges: LayoutEdge[]): GraphModule[] {
  const ids = new Set(zone.modules.map((module) => module.id))
  const inner = edges.filter((edge) => ids.has(edge.source) && ids.has(edge.target))
  const result = layeredLayout(
    zone.modules.map((module) => ({ id: module.id, width: MODULE_W, height: MODULE_H })),
    inner,
    { flow: 'y' },
  )
  const byId = new Map(zone.modules.map((module) => [module.id, module]))
  return result.nodes
    .slice()
    .sort((a, b) => a.rank - b.rank || a.order - b.order)
    .map((node) => byId.get(node.id)!)
}

function colsFor(count: number, max: number, wide = false): number {
  // Wide (stacked) rows spread modules over three or so rows; side-by-side zones stay narrow.
  const wanted = wide ? Math.ceil(count / 3) : count <= 5 ? 1 : 2
  return Math.max(1, Math.min(wanted, max))
}

const frameWidth = (cols: number, moduleWidth: number) =>
  cols * moduleWidth + (cols - 1) * MODULE_GAP + PAD * 2

/**
 * Height of an open zone's header: the title row plus the summary line, which wraps when the
 * frame is narrower than the text. Estimated from the text width, so modules never start under it.
 */
export function zoneHeadHeight(meta: string, frameWidth: number): number {
  const lines = Math.max(1, Math.ceil((meta.length * META_CHAR) / Math.max(60, frameWidth - HEAD_SIDE)))
  return HEAD_BASE - HEAD_LINE + lines * HEAD_LINE
}

/** Longest summary a zone header can show (findings count included). */
const worstMeta = (zone: Zone) => `${zone.modules.length} modules · ${compactNumber(zone.loc)} LOC · 99 findings`

const frameHeight = (count: number, cols: number, head: number) =>
  head + PAD + Math.ceil(count / cols) * (MODULE_H + MODULE_GAP) - MODULE_GAP + PAD

function place(
  zones: Zone[], open: Set<Layer>, ordered: Map<Layer, GraphModule[]>,
  flow: 'x' | 'y', widths: number[], colsByZone: number[], gap: number, moduleWidth: number, rowWidth: number,
  metaFor: (zone: Zone) => string,
): ZoneLayout {
  const boxes: EdgeBox[] = []
  const placed: ZoneBox[] = []
  let cursor = PAGE_PAD
  let maxExtent = 0
  zones.forEach((zone, rank) => {
    const isOpen = open.has(zone.layer)
    const cols = colsByZone[rank]
    const modules = ordered.get(zone.layer) ?? zone.modules
    const width = flow === 'x' ? widths[rank] : rowWidth
    const head = zoneHeadHeight(metaFor(zone), width)
    const height = isOpen ? frameHeight(modules.length, cols, head) : flow === 'x' ? CLOSED_X.h : CLOSED_Y_H
    const x = flow === 'x' ? cursor : PAGE_PAD
    const y = flow === 'x' ? 64 : cursor
    const box: ZoneBox = { layer: zone.layer, rank, open: isOpen, x, y, width, height, modules: [] }
    if (isOpen) {
      const gridWidth = cols * moduleWidth + (cols - 1) * MODULE_GAP
      const left = x + (width - gridWidth) / 2
      modules.forEach((module, index) => {
        box.modules.push({
          module,
          x: left + (index % cols) * (moduleWidth + MODULE_GAP),
          y: y + head + PAD + Math.floor(index / cols) * (MODULE_H + MODULE_GAP),
          width: moduleWidth,
          height: MODULE_H,
        })
      })
      for (const m of box.modules) boxes.push({ id: m.module.id, x: m.x, y: m.y, width: m.width, height: m.height, rank })
    } else {
      boxes.push({ id: `zone:${zone.layer}`, x, y, width, height, rank })
    }
    placed.push(box)
    cursor += (flow === 'x' ? width : height) + gap
    maxExtent = Math.max(maxExtent, flow === 'x' ? height : width)
  })
  const along = cursor - gap + PAGE_PAD
  return flow === 'x'
    ? { flow, zones: placed, boxes, width: along, height: 64 + maxExtent + PAGE_PAD }
    : { flow, zones: placed, boxes, width: rowWidth + PAGE_PAD * 2 + 44, height: along }
}

/**
 * Zones side by side when they fit (open zones get more columns of modules), stacked
 * otherwise. Pure and deterministic; `edges` only steers the order of modules in a zone.
 */
export function layoutZones(
  zones: Zone[], openLayers: Layer[], edges: LayoutEdge[], width: number,
  metaFor: (zone: Zone) => string = worstMeta,
): ZoneLayout {
  const open = new Set(openLayers)
  const ordered = new Map(zones.filter((z) => open.has(z.layer)).map((z) => [z.layer, orderedModules(z, edges)]))
  const usable = Math.max(0, width - PAGE_PAD * 2)

  for (const moduleWidth of [MODULE_W, 140]) {
    for (const gap of [150, 112, 84]) {
      for (const maxCols of [2, 1]) {
        const cols = zones.map((z) => (open.has(z.layer) ? colsFor(z.modules.length, maxCols) : 1))
        const widths = zones.map((z, i) => (open.has(z.layer) ? frameWidth(cols[i], moduleWidth) : CLOSED_X.w))
        const total = widths.reduce((s, w) => s + w, 0) + gap * Math.max(0, zones.length - 1)
        const tallest = Math.max(...zones.map((z, i) => (open.has(z.layer)
          ? frameHeight(z.modules.length, cols[i], zoneHeadHeight(metaFor(z), widths[i]))
          : CLOSED_X.h)))
        // Tall columns read worse than stacked bands, so only side by side while they stay short.
        if (total <= usable && tallest <= MAX_COLUMN_HEIGHT) {
          // Spread spare width over the gaps and open zones' frames.
          const spare = usable - total
          const extra = zones.length > 1 ? Math.min(spare / (zones.length - 1), 50) : 0
          return place(zones, open, ordered, 'x', widths, cols, gap + extra, moduleWidth, 0, metaFor)
        }
      }
    }
  }
  const rowWidth = Math.max(240, width - PAGE_PAD * 2 - 44)
  const moduleWidth = MODULE_W
  const maxCols = Math.max(1, Math.floor((rowWidth - PAGE_PAD * 2 + MODULE_GAP) / (moduleWidth + MODULE_GAP)))
  const cols = zones.map((z) => (open.has(z.layer) ? colsFor(z.modules.length, maxCols, true) : 1))
  const fitWidth = Math.min(220, Math.floor((rowWidth - PAGE_PAD * 2 - (maxCols - 1) * MODULE_GAP) / maxCols))
  return place(zones, open, ordered, 'y', [], cols, 60, Math.max(112, fitWidth), rowWidth, metaFor)
}
