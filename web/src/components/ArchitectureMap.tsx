import { useId, useMemo, useState } from 'react'
import type { Finding, GraphEdge, GraphFile, GraphModule, Layer } from '../types'
import {
  basename,
  cn,
  compactNumber,
  formatNumber,
  healthTone,
  layerLabels,
  layerOrder,
} from '../lib/format'
import { useElementSize } from '../lib/hooks'

export interface ArchitectureMapProps {
  modules: GraphModule[]
  edges: GraphEdge[]
  findings?: Finding[]
  selectedModuleId?: string | null
  onSelectModule?: (moduleId: string) => void
  compact?: boolean
  height?: number
  focusNodeIds?: string[]
  focusEdgeIds?: string[]
  showReadout?: boolean
  files?: GraphFile[]
  id?: string
  wrap?: boolean
}

interface NodeBox {
  module: GraphModule
  x: number
  y: number
  width: number
  height: number
  row: number
  wide: boolean
}

interface RowBox {
  layer: Layer
  row: number
  top: number
  height: number
  count: number
  loc: number
}

interface EdgeGeometry {
  edge: GraphEdge
  path: string
  midpoint: { x: number; y: number }
  tone: 'neutral' | 'cycle' | 'layer' | 'cochange'
  route: 'vertical' | 'side' | 'outer' | 'vertical-up'
}

type Side = 'top' | 'bottom' | 'left' | 'right'

export function edgeTone(edge: GraphEdge): EdgeGeometry['tone'] {
  if (edge.is_cycle) return 'cycle'
  if (edge.is_layer_violation || edge.is_intended_mismatch) return 'layer'
  if (edge.edge_type === 'co_change_hidden') return 'cochange'
  return 'neutral'
}

function edgeToneLabel(tone: EdgeGeometry['tone']): string {
  if (tone === 'cycle') return 'cycle'
  if (tone === 'layer') return 'layer break'
  if (tone === 'cochange') return 'co-change'
  return 'import'
}

export function ArchitectureMap({
  modules,
  edges,
  findings = [],
  selectedModuleId,
  onSelectModule,
  compact = false,
  height = 410,
  focusNodeIds,
  focusEdgeIds,
  showReadout = true,
  files = [],
  id = 'architecture-map',
  wrap = false,
}: ArchitectureMapProps) {
  const arrowId = useId()
  const [stageRef, size] = useElementSize<HTMLDivElement>()
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)
  const [hoveredEdge, setHoveredEdge] = useState<GraphEdge | null>(null)

  const focusNodes = useMemo(() => new Set(focusNodeIds ?? []), [focusNodeIds])
  const focusEdges = useMemo(() => new Set(focusEdgeIds ?? []), [focusEdgeIds])
  const moduleById = useMemo(() => new Map(modules.map((module) => [module.id, module])), [modules])

  const criticalByModule = useMemo(() => {
    const counts = new Map<string, number>()
    const moduleIds = new Set(modules.map((module) => module.id))
    for (const finding of findings) {
      if (finding.severity !== 'critical') continue
      for (const nodeId of finding.affected_node_ids) {
        if (moduleIds.has(nodeId)) counts.set(nodeId, (counts.get(nodeId) ?? 0) + 1)
      }
    }
    return counts
  }, [findings, modules])

  const layout = useMemo(() => {
    if (!size.width || !size.height) {
      return { nodes: [] as NodeBox[], rows: [] as RowBox[], stageHeight: height }
    }
    if (wrap) {
      const gutter = 22
      const gap = 13
      const cardHeight = 65
      const usable = size.width - gutter * 2
      const columns = Math.max(1, Math.floor((usable + gap) / (108 + gap)))
      const nodes: NodeBox[] = []
      const rows: RowBox[] = []
      let top = 37
      let nextRow = 0
      for (const layer of layerOrder) {
        const group = modules.filter((module) => module.layer === layer)
        if (!group.length) continue
        const count = Math.min(columns, group.length)
        const width = Math.min(186, (usable - gap * (count - 1)) / count)
        const rowCount = Math.ceil(group.length / columns)
        rows.push({
          layer, row: nextRow, top, height: cardHeight, count: group.length,
          loc: group.reduce((sum, module) => sum + module.loc, 0),
        })
        group.forEach((module, index) => {
          const localRow = Math.floor(index / columns)
          nodes.push({
            module,
            x: gutter + (index % columns) * (width + gap),
            y: top + localRow * (cardHeight + gap),
            width,
            height: cardHeight,
            row: nextRow + localRow,
            wide: false,
          })
        })
        top += rowCount * (cardHeight + gap) + 21
        nextRow += rowCount
      }
      return { nodes, rows, stageHeight: Math.max(height, top - 15) }
    }
    const gutter = compact ? 22 : 28
    const top = compact ? 38 : 44
    const bottom = compact ? 15 : 20
    const desiredCard = compact ? 64 : 82
    const cardHeight = Math.max(
      compact ? 52 : 58,
      Math.min(desiredCard, (size.height - top - bottom - 3 * (compact ? 21 : 28)) / 4)
    )
    const rowGap = (size.height - top - bottom - cardHeight * 4) / 3
    const usableWidth = size.width - gutter * 2
    const nodes: NodeBox[] = []
    const rows: RowBox[] = []

    layerOrder.forEach((layer, rowIndex) => {
      const rowModules = modules.filter((module) => module.layer === layer)
      if (!rowModules.length) return
      const rowTop = top + rowIndex * (cardHeight + rowGap)
      const count = rowModules.length
      const isWide = count === 1
      let cardWidth: number
      let gapX: number

      if (isWide) {
        gapX = 0
        cardWidth = Math.min(compact ? 310 : 372, usableWidth * 0.5)
      } else {
        gapX = compact ? 10 : 13
        cardWidth = Math.min(
          compact ? 172 : 186,
          (usableWidth - gapX * (count - 1)) / count
        )
      }
      const totalWidth = cardWidth * count + gapX * Math.max(0, count - 1)
      const startX = (size.width - totalWidth) / 2

      rowModules.forEach((module, index) => {
        nodes.push({
          module,
          x: startX + index * (cardWidth + gapX),
          y: rowTop,
          width: cardWidth,
          height: cardHeight,
          row: rowIndex,
          wide: isWide,
        })
      })

      rows.push({
        layer,
        row: rowIndex,
        top: rowTop,
        height: cardHeight,
        count,
        loc: rowModules.reduce((sum, module) => sum + module.loc, 0),
      })
    })

    return { nodes, rows, stageHeight: height }
  }, [modules, size.width, size.height, compact, height, wrap])

  const boxById = useMemo(() => new Map(layout.nodes.map((box) => [box.module.id, box])), [layout.nodes])

  const portModel = useMemo(() => {
    type PortMember = {
      edgeId: string
      role: 'source' | 'target'
      otherCenter: number
    }
    const members = new Map<string, { box: NodeBox; side: Side; ports: PortMember[] }>()
    const sidesByEdge = new Map<
      string,
      { source: Side; target: Side; route: EdgeGeometry['route'] }
    >()
    function addPort(box: NodeBox, side: Side, port: PortMember) {
      const key = `${box.module.id}:${side}`
      const entry = members.get(key) ?? { box, side, ports: [] }
      entry.ports.push(port)
      members.set(key, entry)
    }

    for (const edge of edges) {
      const source = boxById.get(edge.source_id)
      const target = boxById.get(edge.target_id)
      if (!source || !target) continue
      const sameRow = source.row === target.row
      const rowDelta = target.row - source.row
      let sourceSide: Side
      let targetSide: Side
      let route: EdgeGeometry['route']

      if (sameRow) {
        route = 'side'
        const toRight = target.x + target.width / 2 > source.x + source.width / 2
        sourceSide = toRight ? 'right' : 'left'
        targetSide = toRight ? 'left' : 'right'
      } else if (Math.abs(rowDelta) > 1) {
        route = 'outer'
        sourceSide = rowDelta > 0 ? 'right' : 'left'
        targetSide = rowDelta > 0 ? 'right' : 'left'
      } else if (rowDelta > 0) {
        route = 'vertical'
        sourceSide = 'bottom'
        targetSide = 'top'
      } else {
        route = 'vertical-up'
        sourceSide = 'top'
        targetSide = 'bottom'
      }

      sidesByEdge.set(edge.id, { source: sourceSide, target: targetSide, route })
      const sourceOther =
        sourceSide === 'top' || sourceSide === 'bottom'
          ? target.x + target.width / 2
          : target.y + target.height / 2
      const targetOther =
        targetSide === 'top' || targetSide === 'bottom'
          ? source.x + source.width / 2
          : source.y + source.height / 2

      addPort(source, sourceSide, {
        edgeId: edge.id,
        role: 'source',
        otherCenter: sourceOther,
      })
      addPort(target, targetSide, {
        edgeId: edge.id,
        role: 'target',
        otherCenter: targetOther,
      })
    }

    const positions = new Map<
      string,
      { source?: { x: number; y: number }; target?: { x: number; y: number } }
    >()

    for (const { box, side, ports } of members.values()) {
      ports.sort((a, b) => a.otherCenter - b.otherCenter || a.edgeId.localeCompare(b.edgeId))
      ports.forEach((port, index) => {
        const ratio =
          ports.length === 1 ? 0.5 : 0.24 + (index / (ports.length - 1)) * 0.52
        let x = box.x + box.width / 2
        let y = box.y + box.height / 2
        if (side === 'top' || side === 'bottom') {
          x = box.x + box.width * ratio
          y = side === 'top' ? box.y : box.y + box.height
        } else {
          y = box.y + box.height * ratio
          x = side === 'left' ? box.x : box.x + box.width
        }
        if (!positions.has(port.edgeId)) positions.set(port.edgeId, {})
        const endpoint = positions.get(port.edgeId)!
        if (port.role === 'source') endpoint.source = { x, y }
        else endpoint.target = { x, y }
      })
    }

    return { sidesByEdge, positions }
  }, [edges, boxById])

  const geometries = useMemo<EdgeGeometry[]>(() => {
    const result: EdgeGeometry[] = []
    for (const edge of edges) {
      const source = boxById.get(edge.source_id)
      const target = boxById.get(edge.target_id)
      if (!source || !target) continue
      const sides = portModel.sidesByEdge.get(edge.id)
      const ports = portModel.positions.get(edge.id)
      if (!sides || !ports?.source || !ports?.target) continue
      const { source: sourceSide, target: targetSide, route } = sides
      const sx = ports.source.x
      const sy = ports.source.y
      const tx = ports.target.x
      const ty = ports.target.y
      let c1x = sx
      let c1y = sy
      let c2x = tx
      let c2y = ty

      if (route === 'vertical') {
        const span = Math.abs(ty - sy)
        c1y = sy + span * 0.46
        c2y = ty - span * 0.46
      } else if (route === 'vertical-up') {
        const span = Math.abs(ty - sy)
        c1y = sy - span * 0.46
        c2y = ty + span * 0.46
      } else if (route === 'outer') {
        const outerX = sourceSide === 'right' ? size.width - (compact ? 7 : 10) : compact ? 7 : 10
        c1x = outerX
        c1y = sy + (target.row > source.row ? Math.abs(ty - sy) * 0.12 : -Math.abs(ty - sy) * 0.12)
        c2x = outerX
        c2y = ty
      } else {
        // Same-row edges: a shallow S through the gap, arcing away from the row.
        const forward = targetSide === 'left'
        const span = Math.abs(tx - sx)
        const lift = compact ? 13 : 18
        c1x = sx + span * 0.4
        c1y = sy + (forward ? -lift : lift)
        c2x = tx - span * 0.4
        c2y = ty + (forward ? -lift : lift)
      }

      const mx = 0.125 * sx + 0.375 * c1x + 0.375 * c2x + 0.125 * tx
      const my = 0.125 * sy + 0.375 * c1y + 0.375 * c2y + 0.125 * ty
      result.push({
        edge,
        path: `M ${sx.toFixed(2)} ${sy.toFixed(2)} C ${c1x.toFixed(2)} ${c1y.toFixed(2)}, ${c2x.toFixed(2)} ${c2y.toFixed(2)}, ${tx.toFixed(2)} ${ty.toFixed(2)}`,
        midpoint: { x: mx, y: my },
        tone: edgeTone(edge),
        route,
      })
    }
    return result
  }, [edges, boxById, compact, portModel, size.width])

  const activeNodeId = hoveredNode ?? selectedModuleId ?? null
  const hoveredGeometry = hoveredEdge
    ? geometries.find((geometry) => geometry.edge.id === hoveredEdge.id)
    : null
  const hasFocusedEdges = geometries.some(({ edge }) => focusEdges.has(edge.id))

  const connectedToActive = useMemo(() => {
    if (!activeNodeId) return null
    const set = new Set<string>([activeNodeId])
    for (const edge of edges) {
      if (edge.source_id === activeNodeId) set.add(edge.target_id)
      if (edge.target_id === activeNodeId) set.add(edge.source_id)
    }
    return set
  }, [activeNodeId, edges])

  const hoveredEdgeEndpoints = hoveredEdge
    ? new Set([hoveredEdge.source_id, hoveredEdge.target_id])
    : null

  const activeModule = activeNodeId ? moduleById.get(activeNodeId) : null
  const activeFile = activeNodeId ? files.find((file) => file.id === activeNodeId) : null

  const readout = (() => {
    if (hoveredEdge) {
      const source = moduleById.get(hoveredEdge.source_id)
      const target = moduleById.get(hoveredEdge.target_id)
      const tone = edgeTone(hoveredEdge)
      return (
        <>
          <span className="arch-readout__title">
            {source?.name ?? hoveredEdge.source_id}
            <span className="arch-readout__arrow"> ↓ </span>
            {target?.name ?? hoveredEdge.target_id}
          </span>
          <span className="arch-readout__sep">/</span>
          <span>{hoveredEdge.weight} {tone === 'cochange' ? 'shared commits across file pairs' : 'imports'}</span>
          <span className="arch-readout__sep">/</span>
          <span className={cn('arch-readout__tone', `is-${tone}`)}>{edgeToneLabel(tone)}</span>
          {hoveredEdge.is_intended_mismatch && (
            <>
              <span className="arch-readout__sep">/</span>
              <span>declared architecture mismatch</span>
            </>
          )}
        </>
      )
    }
    if (activeModule) {
      return (
        <>
          <span className="arch-readout__title">{activeModule.name}</span>
          <span className="arch-readout__sep">/</span>
          <span>{formatNumber(activeModule.loc)} LOC</span>
          <span className="arch-readout__sep">/</span>
          <span>{activeModule.file_count} files</span>
          <span className="arch-readout__sep">/</span>
          <span>{activeModule.fan_in} in · {activeModule.fan_out} out</span>
          <span className="arch-readout__sep">/</span>
          <span>churn {activeModule.avg_churn.toFixed(1)}</span>
        </>
      )
    }
    if (activeFile) {
      return (
        <>
          <span className="arch-readout__title">{basename(activeFile.path)}</span>
          <span className="arch-readout__sep">/</span>
          <span>{formatNumber(activeFile.loc)} LOC</span>
          <span className="arch-readout__sep">/</span>
          <span>fan-in {activeFile.fan_in}</span>
          <span className="arch-readout__sep">/</span>
          <span>hotspot {activeFile.hotspot_score}</span>
        </>
      )
    }
    return (
      <>
        <span className="arch-readout__hint">
          {onSelectModule
            ? 'Hover or focus to isolate · select a module to inspect its files'
            : 'Hover to isolate a module’s couplings'}
        </span>
        {selectedModuleId && (
          <>
            <span className="arch-readout__sep">/</span>
          <span className="arch-readout__hint">Select Modules to clear the selection</span>
          </>
        )}
      </>
    )
  })()

  return (
    <div className={cn('arch-map', compact && 'is-compact', wrap && 'is-wrapped')} id={id}>
      <div
        className="arch-stage arch-stage--rows"
        ref={stageRef}
        style={{ height, minHeight: wrap ? layout.stageHeight : undefined }}
        onPointerLeave={() => {
          setHoveredNode(null)
          setHoveredEdge(null)
        }}
      >
        <div className="arch-stage__grid" aria-hidden />
        <div className="arch-stage__reg arch-stage__reg--tl" aria-hidden />
        <div className="arch-stage__reg arch-stage__reg--br" aria-hidden />

        {layout.rows.map((row) => {
          const label = layerLabels[row.layer]
          return (
            <div
              className={cn('arch-band', `arch-band--${row.layer}`)}
              key={row.layer}
              style={{ top: row.top - (compact ? 22 : 26) }}
            >
              <div className="arch-band__head">
                <div className="arch-band__label">
                  {!wrap && <span className="arch-band__index">{label.index}</span>}
                  <span>{label.label}</span>
                  <span className="arch-band__count">
                    {String(row.count).padStart(2, '0')} {row.count === 1 ? 'module' : 'modules'}
                  </span>
                </div>
                <div className="arch-band__meta">
                  <span>{compactNumber(row.loc)} LOC</span>
                </div>
              </div>
              <span className="arch-band__line" aria-hidden />
            </div>
          )
        })}

        <svg
          className="arch-edges"
          width={size.width}
          height={size.height}
          viewBox={`0 0 ${Math.max(size.width, 1)} ${Math.max(size.height, 1)}`}
          aria-hidden
        >
          <defs>
            <marker
              id={`${arrowId}-neutral`}
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="5"
              markerHeight="5"
              markerUnits="userSpaceOnUse"
              orient="auto-start-reverse"
            >
              <path d="M0 0 8 4 0 8z" fill="var(--muted)" />
            </marker>
            <marker
              id={`${arrowId}-accent`}
              viewBox="0 0 8 8"
              refX="7"
              refY="4"
              markerWidth="6.5"
              markerHeight="6.5"
              markerUnits="userSpaceOnUse"
              orient="auto-start-reverse"
            >
              <path d="M0 0 8 4 0 8z" fill="var(--danger)" />
            </marker>
          </defs>

          {geometries.map(({ edge, path, tone, route }) => {
            const isHovered = hoveredEdge?.id === edge.id
            const touchesActive =
              activeNodeId !== null &&
              (edge.source_id === activeNodeId || edge.target_id === activeNodeId)
            const forcedFocus = !hasFocusedEdges || focusEdges.has(edge.id)
            const fadedByNode =
              activeNodeId !== null && !touchesActive && !focusEdges.has(edge.id)
            const fadedByEdge = hoveredEdge !== null && !isHovered
            const dimmed = fadedByNode || fadedByEdge || !forcedFocus
            const marker = tone === 'cycle' || tone === 'layer' ? 'accent' : 'neutral'
            return (
              <g
                key={edge.id}
                className={cn(
                  'arch-edge',
                  `arch-edge--${tone}`,
                  `arch-edge-route--${route}`,
                  dimmed && 'is-dimmed',
                  isHovered && 'is-hovered',
                  touchesActive && 'is-connected',
                  focusEdges.has(edge.id) && 'is-focused'
                )}
              >
                <path
                  d={path}
                  className="arch-edge__line"
                  style={{ strokeWidth: 1 + Math.min(3, Math.log2(Math.max(1, edge.weight)) / 3) }}
                  markerEnd={tone === 'cochange' ? undefined : `url(#${arrowId}-${marker})`}
                  vectorEffect="non-scaling-stroke"
                />
                <path
                  d={path}
                  className="arch-edge__hit"
                  onPointerEnter={() => setHoveredEdge(edge)}
                  onPointerLeave={() => setHoveredEdge(null)}
                />
              </g>
            )
          })}

          {hoveredGeometry && (
            <g
              className="arch-edge-label"
              transform={`translate(${hoveredGeometry.midpoint.x}, ${hoveredGeometry.midpoint.y})`}
              pointerEvents="none"
            >
              <rect x={-31} y={-10} width={62} height={20} rx={3} />
              <text textAnchor="middle" dominantBaseline="central">
                {hoveredGeometry.edge.weight} · {edgeToneLabel(hoveredGeometry.tone)}
              </text>
            </g>
          )}
        </svg>

        {layout.nodes.map((box) => {
          const { module } = box
          const isSelected = selectedModuleId === module.id
          const isHovered = hoveredNode === module.id
          const endpointOfHoveredEdge = hoveredEdgeEndpoints?.has(module.id) ?? false
          const dimmedByNode = connectedToActive !== null && !connectedToActive.has(module.id)
          const dimmedByEdge = hoveredEdgeEndpoints !== null && !endpointOfHoveredEdge
          const focusedByFinding = focusNodeIds?.length ? focusNodes.has(module.id) : true
          const riskCount = criticalByModule.get(module.id) ?? 0
          const tone = healthTone(module.health_score)
          return (
            <button
              type="button"
              key={module.id}
              data-layer={module.layer}
              data-module-id={module.id}
              aria-current={isSelected ? 'location' : undefined}
              className={cn(
                'arch-node',
                box.height < 60 && 'is-short',
                box.wide && 'is-wide',
                isSelected && 'is-selected',
                isHovered && 'is-hovered',
                (dimmedByNode || dimmedByEdge || !focusedByFinding) && !focusNodes.has(module.id) && 'is-dimmed',
                focusNodes.has(module.id) && 'is-focused',
                riskCount > 0 && 'has-critical'
              )}
              style={{
                left: box.x,
                top: box.y,
                width: box.width,
                height: box.height,
              }}
              onPointerEnter={() => setHoveredNode(module.id)}
              onPointerLeave={() => setHoveredNode(null)}
              onFocus={() => setHoveredNode(module.id)}
              onBlur={() => setHoveredNode(null)}
              onClick={() => onSelectModule?.(module.id)}
              aria-label={`${module.name}: ${module.loc} lines, ${module.file_count} files, health ${module.health_score}. ${module.fan_in} inbound and ${module.fan_out} outbound dependencies.`}
            >
              <span className="arch-node__accent" data-health={wrap ? undefined : tone} />
              <span className="arch-node__row">
                <span className="arch-node__name">{module.name}</span>
                <span className="arch-node__health">
                  <span className={cn('health-dot', tone)} />
                  {module.health_score}
                </span>
              </span>
              {!compact && !wrap && <span className="arch-node__full">{module.full_name}</span>}
              <span className="arch-node__row arch-node__row--meta">
                <span>{compactNumber(module.loc)} LOC</span>
                <span>{module.file_count} files</span>
              </span>
              <span className="arch-node__foot">
                <span>{module.fan_in} in</span>
                <span>{module.fan_out} out</span>
                {module.has_archunit_rule && (
                  <span className="arch-node__archunit" title="Covered by an ArchUnit rule">
                    A
                  </span>
                )}
                {riskCount > 0 && (
                  <span
                    className="arch-node__risk"
                    title={`${riskCount} critical finding${riskCount > 1 ? 's' : ''}`}
                  >
                    ⚠ {riskCount}
                  </span>
                )}
              </span>
              <span className="arch-node__meter" aria-hidden>
                <span className={`is-${tone}`} style={{ width: `${module.health_score}%` }} />
              </span>
            </button>
          )
        })}

        {!wrap && <div className="arch-stage__coordinate" aria-hidden>
          checkgtp · MODULE DEPENDENCIES
        </div>}
      </div>

      {showReadout && (
        <div className="arch-readout">
          <div className="arch-legend" aria-label="Edge legend">
            <span className="arch-legend__item">
              <span className="legend-line legend-line--neutral" /> import
            </span>
            <span className="arch-legend__item">
              <span className="legend-line legend-line--cycle" /> cycle
            </span>
            <span className="arch-legend__item">
              <span className="legend-line legend-line--layer" /> layer break
            </span>
            <span className="arch-legend__item">
              <span className="legend-line legend-line--cochange" /> co-change
            </span>
          </div>
          <div className="arch-readout__text" aria-live="polite">
            {readout}
          </div>
        </div>
      )}
    </div>
  )
}

export function MiniEdgeLegend() {
  return (
    <div className="arch-legend arch-legend--bare" aria-label="Edge legend">
      <span className="arch-legend__item">
        <span className="legend-line legend-line--neutral" /> dependency
      </span>
      <span className="arch-legend__item">
        <span className="legend-line legend-line--cycle" /> cycle
      </span>
      <span className="arch-legend__item">
        <span className="legend-line legend-line--layer" /> layer break
      </span>
      <span className="arch-legend__item">
        <span className="legend-line legend-line--cochange" /> hidden co-change
      </span>
    </div>
  )
}
