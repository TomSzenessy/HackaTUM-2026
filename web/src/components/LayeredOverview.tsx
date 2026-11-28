import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Finding, GraphEdge, GraphFile, GraphModule, Layer } from '../types'
import {
  buildOverview,
  counterpartLinks,
  crossDomainLinks,
  domainSentence,
  findingsByModule,
  overviewOrder,
  zoneFlows,
  type CrossLink,
  type DomainLink,
  type OverviewColumn,
} from '../lib/domains'
import { cn, compactNumber, healthTone, layerLabels, pluralize } from '../lib/format'
import { useMediaQuery } from '../lib/hooks'
import { DomainPanel } from './DomainPanel'

export interface LayeredOverviewProps {
  modules: GraphModule[]
  files: GraphFile[]
  findings: Finding[]
  edges: GraphEdge[]
  expanded: Layer[]
  group: 'domain' | 'zone'
  findingsOnly: boolean
  domain?: string
  links: boolean
  onToggleColumn: (layer: Layer) => void
  onSelectDomain: (name: string | undefined) => void
  onToggleLinks: () => void
  onOpenModule: (moduleId: string) => void
  onOpenCase: (findingId: string) => void
}

type Sized = { w: number; h: number }
type Rect = { left: number; right: number; top: number; bottom: number; cx: number; cy: number }

interface OverlayLink {
  id: string
  from: string
  to: string
  kind: 'counterpart' | 'zone' | 'cross'
  weight: number
  selected: boolean
  title: string
  /** Zone arrows between columns that are not neighbours bow over the columns in between. */
  skip?: boolean
}

const zoneKey = (layer: Layer) => `zone:${layer}`

/**
 * The Atlas start view after the owner's layered sketch: one column per zone, modules as compact
 * rows, same-named modules aligned in one row with a straight arrow between the counterparts.
 * Only those arrows and thin arrows between the column headers are drawn; links between domains
 * appear for the selected domain, on request.
 */
export function LayeredOverview(props: LayeredOverviewProps) {
  const {
    modules, files, findings, edges, expanded, group, findingsOnly, domain, links,
    onToggleColumn, onSelectDomain, onToggleLinks, onOpenModule, onOpenCase,
  } = props
  const phone = useMediaQuery('(max-width: 760px)')
  const [tab, setTab] = useState<Layer | null>(null)
  const perModule = useMemo(() => findingsByModule(findings, files, modules), [findings, files, modules])
  // On a phone one column is shown at a time, so every zone is "open" and aligned domains stay shared.
  const open = phone ? overviewOrder : expanded
  const overview = useMemo(
    () => buildOverview({ modules, files, findings, expanded: open, group, findingsOnly }),
    [modules, files, findings, open, group, findingsOnly],
  )
  const columns = overview.columns
  const activeTab = columns.find((column) => column.layer === tab)?.layer ?? columns[0]?.layer

  const members = useMemo(
    () => (domain ? overviewOrder.flatMap((layer) => modules.filter((m) => m.name === domain && m.layer === layer)) : []),
    [domain, modules],
  )
  const selectedIds = useMemo(() => new Set(members.map((module) => module.id)), [members])
  const counterparts = useMemo(() => counterpartLinks(members, edges), [members, edges])
  const cross = useMemo(() => (domain ? crossDomainLinks(domain, modules, edges) : []), [domain, modules, edges])
  const sentence = domain ? domainSentence(members, counterparts, cross) : ''

  const select = (name: string) => onSelectDomain(name === domain ? undefined : name)

  if (!columns.length) return <p className="lo-empty">No modules in this snapshot.</p>

  return (
    <div className={cn('lo', members.length > 0 && 'has-panel', phone && 'is-phone')} data-grouped={overview.grouped}>
      <div className="lo__main">
        {phone && (
          <div className="lo-tabs" role="tablist" aria-label="Zones">
            {columns.map((column) => (
              <button
                key={column.layer}
                type="button"
                role="tab"
                data-layer={column.layer}
                aria-selected={column.layer === activeTab}
                className="lo-tab"
                onClick={() => setTab(column.layer)}
              >
                <span>{layerLabels[column.layer].label}</span>
                <small>{column.moduleCount}</small>
              </button>
            ))}
          </div>
        )}
        {phone
          ? columns.filter((column) => column.layer === activeTab).map((column) => (
            <PhoneColumn key={column.layer} column={column} perModule={perModule} selected={selectedIds} onSelect={select} />
          ))
          : (
            <Desktop
              overview={overview}
              edges={edges}
              modules={modules}
              perModule={perModule}
              selectedIds={selectedIds}
              members={members}
              domain={domain}
              cross={links ? cross : []}
              onToggleColumn={onToggleColumn}
              onSelect={select}
            />
          )}
      </div>

      {members.length > 0 && domain && (
        <DomainPanel
          name={domain}
          members={members}
          perModule={perModule}
          links={counterparts}
          cross={cross}
          sentence={sentence}
          linksOn={links}
          onToggleLinks={onToggleLinks}
          canShowLinks={!phone}
          onClose={() => onSelectDomain(undefined)}
          onOpenModule={onOpenModule}
          onOpenCase={onOpenCase}
        />
      )}
    </div>
  )
}

// ---- desktop grid ---------------------------------------------------------------------------

function Desktop({
  overview, edges, modules, perModule, selectedIds, members, domain, cross, onToggleColumn, onSelect,
}: {
  overview: ReturnType<typeof buildOverview>
  edges: GraphEdge[]
  modules: GraphModule[]
  perModule: Map<string, Finding[]>
  selectedIds: Set<string>
  members: GraphModule[]
  domain?: string
  cross: CrossLink[]
  onToggleColumn: (layer: Layer) => void
  onSelect: (name: string) => void
}) {
  const { columns, sharedNames } = overview
  const stage = useRef<HTMLDivElement | null>(null)

  const index = new Map(columns.map((column, i) => [column.layer, i]))
  const colOf = (layer: Layer) => (index.get(layer) ?? 0) + 1
  const sharedRow = (name: string) => 3 + sharedNames.indexOf(name)
  const onlyRow = 3 + sharedNames.length
  const tailRow = onlyRow + 1
  const grouped = overview.grouped
  const maxLoc = (column: OverviewColumn) => Math.max(1, ...[...column.shared, ...column.rest, ...column.tail].map((m) => m.loc))

  // Links drawn over the grid: counterparts, column-to-column, and the selection's cross links.
  const specs = useMemo<OverlayLink[]>(() => {
    const out: OverlayLink[] = []
    const open = new Set(columns.filter((column) => column.expanded).map((column) => column.layer))
    for (const name of sharedNames) {
      const group = modules.filter((m) => m.name === name && open.has(m.layer))
        .sort((a, b) => (index.get(a.layer) ?? 0) - (index.get(b.layer) ?? 0))
      const found = counterpartLinks(group, edges)
      const adjacent = new Map<string, DomainLink>()
      for (const link of found) adjacent.set([link.source.id, link.target.id].sort().join('|'), link)
      for (let i = 0; i + 1 < group.length; i += 1) {
        const link = adjacent.get([group[i].id, group[i + 1].id].sort().join('|'))
        if (!link) continue
        out.push({
          id: `cp:${link.source.id}>${link.target.id}`,
          from: link.source.id,
          to: link.target.id,
          kind: 'counterpart',
          weight: link.http * 4 + link.imports,
          selected: name === domain,
          title: `${name}: ${zoneWordOf(link.source.layer)} to ${zoneWordOf(link.target.layer)}`,
        })
      }
    }
    for (const flow of zoneFlows(modules, edges)) {
      if (!index.has(flow.source) || !index.has(flow.target)) continue
      out.push({
        id: `zone:${flow.source}>${flow.target}`,
        from: zoneKey(flow.source),
        to: zoneKey(flow.target),
        kind: 'zone',
        weight: flow.http * 4 + flow.imports,
        selected: false,
        skip: Math.abs((index.get(flow.source) ?? 0) - (index.get(flow.target) ?? 0)) > 1,
        title: `${layerLabels[flow.source].label} to ${layerLabels[flow.target].label}: ${flow.http ? `${flow.http} HTTP calls, ` : ''}${flow.imports} imports`,
      })
    }
    const byId = new Map(modules.map((m) => [m.id, m]))
    for (const link of cross) {
      const mine = members
        .filter((member) => member.id !== link.module.id)
        .sort((a, b) => Math.abs((index.get(a.layer) ?? 0) - (index.get(link.module.layer) ?? 0)) - Math.abs((index.get(b.layer) ?? 0) - (index.get(link.module.layer) ?? 0)))[0]
      if (!mine || !byId.has(link.module.id)) continue
      const end = open.has(link.module.layer) ? link.module.id : zoneKey(link.module.layer)
      const outward = link.out >= link.in
      out.push({
        id: `x:${mine.id}-${link.module.id}`,
        from: outward ? mine.id : end,
        to: outward ? end : mine.id,
        kind: 'cross',
        weight: link.out + link.in,
        selected: true,
        title: `${domain} and ${link.module.name}: ${link.out} out, ${link.in} in`,
      })
    }
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columns, sharedNames, modules, edges, cross, members, domain])

  return (
    <div className="lo-stage" ref={stage}>
      <Overlay stage={stage} specs={specs} version={`${columns.map((c) => `${c.layer}${c.expanded}`).join()}|${sharedNames.join()}|${domain ?? ''}`} />
      <div
        className="lo-grid"
        style={{ gridTemplateColumns: columns.map((column) => (column.expanded ? 'minmax(0, 1fr)' : 'minmax(132px, 0.5fr)')).join(' ') }}
      >
        {columns.map((column) => (
          <div key={`bg-${column.layer}`} className="lo-col" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: `1 / ${tailRow + 1}` }} />
        ))}

        {columns.map((column) => {
          const info = layerLabels[column.layer]
          const text = column.expanded
            ? `${pluralize(column.moduleCount, 'module')} · ${compactNumber(column.loc)} LOC${column.findings ? ` · ${pluralize(column.findings, 'finding')}` : ''}`
            : 'Collapsed'
          return (
            <div key={`head-${column.layer}`} className="lo-cell lo-cell--head" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: 1 }}>
              <button
                type="button"
                className="lo-head"
                data-node={zoneKey(column.layer)}
                data-nav
                data-zone={column.layer}
                aria-expanded={column.expanded}
                aria-label={`${info.label}: ${text}. ${column.expanded ? 'Collapse' : 'Expand'} this column.`}
                onClick={() => onToggleColumn(column.layer)}
              >
                <span className="lo-head__name">{info.label}</span>
                <span className="lo-head__meta">{text}</span>
              </button>
            </div>
          )
        })}

        {grouped && columns.map((column) => column.expanded && column.shared.length > 0 && (
          <div key={`sl-${column.layer}`} className="lo-cell lo-label" style={{ gridColumn: colOf(column.layer), gridRow: 2 }}>Shared domains</div>
        ))}

        {grouped && columns.flatMap((column) => !column.expanded ? [] : column.shared.map((module) => (
          <div key={`sh-${module.id}`} className="lo-cell" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: sharedRow(module.name) }}>
            <Row module={module} findings={perModule.get(module.id)?.length ?? 0} max={maxLoc(column)} selected={selectedIds.has(module.id)} onSelect={onSelect} />
          </div>
        )))}

        {columns.map((column) => {
          if (!column.expanded) {
            return (
              <div key={`only-${column.layer}`} className="lo-cell" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: onlyRow }}>
                <button type="button" className="lo-collapsed" data-nav onClick={() => onToggleColumn(column.layer)}>Click header to expand</button>
              </div>
            )
          }
          if (!column.rest.length) return null
          const label = grouped ? `${layerLabels[column.layer].label} only` : 'Modules'
          return (
            <div key={`only-${column.layer}`} className="lo-cell lo-list" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: onlyRow }}>
              <div className="lo-label">{label}</div>
              {column.rest.map((module) => (
                <Row key={module.id} module={module} findings={perModule.get(module.id)?.length ?? 0} max={maxLoc(column)} selected={selectedIds.has(module.id)} onSelect={onSelect} />
              ))}
            </div>
          )
        })}

        {columns.map((column) => column.expanded && column.tail.length > 0 && (
          <div key={`tail-${column.layer}`} className="lo-cell lo-list lo-tail" data-layer={column.layer} style={{ gridColumn: colOf(column.layer), gridRow: tailRow }}>
            <div className="lo-label">Long tail</div>
            {column.tail.map((module) => (
              <Row key={module.id} module={module} findings={perModule.get(module.id)?.length ?? 0} max={maxLoc(column)} selected={selectedIds.has(module.id)} onSelect={onSelect} />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

const zoneWordOf = (layer: Layer) => layerLabels[layer].label

// ---- one module row ----------------------------------------------------------------------------

function Row({ module, findings, max, selected, onSelect }: {
  module: GraphModule
  findings: number
  max: number
  selected: boolean
  onSelect: (name: string) => void
}) {
  const tone = healthTone(module.health_score)
  return (
    <button
      type="button"
      className={cn('lo-row', selected && 'is-selected')}
      data-layer={module.layer}
      data-module-id={module.id}
      data-node={module.id}
      data-zoom-key={`module:${module.id}`}
      data-nav
      aria-pressed={selected}
      title={module.full_name}
      aria-label={`${module.name}: health ${module.health_score}, ${compactNumber(module.loc)} lines, ${findings ? pluralize(findings, 'finding') : 'no findings'}. ${selected ? 'Selected.' : 'Select to see where it lives.'}`}
      onClick={() => onSelect(module.name)}
    >
      <span className="lo-row__name">{module.name}</span>
      {findings > 0 && <Badge count={findings} />}
      <span className="lo-row__meta">
        <span className={cn('health-dot', tone)} aria-hidden="true" />
        {module.health_score} · {compactNumber(module.loc)} LOC
      </span>
      <span className="lo-row__bar" aria-hidden="true"><i style={{ width: `${Math.max(4, Math.round((module.loc / max) * 100))}%` }} /></span>
    </button>
  )
}

/** Findings badge: the count and a triangle, amber for one finding, red for two or more. */
export function Badge({ count }: { count: number }) {
  return (
    <span className={cn('lo-badge', count > 1 && 'is-many')} title={pluralize(count, 'finding')}>
      <span aria-hidden="true">⚠</span> {count}
    </span>
  )
}

// ---- phone: one column at a time -----------------------------------------------------------------

function PhoneColumn({ column, perModule, selected, onSelect }: {
  column: OverviewColumn
  perModule: Map<string, Finding[]>
  selected: Set<string>
  onSelect: (name: string) => void
}) {
  const max = Math.max(1, ...[...column.shared, ...column.rest, ...column.tail].map((m) => m.loc))
  const section = (label: string, list: GraphModule[]) => list.length > 0 && (
    <div className="lo-list" key={label}>
      <div className="lo-label">{label}</div>
      {list.map((module) => (
        <Row key={module.id} module={module} findings={perModule.get(module.id)?.length ?? 0} max={max} selected={selected.has(module.id)} onSelect={onSelect} />
      ))}
    </div>
  )
  return (
    <div className="lo-phone" data-layer={column.layer}>
      <p className="lo-phone__meta">
        {pluralize(column.moduleCount, 'module')} · {compactNumber(column.loc)} LOC{column.findings ? ` · ${pluralize(column.findings, 'finding')}` : ''}
      </p>
      {section('Shared domains', column.shared)}
      {section(column.shared.length ? `${layerLabels[column.layer].label} only` : 'Modules', column.rest)}
      {section('Long tail', column.tail)}
    </div>
  )
}

// ---- arrows over the grid --------------------------------------------------------------------------

const f1 = (n: number) => n.toFixed(1)

/** SVG arrows on top of the grid, measured from the rendered boxes so rows and arrows always meet. */
function Overlay({ stage, specs, version }: {
  stage: React.RefObject<HTMLDivElement | null>
  specs: OverlayLink[]
  version: string
}) {
  const markerId = useId()
  const [paths, setPaths] = useState<Array<OverlayLink & { d: string }>>([])
  const [box, setBox] = useState<Sized>({ w: 0, h: 0 })
  const last = useRef('')

  const measure = useCallback(() => {
    const root = stage.current
    if (!root) return
    const origin = root.getBoundingClientRect()
    const rects = new Map<string, Rect>()
    for (const node of root.querySelectorAll<HTMLElement>('[data-node]')) {
      const r = node.getBoundingClientRect()
      if (!r.width) continue
      const left = r.left - origin.left
      const top = r.top - origin.top
      rects.set(node.dataset.node!, { left, right: left + r.width, top, bottom: top + r.height, cx: left + r.width / 2, cy: top + r.height / 2 })
    }
    let lanes = 0
    const built = specs.flatMap((spec) => {
      const a = rects.get(spec.from)
      const b = rects.get(spec.to)
      if (!a || !b) return []
      let d: string
      if (spec.skip) {
        // Not neighbours: bow over the columns in between, one lane per arrow.
        const y = Math.min(a.top, b.top) - 8 - lanes * 7
        lanes += 1
        d = `M ${f1(a.cx)} ${f1(a.top)} L ${f1(a.cx)} ${f1(y + 5)} Q ${f1(a.cx)} ${f1(y)} ${f1(a.cx + Math.sign(b.cx - a.cx) * 5)} ${f1(y)} L ${f1(b.cx - Math.sign(b.cx - a.cx) * 5)} ${f1(y)} Q ${f1(b.cx)} ${f1(y)} ${f1(b.cx)} ${f1(y + 5)} L ${f1(b.cx)} ${f1(b.top)}`
      } else if (Math.abs(a.cx - b.cx) < 8) {
        // Same column: bow out to the left and come back in.
        const x0 = a.left
        const x1 = b.left
        const bow = Math.min(46, 18 + Math.abs(b.cy - a.cy) * 0.06)
        d = `M ${f1(x0)} ${f1(a.cy)} C ${f1(x0 - bow)} ${f1(a.cy)}, ${f1(x1 - bow)} ${f1(b.cy)}, ${f1(x1)} ${f1(b.cy)}`
      } else {
        const right = b.cx > a.cx
        const x0 = right ? a.right : a.left
        const x1 = right ? b.left : b.right
        const y0 = spec.kind === 'counterpart' ? (a.cy + b.cy) / 2 : a.cy
        const y1 = spec.kind === 'counterpart' ? y0 : b.cy
        const reach = Math.max(14, Math.abs(x1 - x0) * 0.45)
        const sign = right ? 1 : -1
        d = Math.abs(y0 - y1) < 1
          ? `M ${f1(x0)} ${f1(y0)} L ${f1(x1)} ${f1(y1)}`
          : `M ${f1(x0)} ${f1(y0)} C ${f1(x0 + sign * reach)} ${f1(y0)}, ${f1(x1 - sign * reach)} ${f1(y1)}, ${f1(x1)} ${f1(y1)}`
      }
      return [{ ...spec, d }]
    })
    const signature = `${origin.width}x${origin.height}|${built.map((p) => `${p.id}:${p.d}`).join('|')}`
    if (signature === last.current) return
    last.current = signature
    setBox({ w: origin.width, h: origin.height })
    setPaths(built)
  }, [stage, specs])

  useLayoutEffect(() => { measure() }, [measure, version])
  useEffect(() => {
    const root = stage.current
    if (!root) return
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    for (const child of root.children) observer.observe(child)
    void document.fonts?.ready.then(measure)
    return () => observer.disconnect()
  }, [stage, measure])

  const strokeFor = (weight: number, kind: OverlayLink['kind'], selected: boolean) => {
    const base = kind === 'zone' ? 1.1 : kind === 'cross' ? 1.2 : 1.5
    return base + Math.min(selected ? 2.2 : 1.4, Math.log2(Math.max(1, weight)) / 5)
  }

  return (
    <svg className="lo-edges" width={box.w} height={box.h} aria-hidden="true">
      <defs>
        {(['flow', 'selected', 'zone'] as const).map((kind) => (
          <marker key={kind} id={`${markerId}-${kind}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M0 0 8 4 0 8z" className={`lo-marker lo-marker--${kind}`} />
          </marker>
        ))}
      </defs>
      {paths.map((path) => {
        const kind = path.kind === 'zone' ? 'zone' : path.selected ? 'selected' : 'flow'
        return (
          <g key={path.id} className={cn('lo-edge', `lo-edge--${path.kind}`, path.selected && 'is-selected')}>
            <path d={path.d} className="lo-edge__line" style={{ strokeWidth: strokeFor(path.weight, path.kind, path.selected) }} markerEnd={`url(#${markerId}-${kind})`} />
            {path.kind !== 'cross' && <path d={path.d} className="lo-edge__hit"><title>{path.title}</title></path>}
          </g>
        )
      })}
    </svg>
  )
}
