import { useMemo, useState } from 'react'
import type { GraphEdge, GraphFile, GraphModule } from '../types'
import { clusterFiles, type FileCluster } from '../lib/atlas'
import { aggregateEdges, routeEdges, type EdgeBox, type FlowEdge } from '../lib/edges'
import { basename, cn, compactNumber, formatNumber, healthTone, layerLabels } from '../lib/format'
import { useElementSize } from '../lib/hooks'
import { layeredLayout, shelfPack, type LayoutNode } from '../lib/layout'
import { EdgeLayer, type DrawnEdge } from './EdgeLayer'

/** More clusters than this: show cluster nodes first, files only after zooming into one. */
export const CLUSTER_NODE_LIMIT = 8
const SUMMARY_SHOWN = 3
/** Files from this score on carry the hotspot tag. */
const HOTSPOT_TAG = 70
const FRAME_HEAD = 34
const FRAME_PAD = 10
const MORE_ID = '__more'

interface ModuleZoomProps {
  module: GraphModule
  modules: GraphModule[]
  files: GraphFile[]
  edges: GraphEdge[]
  clusterId?: string
  selectedFileId?: string | null
  focusNodeIds?: string[]
  focusEdgeIds?: string[]
  /** Findings per file id, for the badge on file nodes. */
  fileFindings?: Map<string, number>
  onSelectFile: (fileId: string) => void
  onOpenCluster: (clusterId: string) => void
  onOpenModule: (moduleId: string) => void
}

interface Stub {
  key: string
  label: string
  count: number
  http: boolean
  target: { kind: 'module' | 'cluster'; id: string } | null
}

/** Nodes grow with LOC; a cluster with few files is drawn larger, as if zoomed in. */
function fileSize(file: GraphFile, maxLoc: number, zoom = 1) {
  const t = Math.sqrt(Math.max(file.loc, 1) / Math.max(maxLoc, 1))
  return { width: Math.round((108 + 40 * t) * zoom), height: Math.round((38 + 20 * t) * zoom) }
}

/**
 * The module level (and the cluster level inside it) of the Atlas: files grouped into titled
 * cluster frames, sized by LOC, with import arrows and the module's outside links as stubs.
 */
export function ModuleZoom({
  module, modules, files, edges, clusterId, selectedFileId, focusNodeIds, focusEdgeIds, fileFindings,
  onSelectFile, onOpenCluster, onOpenModule,
}: ModuleZoomProps) {
  const [canvasRef, size] = useElementSize<HTMLDivElement>()
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)
  const [hoveredEdge, setHoveredEdge] = useState<FlowEdge | null>(null)
  const focusNodes = useMemo(() => new Set(focusNodeIds ?? []), [focusNodeIds])
  const focusEdges = useMemo(() => new Set(focusEdgeIds ?? []), [focusEdgeIds])

  const moduleFiles = useMemo(() => files.filter((file) => file.module_id === module.id), [files, module.id])
  const clusters = useMemo(() => clusterFiles(moduleFiles), [moduleFiles])
  const cluster = clusterId ? clusters.find((candidate) => candidate.id === clusterId) : undefined
  const mode: 'clusters' | 'frames' | 'files' = cluster ? 'files' : clusters.length > CLUSTER_NODE_LIMIT ? 'clusters' : 'frames'
  const missing = Math.max(0, module.file_count - moduleFiles.length)
  const fileIds = useMemo(() => new Set(moduleFiles.map((file) => file.id)), [moduleFiles])
  const clusterOfFile = useMemo(() => {
    const map = new Map<string, string>()
    for (const group of clusters) for (const file of group.files) map.set(file.id, group.id)
    return map
  }, [clusters])
  const maxLoc = Math.max(1, ...moduleFiles.map((file) => file.loc))
  const width = size.width
  const flow: 'x' | 'y' = width >= 720 ? 'x' : 'y'

  const scene = useMemo(() => {
    if (!width) return null
    const visibleFiles = cluster ? cluster.files : moduleFiles
    const visibleIds = new Set(visibleFiles.map((file) => file.id))
    const importEdges = edges.filter((edge) => edge.edge_type !== 'co_change_hidden' && fileIds.has(edge.source_id) && fileIds.has(edge.target_id))
    const pad = 36
    const crossLimit = flow === 'x' ? 640 : Math.max(200, width - pad * 2)

    if (mode === 'files') {
      const zoom = visibleFiles.length <= 6 ? 1.4 : visibleFiles.length <= 12 ? 1.2 : 1
      const nodes: LayoutNode[] = visibleFiles.map((file) => ({ id: file.id, ...fileSize(file, maxLoc, zoom) }))
      const flows = aggregateEdges(importEdges, (id) => (visibleIds.has(id) ? id : null))
      const layout = layeredLayout(nodes, flows.map((f) => ({ source: f.source, target: f.target, weight: f.weight })), { flow, nodeGap: 16, rankGap: 60, padding: pad, maxCross: crossLimit })
      const boxes: EdgeBox[] = layout.nodes.map((n) => ({ id: n.id, x: n.x, y: n.y, width: n.width, height: n.height, rank: n.rank }))
      return { kind: 'files' as const, boxes, routeBoxes: boxes, clusterFlows: [] as FlowEdge[], fileFlows: flows, width: layout.width, height: layout.height, frames: [] as FrameBox[] }
    }

    if (mode === 'clusters') {
      const nodes: LayoutNode[] = clusters.map((group) => ({ id: group.id, width: 176, height: 78 }))
      const flows = aggregateEdges(importEdges, (id) => clusterOfFile.get(id) ?? null)
      const layout = layeredLayout(nodes, flows.map((f) => ({ source: f.source, target: f.target, weight: f.weight })), { flow, nodeGap: 18, rankGap: 64, padding: pad, maxCross: crossLimit })
      const boxes: EdgeBox[] = layout.nodes.map((n) => ({ id: n.id, x: n.x, y: n.y, width: n.width, height: n.height, rank: n.rank }))
      return { kind: 'clusters' as const, boxes, routeBoxes: boxes, clusterFlows: flows, fileFlows: [] as FlowEdge[], width: layout.width, height: layout.height, frames: [] as FrameBox[] }
    }

    // Frames: every cluster is a titled frame holding its files; frames are laid out layered.
    const innerMax = flow === 'x' ? 400 : Math.max(150, width - pad * 2 - FRAME_PAD * 2)
    const groups: Array<{ id: string; label: string; files: GraphFile[]; more: boolean }> = clusters.map((group) => ({ ...group, more: false }))
    if (missing > 0) groups.push({ id: MORE_ID, label: 'Not in this bundle', files: [], more: true })
    const packed = groups.map((group) => {
      const items = group.more
        ? [{ id: MORE_ID, width: 168, height: 44 }]
        : group.files.map((file) => ({ id: file.id, ...fileSize(file, maxLoc) }))
      const pack = shelfPack(items, innerMax, 8)
      return { group, pack, width: Math.max(pack.width + FRAME_PAD * 2, 150), height: pack.height + FRAME_HEAD + FRAME_PAD }
    })
    const clusterFlows = aggregateEdges(importEdges, (id) => clusterOfFile.get(id) ?? null)
    const layout = layeredLayout(
      packed.map((p) => ({ id: p.group.id, width: p.width, height: p.height })),
      clusterFlows.map((f) => ({ source: f.source, target: f.target, weight: f.weight })),
      { flow, nodeGap: 20, rankGap: 64, padding: pad, maxCross: crossLimit },
    )
    const placed = new Map(layout.nodes.map((n) => [n.id, n]))
    const frames: FrameBox[] = []
    const boxes: EdgeBox[] = []
    for (const entry of packed) {
      const at = placed.get(entry.group.id)!
      frames.push({ id: entry.group.id, label: entry.group.label, more: entry.group.more, count: entry.group.more ? missing : entry.group.files.length, loc: entry.group.files.reduce((s, f) => s + f.loc, 0), x: at.x, y: at.y, width: at.width, height: at.height, rank: at.rank })
      for (const item of entry.pack.items) {
        boxes.push({ id: item.id, x: at.x + FRAME_PAD + item.x, y: at.y + FRAME_HEAD + item.y, width: item.width, height: item.height, rank: at.rank })
      }
    }
    // One arrow per pair of clusters (the frames are boxes too); file arrows only for the active file.
    const routeBoxes = [
      ...boxes,
      ...frames.filter((frame) => !frame.more).map((frame) => ({ id: frame.id, x: frame.x, y: frame.y, width: frame.width, height: frame.height, rank: frame.rank })),
    ]
    const fileFlows = aggregateEdges(importEdges, (id) => (fileIds.has(id) ? id : null))
    return { kind: 'frames' as const, boxes, routeBoxes, clusterFlows, fileFlows, width: layout.width, height: layout.height, frames }
  }, [width, flow, mode, cluster, moduleFiles, clusters, clusterOfFile, fileIds, edges, maxLoc, missing])

  const activeId = hoveredNode ?? selectedFileId ?? null

  // One arrow per pair of clusters; arrows between files only for the hovered, focused or
  // selected file (and the arrows a finding is about).
  const drawn = useMemo<DrawnEdge[]>(() => {
    if (!scene) return []
    const visible = [
      ...scene.clusterFlows,
      ...scene.fileFlows.filter((f) => f.source === activeId || f.target === activeId || f.members.some((id) => focusEdges.has(id))),
    ]
    const geometry = new Map(routeEdges(scene.routeBoxes, visible.map((f) => ({ id: f.id, source: f.source, target: f.target })), { flow }).map((g) => [g.id, g]))
    return visible.flatMap((f) => (geometry.has(f.id) ? [{ flow: f, geometry: geometry.get(f.id)! }] : []))
  }, [scene, flow, activeId, focusEdges])

  const boxById = useMemo(() => new Map((scene?.boxes ?? []).map((box) => [box.id, box])), [scene])
  const fileById = useMemo(() => new Map(moduleFiles.map((file) => [file.id, file])), [moduleFiles])
  const scale = scene && width ? Math.min(1, width / scene.width) : 1

  // Outside links as stubs: other modules (module-level edges) and, inside a cluster, sibling clusters.
  const stubs = useMemo(() => {
    const nameCount = new Map<string, number>()
    for (const m of modules) nameCount.set(m.name, (nameCount.get(m.name) ?? 0) + 1)
    // A name that exists in several zones is shown with its id (web:programming, java:programming).
    const names = new Map(modules.map((m) => [m.id, (nameCount.get(m.name) ?? 0) > 1 ? m.id : m.name]))
    const incoming = new Map<string, Stub>()
    const outgoing = new Map<string, Stub>()
    const add = (map: Map<string, Stub>, neighbor: string, http: boolean, weight: number, stub: Stub['target'], label: string) => {
      const key = `${neighbor}|${http}`
      const current = map.get(key)
      if (current) current.count += weight
      else map.set(key, { key, label, count: weight, http, target: stub })
    }
    for (const edge of edges) {
      if (edge.edge_type === 'co_change_hidden' || !names.has(edge.source_id) || !names.has(edge.target_id)) continue
      const http = edge.edge_type === 'http_call'
      if (edge.source_id === module.id && edge.target_id !== module.id) add(outgoing, edge.target_id, http, edge.weight, { kind: 'module', id: edge.target_id }, names.get(edge.target_id)!)
      if (edge.target_id === module.id && edge.source_id !== module.id) add(incoming, edge.source_id, http, edge.weight, { kind: 'module', id: edge.source_id }, names.get(edge.source_id)!)
    }
    if (cluster) {
      const inside = new Set(cluster.files.map((file) => file.id))
      for (const edge of edges) {
        if (edge.edge_type === 'co_change_hidden' || !fileIds.has(edge.source_id) || !fileIds.has(edge.target_id)) continue
        const from = inside.has(edge.source_id)
        const to = inside.has(edge.target_id)
        if (from === to) continue
        const other = clusterOfFile.get(from ? edge.target_id : edge.source_id)
        if (!other) continue
        const label = clusters.find((c) => c.id === other)?.label ?? other
        add(from ? outgoing : incoming, `cluster:${other}`, false, edge.weight, { kind: 'cluster', id: other }, label)
      }
    }
    const rank = (map: Map<string, Stub>) => [...map.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
    return { incoming: rank(incoming), outgoing: rank(outgoing) }
  }, [edges, modules, module.id, cluster, clusters, clusterOfFile, fileIds])

  const info = layerLabels[module.layer]
  const open = (stub: Stub) => {
    if (!stub.target) return
    if (stub.target.kind === 'module') onOpenModule(stub.target.id)
    else onOpenCluster(stub.target.id)
  }

  const levelTitle = cluster ? `${cluster.label}` : module.name

  return (
    <div className="mz" data-mode={mode} data-layer={module.layer}>
      <header className="mz__title">
        <span className="eyebrow">{cluster ? `Inside ${module.name}` : 'Inside module'}</span>
        <h2 className="mz__name">{levelTitle}</h2>
        <span className={cn('mz__zone')} data-layer={module.layer}>{info.label}</span>
        <span className="mz__caption">
          {cluster ? `${cluster.files.length} files` : mode === 'clusters' ? `${clusters.length} clusters` : `${moduleFiles.length} of ${formatNumber(module.file_count)} files shown`}
          <span aria-hidden="true"> · </span>{formatNumber(module.loc)} LOC
          <span aria-hidden="true"> · </span>health {module.health_score}
          {mode !== 'clusters' && <><span aria-hidden="true"> · </span>hover a file to see its links</>}
        </span>
      </header>

      <div className="mz__links" aria-label="Links of this module">
        <LinkLine label="Called by" list={stubs.incoming} onOpen={open} />
        <LinkLine label="Calls" list={stubs.outgoing} onOpen={open} />
      </div>

      <div className="mz__body">
        <div className="mz__canvas" ref={canvasRef} style={{ height: scene ? scene.height * scale : 320 }}>
          {scene && (
            <div className="mz__inner" style={{ width: scene.width, height: scene.height, transform: scale < 1 ? `scale(${scale})` : undefined }}
              onPointerLeave={() => { setHoveredNode(null); setHoveredEdge(null) }}>
              <EdgeLayer
                width={scene.width}
                height={scene.height}
                edges={drawn}
                hoveredId={hoveredEdge?.id}
                focusIds={focusEdges}
                onHover={setHoveredEdge}
                activeNodeId={activeId}
                alwaysLabel={(f) => f.tone === 'http'}
              />

              {scene.kind === 'frames' && scene.frames.map((frame) => (
                <div key={frame.id} className={cn('cluster-frame', frame.more && 'is-more')} style={{ left: frame.x, top: frame.y, width: frame.width, height: frame.height }}>
                  {frame.more ? (
                    <span className="cluster-frame__head is-static">
                      <span className="cluster-frame__title">{frame.label}</span>
                    </span>
                  ) : (
                    <button
                      type="button"
                      className="cluster-frame__head"
                      data-zoom-key={`cluster:${frame.id}`}
                      data-cluster-id={frame.id}
                      data-nav
                      aria-label={`${frame.label}: ${frame.count} files, ${formatNumber(frame.loc)} lines. Zoom into this cluster.`}
                      onClick={() => onOpenCluster(frame.id)}
                    >
                      <span className="cluster-frame__title">{frame.label}</span>
                      <span className="cluster-frame__meta">{frame.count} · {compactNumber(frame.loc)}</span>
                    </button>
                  )}
                </div>
              ))}

              {scene.kind === 'clusters' && clusters.map((group: FileCluster) => {
                const box = boxById.get(group.id)
                if (!box) return null
                const loc = group.files.reduce((s, f) => s + f.loc, 0)
                const worst = Math.max(...group.files.map((f) => f.hotspot_score))
                return (
                  <button
                    type="button"
                    key={group.id}
                    className={cn('cluster-node', activeId === group.id && 'is-active')}
                    data-zoom-key={`cluster:${group.id}`}
                    data-cluster-id={group.id}
                    data-nav
                    style={{ left: box.x, top: box.y, width: box.width, height: box.height }}
                    onPointerEnter={() => setHoveredNode(group.id)}
                    onPointerLeave={() => setHoveredNode(null)}
                    onFocus={() => setHoveredNode(group.id)}
                    onBlur={() => setHoveredNode(null)}
                    onClick={() => onOpenCluster(group.id)}
                    aria-label={`${group.label}: ${group.files.length} files, ${formatNumber(loc)} lines, hottest file ${worst}. Zoom into this cluster.`}
                  >
                    <span className="cluster-node__name">{group.label}</span>
                    <span className="cluster-node__meta">{group.files.length} files · {compactNumber(loc)} LOC</span>
                    <span className="cluster-node__bar" aria-hidden="true"><span className={`is-${healthTone(100 - worst)}`} style={{ width: `${Math.max(8, worst)}%` }} /></span>
                  </button>
                )
              })}

              {scene.kind !== 'clusters' && scene.boxes.map((box) => {
                if (box.id === MORE_ID) {
                  return (
                    <div key={MORE_ID} className="file-node is-more" style={{ left: box.x, top: box.y, width: box.width, height: box.height }}>
                      <span className="file-node__name">+{formatNumber(missing)} more files</span>
                      <span className="file-node__meta">not in bundle</span>
                    </div>
                  )
                }
                const file = fileById.get(box.id)
                if (!file) return null
                const selected = selectedFileId === file.id
                const connected = activeId != null && activeId !== file.id &&
                  drawn.some(({ flow: f }) => (f.source === activeId && f.target === file.id) || (f.target === activeId && f.source === file.id))
                const dimmed = activeId != null && activeId !== file.id && !connected && !focusNodes.has(file.id)
                const hot = file.hotspot_score >= HOTSPOT_TAG
                const findingCount = fileFindings?.get(file.id) ?? 0
                return (
                  <button
                    type="button"
                    key={file.id}
                    className={cn('file-node', selected && 'is-selected', dimmed && 'is-dimmed', focusNodes.has(file.id) && 'is-focused', hot && 'is-hot')}
                    data-layer={module.layer}
                    data-file-id={file.id}
                    data-cluster-id={clusterOfFile.get(file.id)}
                    data-zoom-key={`file:${file.id}`}
                    data-nav
                    aria-current={selected ? 'location' : undefined}
                    title={file.path}
                    style={{ left: box.x, top: box.y, width: box.width, height: box.height }}
                    onPointerEnter={() => setHoveredNode(file.id)}
                    onPointerLeave={() => setHoveredNode(null)}
                    onFocus={() => setHoveredNode(file.id)}
                    onBlur={() => setHoveredNode(null)}
                    onClick={() => onSelectFile(file.id)}
                    aria-label={`${basename(file.path)}: ${formatNumber(file.loc)} lines, hotspot ${file.hotspot_score}${findingCount ? `, ${findingCount} ${findingCount === 1 ? 'finding' : 'findings'}` : ''}. Zoom into this file.`}
                  >
                    <span className="file-node__name">{basename(file.path)}</span>
                    <span className="file-node__meta">
                      {compactNumber(file.loc)} LOC
                      {hot && <span className="file-node__hot" title={`Hotspot score ${file.hotspot_score}`}>H{file.hotspot_score}</span>}
                      {findingCount > 0 && <span className="file-node__flag" title={`${findingCount} ${findingCount === 1 ? 'finding' : 'findings'}`}><span aria-hidden="true">⚠</span> {findingCount}</span>}
                    </span>
                  </button>
                )
              })}
            </div>
          )}
          {!moduleFiles.length && <p className="mz__empty">No files are included for this module in the bundle.</p>}
        </div>
      </div>
    </div>
  )
}

interface FrameBox {
  id: string
  label: string
  more: boolean
  count: number
  loc: number
  x: number
  y: number
  width: number
  height: number
  rank: number
}

/** "Called by: web:programming (214 HTTP) · course (51) · +3": the top three zoom to the neighbour. */
function LinkLine({ label, list, onOpen }: { label: string; list: Stub[]; onOpen: (stub: Stub) => void }) {
  const [all, setAll] = useState(false)
  const shown = all ? list : list.slice(0, SUMMARY_SHOWN)
  const rest = list.length - SUMMARY_SHOWN
  return (
    <p className="mz-line">
      <span className="mz-line__label">{label}:</span>
      {list.length === 0 && <span className="mz-line__none">nothing outside</span>}
      {shown.map((stub, index) => (
        <span key={stub.key} className="mz-line__item">
          {index > 0 && <span className="mz-line__sep" aria-hidden="true"> · </span>}
          <button
            type="button"
            className="mz-link"
            data-nav
            data-stub={stub.target?.id}
            title={`${stub.label}: ${stub.count} ${stub.http ? 'HTTP calls' : 'imports'}`}
            aria-label={`${label} ${stub.label}: ${stub.count} ${stub.http ? 'HTTP calls' : 'imports'}. Zoom to ${stub.label}.`}
            onClick={() => onOpen(stub)}
          >
            {stub.label} <span className="mz-link__count">({compactNumber(stub.count)}{stub.http ? ' HTTP' : ''})</span>
          </button>
        </span>
      ))}
      {rest > 0 && (
        <span className="mz-line__item">
          <span className="mz-line__sep" aria-hidden="true"> · </span>
          <button type="button" className="mz-more" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? 'fewer' : `+${rest}`}
          </button>
        </span>
      )}
    </p>
  )
}
