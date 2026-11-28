import { useMemo } from 'react'
import type { Finding, GraphEdge, GraphFile, GraphModule } from '../types'
import { basename, cn, formatNumber, healthTone, lowerFirst } from '../lib/format'
import { useElementSize } from '../lib/hooks'
import { ArrowUpRightIcon, CycleIcon, FileIcon } from './Icons'

interface FindingTraceProps {
  finding: Finding
  modules: GraphModule[]
  files: GraphFile[]
  edges: GraphEdge[]
  onOpenAtlas: () => void
}

interface TraceGroup {
  module: GraphModule
  files: GraphFile[]
  directModule: boolean
  internalEdges: number
}

interface GroupBox extends TraceGroup {
  x: number
  y: number
  width: number
}

interface TraceEdge {
  edge: GraphEdge
  path: string
  labelX: number
  labelY: number
  tone: 'neutral' | 'cycle' | 'layer' | 'cochange'
  label: string
}

const MULTI_GROUP_TOP = 78
const STAGE_SIDE = 20

export function FindingTrace({ finding, modules, files, edges, onOpenAtlas }: FindingTraceProps) {
  const [stageRef, size] = useElementSize<HTMLDivElement>()
  const moduleById = useMemo(() => new Map(modules.map((module) => [module.id, module])), [modules])
  const fileById = useMemo(() => new Map(files.map((file) => [file.id, file])), [files])

  const trace = useMemo(() => {
    const groups: TraceGroup[] = []
    const groupByModule = new Map<string, TraceGroup>()
    const groupByNode = new Map<string, TraceGroup>()

    const ensureGroup = (module: GraphModule, direct: boolean) => {
      let group = groupByModule.get(module.id)
      if (!group) {
        group = { module, files: [], directModule: direct, internalEdges: 0 }
        groups.push(group)
        groupByModule.set(module.id, group)
      } else if (direct) {
        group.directModule = true
      }
      return group
    }

    for (const id of finding.affected_node_ids) {
      const module = moduleById.get(id)
      if (module) {
        const group = ensureGroup(module, true)
        groupByNode.set(id, group)
        continue
      }
      const file = fileById.get(id)
      if (!file) continue
      const parent = moduleById.get(file.module_id)
      if (!parent) continue
      const group = ensureGroup(parent, false)
      if (!group.files.some((item) => item.id === file.id)) group.files.push(file)
      groupByNode.set(id, group)
    }

    const involvedEdges = finding.affected_edge_ids
      .map((edgeId) => edges.find((edge) => edge.id === edgeId))
      .filter((edge): edge is GraphEdge => Boolean(edge))
      .filter((edge) => groupByNode.has(edge.source_id) && groupByNode.has(edge.target_id))

    const crossEdges = involvedEdges.filter(
      (edge) => groupByNode.get(edge.source_id) !== groupByNode.get(edge.target_id)
    )
    for (const edge of involvedEdges) {
      if (crossEdges.includes(edge)) continue
      const group = groupByNode.get(edge.source_id)
      if (group) group.internalEdges += 1
    }

    return {
      groups,
      groupByNode,
      involvedEdges,
      crossEdges,
    }
  }, [finding, edges, moduleById, fileById])

  const singleGroup = trace.groups.length === 1
  const groupTop = singleGroup ? 28 : MULTI_GROUP_TOP
  const maxFiles = trace.groups.reduce(
    (maximum, group) => Math.max(maximum, group.files.length),
    0
  )
  const hasInternal = trace.groups.some((group) => group.internalEdges > 0)
  const stageHeight = singleGroup
    ? Math.max(150, groupTop + 58 + maxFiles * 21 + (hasInternal ? 24 : 0) + 18)
    : 236

  const layout = useMemo(() => {
    if (!size.width || !trace.groups.length) return [] as GroupBox[]
    const count = trace.groups.length
    const gap = count >= 3 ? 26 : count === 2 ? 54 : 0
    const available = size.width - STAGE_SIDE * 2 - gap * (count - 1)
    const width =
      count === 1
        ? Math.min(570, available)
        : Math.min(count === 2 ? 332 : 286, available / count)
    const totalWidth = width * count + gap * (count - 1)
    const startX = (size.width - totalWidth) / 2
    return trace.groups.map((group, index) => ({
      ...group,
      x: startX + index * (width + gap),
      y: groupTop,
      width,
    }))
  }, [trace.groups, size.width, groupTop])

  const traceEdges = useMemo<TraceEdge[]>(() => {
    if (!layout.length) return []
    const boxByGroup = new Map(layout.map((group) => [group.module.id, group]))
    const nodeToGroup = new Map<string, GroupBox>()
    for (const box of layout) {
      nodeToGroup.set(box.module.id, box)
      for (const file of box.files) nodeToGroup.set(file.id, box)
    }

    const multiple = trace.crossEdges.length > 1
    return trace.crossEdges
      .map((edge, index) => {
        const source = nodeToGroup.get(edge.source_id)
        const target = nodeToGroup.get(edge.target_id)
        if (!source || !target) return null
        const sx = source.x + source.width / 2
        const tx = target.x + target.width / 2
        const sy = MULTI_GROUP_TOP + 1
        const ty = MULTI_GROUP_TOP + 1
        const lift = 38 + (index % 3) * 24 + Math.abs(tx - sx) * 0.012
        const c1x = sx + (tx - sx) * 0.18
        const c2x = sx + (tx - sx) * 0.82
        const c1y = sy - lift
        const c2y = ty - lift
        const sourceLeft = sx < tx
        const side = index % 2 === 0 ? 0.32 : 0.68
        const t = multiple ? (sourceLeft ? side : 1 - side) : 0.5
        const inv = 1 - t
        const labelX =
          inv * inv * inv * sx +
          3 * inv * inv * t * c1x +
          3 * inv * t * t * c2x +
          t * t * t * tx
        const curveY =
          inv * inv * inv * sy +
          3 * inv * inv * t * c1y +
          3 * inv * t * t * c2y +
          t * t * t * ty
        const tone = edge.is_cycle
          ? 'cycle'
          : edge.is_layer_violation
            ? 'layer'
            : edge.edge_type === 'co_change_hidden'
              ? 'cochange'
              : 'neutral'
        return {
          edge,
          path: `M ${sx} ${sy} C ${c1x} ${c1y}, ${c2x} ${c2y}, ${tx} ${ty}`,
          labelX,
          labelY: curveY - 11,
          tone,
          label:
            tone === 'cochange'
              ? `co-change ×${edge.weight}`
              : tone === 'cycle'
                ? `cycle ×${edge.weight}`
                : tone === 'layer'
                  ? `layer break ×${edge.weight}`
                  : `imports ×${edge.weight}`,
        } satisfies TraceEdge
      })
      .filter((edge): edge is TraceEdge => Boolean(edge))
  }, [trace.crossEdges, layout])

  return (
    <section className={cn('trace', singleGroup && 'is-single')}>
      <header className="trace__head">
        <div className="trace__head-left">
          <span className="eyebrow">Traced surface</span>
          <span className="trace__head-meta">
            {finding.affected_node_ids.length} nodes
            <span className="dot-sep">·</span>
            {trace.involvedEdges.length} annotated couplings
            <span className="dot-sep">·</span>
            {finding.evidence_refs.length} source{finding.evidence_refs.length === 1 ? '' : 's'}
          </span>
          <span className="trace__mobile-hint">swipe to explore →</span>
        </div>
        <button type="button" className="text-action text-action--small" onClick={onOpenAtlas}>
          Open in atlas
          <ArrowUpRightIcon size={13} />
        </button>
      </header>

      <div
        className={cn("trace__stage trace__stage--groups", singleGroup && "is-single")}
        ref={stageRef}
        style={{ height: stageHeight }}
      >
        <span className="trace__watermark" aria-hidden>
          {String(finding.rank).padStart(2, '0')}
        </span>
        <div className="trace__grid" aria-hidden />

        {layout.length > 0 && (
          <svg
            className="trace__edges"
            width={size.width}
            height={size.height}
            viewBox={`0 0 ${Math.max(1, size.width)} ${Math.max(1, size.height)}`}
            aria-hidden
          >
            <defs>
              <marker
                id="trace-arrow-neutral"
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="5"
                markerHeight="5"
                orient="auto-start-reverse"
              >
                <path d="M0 0 8 4 0 8z" fill="#9A9486" />
              </marker>
              <marker
                id="trace-arrow-accent"
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="5.5"
                markerHeight="5.5"
                orient="auto-start-reverse"
              >
                <path d="M0 0 8 4 0 8z" fill="#E9562F" />
              </marker>
              <marker
                id="trace-arrow-blue"
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="5"
                markerHeight="5"
                orient="auto-start-reverse"
              >
                <path d="M0 0 8 4 0 8z" fill="#4267C7" />
              </marker>
            </defs>
            {traceEdges.map((traceEdge, index) => (
              <g
                key={`${traceEdge.edge.id}-${index}`}
                className={cn('trace-edge', `trace-edge--${traceEdge.tone}`)}
              >
                <path
                  d={traceEdge.path}
                  className="trace-edge__line"
                  markerEnd={
                    traceEdge.tone === 'cycle' || traceEdge.tone === 'layer'
                      ? 'url(#trace-arrow-accent)'
                      : traceEdge.tone === 'cochange'
                        ? 'url(#trace-arrow-blue)'
                        : 'url(#trace-arrow-neutral)'
                  }
                />
                <g
                  className="trace-edge__label"
                  transform={`translate(${traceEdge.labelX}, ${traceEdge.labelY})`}
                >
                  <rect x={-40} y={-9.5} width={80} height={19} rx={2} />
                  <text textAnchor="middle" dominantBaseline="central">
                    {traceEdge.label}
                  </text>
                </g>
              </g>
            ))}
          </svg>
        )}

        {layout.map((group) => {
          const tone = healthTone(group.module.health_score)
          return (
            <div
              className={cn('trace-group', !group.directModule && 'is-context')}
              key={group.module.id}
              style={{ left: group.x, top: group.y, width: group.width }}
            >
              <div className="trace-group__head">
                <div>
                  <span className="trace-group__kind">
                    {group.directModule ? 'Affected module' : 'Parent module'}
                    <span className="dot-sep">·</span>
                    {lowerFirst(group.module.layer)}
                  </span>
                  <span className="trace-group__title">{group.module.name}</span>
                </div>
                <span className="trace-group__health">
                  <span className={cn('health-dot', tone)} />
                  {group.module.health_score}
                </span>
              </div>

              {group.files.length > 0 && (
                <div className="trace-group__files">
                  {group.files.map((file) => (
                    <div className="trace-file" key={file.id}>
                      <FileIcon size={11} />
                      <span className="trace-file__name" title={file.path}>
                        {basename(file.path)}
                      </span>
                      <span className="trace-file__meta">H{file.hotspot_score}</span>
                    </div>
                  ))}
                </div>
              )}

              {group.internalEdges > 0 && (
                <span className="trace-group__internal">
                  <CycleIcon size={10} />
                  {group.internalEdges} internal coupling
                  {group.internalEdges === 1 ? '' : 's'}
                </span>
              )}

              {group.files.length === 0 && group.internalEdges === 0 && (
                <span className="trace-group__empty">Module boundary only</span>
              )}
            </div>
          )
        })}

        {layout.length === 0 && (
          <div className="trace__empty">No graph nodes are attached to this finding.</div>
        )}
      </div>
      <footer className="trace__foot">
        <span>
          {trace.crossEdges.length
            ? `${trace.crossEdges.length} cross-module coupling${
                trace.crossEdges.length === 1 ? '' : 's'
              } traced`
            : 'Static structure — no cross-module coupling'}
        </span>
        {trace.crossEdges.length > 0 && (
          <span className="trace__foot-key">
            <span className="trace__key-mark" /> arcs return to their origin module
          </span>
        )}
      </footer>
    </section>
  )
}
