import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { GraphEdge, Layer } from '../types'
import type { Zone } from '../lib/atlas'
import { aggregateEdges, routeEdges, zoneMapEndpoint, type FlowEdge } from '../lib/edges'
import { cn, compactNumber, formatNumber, healthTone, layerLabels } from '../lib/format'
import { useElementSize } from '../lib/hooks'
import { layoutZones } from '../lib/zoneLayout'
import { EdgeLayer, type DrawnEdge } from './EdgeLayer'

export interface ZoneFindingCount { total: number; critical: number }

const isZoneNode = (id: string) => id.startsWith('zone:')

interface ZoneMapProps {
  zones: Zone[]
  openZones: Layer[]
  edges: GraphEdge[]
  zoneFindings: Map<Layer, ZoneFindingCount>
  criticalByModule: Map<string, number>
  selectedModuleId?: string | null
  focusNodeIds?: string[]
  focusEdgeIds?: string[]
  onToggleZone: (layer: Layer) => void
  onSelectModule: (moduleId: string) => void
}

/**
 * The Atlas "Graph" tab: up to four zone cards with aggregated arrows; zones open in place.
 * Collapsed, only the arrows between zones are drawn. Open, module arrows appear only for the
 * hovered, focused or selected module, and cycle arrows only for the selected one.
 */
export function ZoneMap({
  zones, openZones, edges, zoneFindings, criticalByModule, selectedModuleId, focusNodeIds, focusEdgeIds,
  onToggleZone, onSelectModule,
}: ZoneMapProps) {
  const [ref, size] = useElementSize<HTMLDivElement>()
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)
  const [hoveredEdge, setHoveredEdge] = useState<FlowEdge | null>(null)
  const focusNodes = useMemo(() => new Set(focusNodeIds ?? []), [focusNodeIds])
  const focusEdges = useMemo(() => new Set(focusEdgeIds ?? []), [focusEdgeIds])

  const zoneOfModule = useMemo(() => {
    const map = new Map<string, Layer>()
    for (const zone of zones) for (const module of zone.modules) map.set(module.id, zone.layer)
    return map
  }, [zones])

  const flows = useMemo(() => {
    const open = new Set(openZones)
    const known = new Set(zones.map((zone) => zone.layer))
    return aggregateEdges(edges, (id, hint) => {
      const layer = zoneOfModule.get(id)
      return layer ? zoneMapEndpoint(id, layer, open, known, hint) : null
    })
  }, [edges, openZones, zoneOfModule, zones])

  const metaFor = (zone: Zone) => zoneMeta(zone, zoneFindings.get(zone.layer)?.total ?? 0)
  const layout = useMemo(() => {
    const intra = flows.filter((flow) => !isZoneNode(flow.source) && !isZoneNode(flow.target))
    return layoutZones(zones, openZones, intra.map((f) => ({ source: f.source, target: f.target, weight: f.weight })), size.width, metaFor)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zones, openZones, flows, size.width, zoneFindings])

  const active = hoveredNode ?? selectedModuleId ?? null

  // Only what the user points at: arrows between zone cards always, module arrows for the
  // active module, cycle arrows for the selected one, and the arrows a finding is about.
  const shown = useMemo<DrawnEdge[]>(() => {
    const visible = flows.filter((flow) => {
      if (isZoneNode(flow.source) && isZoneNode(flow.target)) return true
      if (flow.members.some((id) => focusEdges.has(id))) return true
      const touches = (id: string | null | undefined) => id != null && (flow.source === id || flow.target === id)
      return flow.tone === 'cycle' ? touches(selectedModuleId) : touches(active)
    })
    const geometry = new Map(routeEdges(layout.boxes, visible.map((f) => ({ id: f.id, source: f.source, target: f.target })), { flow: layout.flow }).map((g) => [g.id, g]))
    return visible.flatMap((flow) => (geometry.has(flow.id) ? [{ flow, geometry: geometry.get(flow.id)! }] : []))
  }, [layout, flows, focusEdges, selectedModuleId, active])

  // Enter on a zone card replaces it by the frame (Escape does the reverse). The focused element
  // is gone then, so focus follows into the element that took its place, inside the same zone.
  const focusedZone = useRef<string | null>(null)
  useLayoutEffect(() => {
    const layer = focusedZone.current
    const lost = !document.activeElement || document.activeElement === document.body
    if (!layer || !lost) return
    ref.current?.querySelector<HTMLElement>(`[data-zone="${layer}"][data-nav], [data-zone="${layer}"] [data-nav]`)?.focus({ preventScroll: true })
  }, [openZones, ref])

  const label = (id: string) => {
    const layer = id.startsWith('zone:') ? id.slice(5) as Layer : zoneOfModule.get(id)
    const module = zones.flatMap((z) => z.modules).find((m) => m.id === id)
    return module ? module.name : layer ? layerLabels[layer].label : id
  }

  return (
    <div
      className="zone-map"
      ref={ref}
      style={{ height: layout.height }}
      data-flow={layout.flow}
      onPointerLeave={() => { setHoveredNode(null); setHoveredEdge(null) }}
      onFocus={(event) => {
        const zone = (event.target as HTMLElement).closest<HTMLElement>('[data-zone]')?.dataset.zone
        const module = (event.target as HTMLElement).closest<HTMLElement>('[data-module-id]')?.dataset.moduleId
        focusedZone.current = zone ?? (module ? zoneOfModule.get(module) ?? null : null)
      }}
    >
      <div className="zone-map__grid" aria-hidden="true" />
      <EdgeLayer
        width={layout.width}
        height={layout.height}
        edges={shown}
        hoveredId={hoveredEdge?.id}
        focusIds={focusEdges}
        onHover={setHoveredEdge}
        activeNodeId={active}
        hideSkipLabels={layout.flow === 'y'}
        alwaysLabel={(flow) => isZoneNode(flow.source) && isZoneNode(flow.target)}
      />

      {layout.zones.map((zone) => {
        const info = layerLabels[zone.layer]
        const counts = zoneFindings.get(zone.layer) ?? { total: 0, critical: 0 }
        const members = zones.find((z) => z.layer === zone.layer)!
        const style = { left: zone.x, top: zone.y, width: zone.width, height: zone.height }
        const summary = zoneSummary(members)
        const findingText = counts.total ? `${counts.total} ${counts.total === 1 ? 'finding' : 'findings'}` : 'no findings'
        if (!zone.open) {
          const id = `zone:${zone.layer}`
          return (
            <button
              type="button"
              key={zone.layer}
              className={cn('zone-card', active === id && 'is-active')}
              data-layer={zone.layer}
              data-zone={zone.layer}
              data-nav
              aria-expanded="false"
              aria-label={`${info.label} zone: ${summary}, ${findingText}. Expand to show its modules.`}
              style={style}
              onPointerEnter={() => setHoveredNode(id)}
              onPointerLeave={() => setHoveredNode(null)}
              onFocus={() => setHoveredNode(id)}
              onBlur={() => setHoveredNode(null)}
              onClick={() => onToggleZone(zone.layer)}
            >
              <span className="zone-card__index">{info.index}</span>
              <span className="zone-card__name">{info.label}</span>
              <span className="zone-card__meta">{summary}</span>
              <span className={cn('zone-card__findings', counts.critical > 0 && 'has-critical')}>
                {counts.critical > 0 && <span aria-hidden="true">⚠ </span>}{findingText}
              </span>
              <span className="zone-card__tiles" aria-hidden="true">
                {members.modules.slice(0, 40).map((module) => (
                  <span key={module.id} className={cn('zone-tile', `is-${healthTone(module.health_score)}`)} />
                ))}
              </span>
              <span className="zone-card__hint" aria-hidden="true">Open modules ▾</span>
            </button>
          )
        }
        return (
          <div key={zone.layer} className="zone-frame" data-layer={zone.layer} data-zone={zone.layer} style={style}>
            <button
              type="button"
              className="zone-frame__head"
              data-nav
              aria-expanded="true"
              aria-label={`${info.label} zone, expanded: ${summary}. Collapse.`}
              onClick={() => onToggleZone(zone.layer)}
            >
              <span className="zone-card__index">{info.index}</span>
              <span className="zone-frame__name">{info.label}</span>
              <span className="zone-card__hint" aria-hidden="true">Collapse ▴</span>
              <span className="zone-frame__meta">{summary}{counts.total ? ` · ${findingText}` : ''}</span>
            </button>
          </div>
        )
      })}

      {layout.zones.flatMap((zone) => zone.modules.map((box) => {
        const { module } = box
        const tone = healthTone(module.health_score)
        const risk = criticalByModule.get(module.id) ?? 0
        const connected = active != null && active !== module.id &&
          shown.some(({ flow }) => (flow.source === active && flow.target === module.id) || (flow.target === active && flow.source === module.id))
        const dimmed = active != null && active !== module.id && !connected && !focusNodes.has(module.id)
        return (
          <button
            type="button"
            key={module.id}
            className={cn(
              'module-node', selectedModuleId === module.id && 'is-selected',
              dimmed && 'is-dimmed', focusNodes.has(module.id) && 'is-focused', risk > 0 && 'has-critical',
            )}
            data-layer={module.layer}
            data-module-id={module.id}
            data-zoom-key={`module:${module.id}`}
            data-nav
            aria-current={selectedModuleId === module.id ? 'location' : undefined}
            style={{ left: box.x, top: box.y, width: box.width, height: box.height }}
            onPointerEnter={() => setHoveredNode(module.id)}
            onPointerLeave={() => setHoveredNode(null)}
            onFocus={() => setHoveredNode(module.id)}
            onBlur={() => setHoveredNode(null)}
            onClick={() => onSelectModule(module.id)}
            aria-label={`${module.name}: ${formatNumber(module.loc)} lines, ${module.file_count} files, health ${module.health_score}. ${risk ? `${risk} critical findings. ` : ''}Zoom into this module.`}
          >
            <span className="module-node__name">{module.name}</span>
            <span className="module-node__meta">
              <span className={cn('health-dot', tone)} />{module.health_score}
              <span className="module-node__sep">·</span>{compactNumber(module.loc)} LOC
              {risk > 0 && <span className="module-node__risk" title={`${risk} critical`}>⚠ {risk}</span>}
            </span>
          </button>
        )
      }))}

      <ul className="visually-hidden" aria-label="Data flow between zones and modules">
        {shown.map(({ flow }) => (
          <li key={flow.id}>{label(flow.source)} to {label(flow.target)}: {flow.tone === 'http' ? `${flow.weight} HTTP calls` : `${flow.weight} imports`}</li>
        ))}
      </ul>
    </div>
  )
}

export function zoneSummary(zone: Zone): string {
  return `${zone.modules.length} ${zone.modules.length === 1 ? 'module' : 'modules'} · ${compactNumber(zone.loc)} LOC`
}

function zoneMeta(zone: Zone, findings: number): string {
  return `${zoneSummary(zone)}${findings ? ` · ${findings} ${findings === 1 ? 'finding' : 'findings'}` : ''}`
}
