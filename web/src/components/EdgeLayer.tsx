import { useId, useMemo } from 'react'
import { cn } from '../lib/format'
import { edgeLabel, edgeStrokeWidth, labelWidth, spreadLabels, type EdgeGeometry, type FlowEdge } from '../lib/edges'

export interface DrawnEdge {
  flow: FlowEdge
  geometry: EdgeGeometry
}

interface EdgeLayerProps {
  width: number
  height: number
  edges: DrawnEdge[]
  hoveredId?: string | null
  /** Edge ids that stay emphasised (for example the arrows a finding is about). */
  focusIds?: ReadonlySet<string>
  /** Called with the flow edge or null on pointer enter/leave. */
  onHover?: (edge: FlowEdge | null) => void
  /** Edges whose label is always visible; others show it on hover. */
  alwaysLabel?: (edge: FlowEdge) => boolean
  /** Hide edges not touching this endpoint (dimmed instead of removed). */
  activeNodeId?: string | null
  /** Labels of edges that bow around the drawing sit off to the side; hide them when that is cramped. */
  hideSkipLabels?: boolean
}

/**
 * Draws edges for every Atlas level. Imports are single lines with a filled arrowhead, HTTP
 * calls are double lines with an open chevron, so the two read apart without colour.
 */
export function EdgeLayer({
  width, height, edges, hoveredId, focusIds, onHover, alwaysLabel, activeNodeId, hideSkipLabels,
}: EdgeLayerProps) {
  const markerId = useId()
  const hasFocus = edges.some(({ flow }) => flow.members.some((id) => focusIds?.has(id)))
  const hovered = edges.find(({ flow }) => flow.id === hoveredId)
  const labelled = useMemo(
    () => edges.filter(({ flow, geometry }) => (alwaysLabel?.(flow) ?? false) && !(hideSkipLabels && geometry.route === 'skip')),
    [edges, alwaysLabel, hideSkipLabels],
  )
  // Resting labels never overlap each other; a hovered edge shows its label in place on top.
  const labelAt = useMemo(() => spreadLabels(labelled.map(({ flow, geometry }) => ({
    id: flow.id, x: geometry.midpoint.x, y: geometry.midpoint.y, w: labelWidth(edgeLabel(flow)), h: 20,
  }))), [labelled])

  return (
    <svg
      className="flow-edges"
      width={width}
      height={height}
      viewBox={`0 0 ${Math.max(width, 1)} ${Math.max(height, 1)}`}
      aria-hidden="true"
    >
      <defs>
        <marker id={`${markerId}-neutral`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0 8 4 0 8z" fill="var(--edge-neutral)" />
        </marker>
        <marker id={`${markerId}-cycle`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0 8 4 0 8z" fill="var(--danger)" />
        </marker>
        <marker id={`${markerId}-layer`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0 8 4 0 8z" fill="var(--amber)" />
        </marker>
        <marker id={`${markerId}-http`} viewBox="0 0 12 12" refX="10" refY="6" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M1.5 1.5 10 6 1.5 10.5" fill="none" stroke="var(--edge-http)" strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
        </marker>
      </defs>

      {edges.map(({ flow, geometry }) => {
        const touches = activeNodeId != null && (flow.source === activeNodeId || flow.target === activeNodeId)
        const focused = flow.members.some((id) => focusIds?.has(id))
        const isHovered = hoveredId === flow.id
        const dimmed =
          (hasFocus && !focused) ||
          (activeNodeId != null && !touches && !focused) ||
          (hoveredId != null && !isHovered)
        const tone = flow.tone
        const markerKind = tone === 'cochange' ? null : tone === 'neutral' ? 'neutral' : tone
        const fine = !flow.source.startsWith('zone:') && !flow.target.startsWith('zone:')
        const strokeWidth = tone === 'http' ? (fine ? 3.6 : 5) : edgeStrokeWidth(flow.weight)
        return (
          <g
            key={flow.id}
            className={cn(
              'flow-edge', `flow-edge--${tone}`, `flow-edge--${geometry.route}`, fine && 'flow-edge--fine',
              dimmed && 'is-dimmed', isHovered && 'is-hovered', touches && 'is-connected', focused && 'is-focused',
            )}
            data-edge-source={flow.source}
            data-edge-target={flow.target}
            data-weight={flow.weight}
          >
            <path
              d={geometry.path}
              className="flow-edge__line"
              style={{ strokeWidth }}
              markerEnd={markerKind ? `url(#${markerId}-${markerKind})` : undefined}
            />
            {tone === 'http' && <path d={geometry.path} className="flow-edge__core" />}
            <path
              d={geometry.path}
              className="flow-edge__hit"
              onPointerEnter={() => onHover?.(flow)}
              onPointerLeave={() => onHover?.(null)}
            />
          </g>
        )
      })}

      {labelled.filter(({ flow }) => flow.id !== hoveredId).map(({ flow, geometry }) => (
        <EdgeLabel key={flow.id} flow={flow} at={labelAt.get(flow.id) ?? geometry.midpoint} faded={Boolean(hoveredId)} />
      ))}
      {hovered && <EdgeLabel flow={hovered.flow} at={hovered.geometry.midpoint} strong />}
    </svg>
  )
}

function EdgeLabel({ flow, at, strong, faded }: { flow: FlowEdge; at: { x: number; y: number }; strong?: boolean; faded?: boolean }) {
  const text = edgeLabel(flow)
  const w = labelWidth(text)
  return (
    <g
      className={cn('flow-edge-label', `flow-edge-label--${flow.tone}`, strong && 'is-strong', faded && 'is-faded')}
      transform={`translate(${at.x.toFixed(1)}, ${at.y.toFixed(1)})`}
      pointerEvents="none"
    >
      <rect x={-w / 2} y={-10} width={w} height={20} rx={4} />
      <text textAnchor="middle" dominantBaseline="central">{text}</text>
    </g>
  )
}
