import { useEffect, useMemo, useRef, useState } from 'react'
import type { AtlasLayout, FileInspection, Finding, GraphEdge, Layer, RepoBundle, Route } from '../types'
import { CodeViewer } from '../components/CodeViewer'
import { FileSymbolMap } from '../components/FileSymbolMap'
import { Badge, LayeredOverview } from '../components/LayeredOverview'
import { CLUSTER_NODE_LIMIT, ModuleZoom } from '../components/ModuleZoom'
import { ZoneMap, type ZoneFindingCount } from '../components/ZoneMap'
import { arrowNavigation, ZoomLayer } from '../components/ZoomLayer'
import {
  ArrowLeftIcon,
  ArrowUpRightIcon,
  CloseIcon,
  LayersIcon,
} from '../components/Icons'
import { SeverityMark } from '../components/Primitives'
import { buildZones, clusterFiles, effectiveOpenZones, orderedSymbols, symbolId, toggleZone } from '../lib/atlas'
import { useSource } from '../lib/data'
import {
  basename,
  categoryShort,
  cn,
  dirname,
  formatDelta,
  formatNumber,
  healthTone,
  layerLabels,
  layerOrder,
} from '../lib/format'
import { defaultExpanded } from '../lib/domains'
import { useKeydown } from '../lib/hooks'

interface AtlasPageProps {
  bundle: RepoBundle
  route: Route
  navigate: (route: Route) => void
}

type AtlasTarget = Omit<Route, 'repo' | 'name'>

const KEY_FILES = 5

export function AtlasPage({ bundle, route, navigate }: AtlasPageProps) {
  const { report, summary } = bundle
  const { graph } = report
  const baseRoute = { repo: summary.slug, name: 'atlas' } as const
  const [blastFileId, setBlastFileId] = useState<string | null>(null)
  const [minimapOpen] = useState(() => window.matchMedia('(min-width: 1021px)').matches)
  const selectedFinding = report.findings.find((finding) => finding.id === route.findingId)
  const activeEvidence = Math.min(route.evidenceIndex ?? 0, (selectedFinding?.evidence_refs.length ?? 0) - 1)
  const evidence = selectedFinding?.evidence_refs[activeEvidence]
  const fileById = useMemo(() => new Map(graph.files.map((file) => [file.id, file])), [graph.files])
  const fileByPath = useMemo(() => new Map(graph.files.map((file) => [file.path, file])), [graph.files])
  const moduleById = useMemo(() => new Map(graph.modules.map((module) => [module.id, module])), [graph.modules])
  const zones = useMemo(() => buildZones(graph.modules), [graph.modules])

  // What the inspector shows (it also follows a finding's evidence file) ...
  const selectedFile = (route.fileId ? fileById.get(route.fileId) : undefined) ??
    (evidence ? fileByPath.get(evidence.file_path) : undefined)
  const selectedModule = moduleById.get(selectedFile?.module_id ?? route.moduleId ?? '')
  // ... and which graph level is zoomed into (only what the URL asks for).
  const levelFile = route.fileId ? fileById.get(route.fileId) : undefined
  const levelModule = moduleById.get(levelFile?.module_id ?? route.moduleId ?? '')
  const blastActive = Boolean(selectedFile && blastFileId === selectedFile.id)
  const showModule = Boolean(levelModule && !blastActive)
  const moduleFiles = useMemo(
    () => graph.files.filter((file) => file.module_id === levelModule?.id),
    [graph.files, levelModule?.id],
  )
  const clusters = useMemo(() => clusterFiles(moduleFiles), [moduleFiles])
  const cluster = showModule
    ? clusters.find((group) => group.id === route.cluster) ??
      (levelFile && clusters.length > CLUSTER_NODE_LIMIT
        ? clusters.find((group) => group.files.some((file) => file.id === levelFile.id))
        : undefined)
    : undefined
  const showCluster = Boolean(cluster)
  const showFile = Boolean(showModule && levelFile)

  const inspection: FileInspection | undefined = selectedFile ? report.file_inspections?.[selectedFile.id] : undefined
  const symbols = useMemo(() => orderedSymbols(inspection?.symbols), [inspection])
  const selectedSymbol = symbols.find((symbol) => symbolId(symbol) === route.symbolId)
  const sourcePath = evidence?.file_path ?? selectedFile?.path
  const source = useSource(bundle, sourcePath)
  const graphRegion = useRef<HTMLElement>(null)
  const inspectorRegion = useRef<HTMLElement>(null)
  const sourceRefs = selectedSymbol && sourcePath ? [{
    file_path: sourcePath,
    start_line: selectedSymbol.start_line,
    end_line: selectedSymbol.end_line,
    annotation: selectedSymbol.name,
  }] : evidence ? [evidence] : []
  const relatedFindings = selectedFile ? report.findings.filter((finding) =>
    finding.affected_node_ids.includes(selectedFile.id) ||
    finding.evidence_refs.some((ref) => ref.file_path === selectedFile.path)
  ) : []

  const moduleIds = useMemo(() => new Set(graph.modules.map((module) => module.id)), [graph.modules])
  const moduleEdges: GraphEdge[] = useMemo(
    () => graph.edges.filter((edge) => moduleIds.has(edge.source_id) && moduleIds.has(edge.target_id)),
    [graph.edges, moduleIds],
  )
  const importEdges = moduleEdges.filter((edge) => edge.edge_type === 'import')
  const hasHttp = moduleEdges.some((edge) => edge.edge_type === 'http_call')
  const markedCount = importEdges.filter((edge) =>
    edge.is_cycle || edge.is_layer_violation || edge.is_intended_mismatch
  ).length

  // Findings per module and zone, for the marks on cards and nodes.
  const { zoneFindings, criticalByModule } = useMemo(() => {
    const critical = new Map<string, number>()
    const perZone = new Map<Layer, ZoneFindingCount>()
    for (const finding of report.findings) {
      const modulesHit = new Set<string>()
      for (const id of finding.affected_node_ids) {
        const owner = fileById.get(id)?.module_id ?? id
        if (moduleById.has(owner)) modulesHit.add(owner)
      }
      const layers = new Set<Layer>()
      for (const id of modulesHit) {
        layers.add(moduleById.get(id)!.layer)
        if (finding.severity === 'critical') critical.set(id, (critical.get(id) ?? 0) + 1)
      }
      for (const layer of layers) {
        const entry = perZone.get(layer) ?? { total: 0, critical: 0 }
        entry.total += 1
        if (finding.severity === 'critical') entry.critical += 1
        perZone.set(layer, entry)
      }
    }
    return { zoneFindings: perZone, criticalByModule: critical }
  }, [report.findings, fileById, moduleById])

  // Findings per file, for the badge on file nodes.
  const fileFindings = useMemo(() => {
    const counts = new Map<string, number>()
    for (const finding of report.findings) {
      const hit = new Set<string>()
      for (const id of finding.affected_node_ids) if (fileById.has(id)) hit.add(id)
      for (const ref of finding.evidence_refs) {
        const file = fileByPath.get(ref.file_path)
        if (file) hit.add(file.id)
      }
      for (const id of hit) counts.set(id, (counts.get(id) ?? 0) + 1)
    }
    return counts
  }, [report.findings, fileById, fileByPath])

  const findingModules = new Set(selectedFinding?.affected_node_ids.map((id) => fileById.get(id)?.module_id ?? id))
  if (selectedFinding && selectedModule) findingModules.add(selectedModule.id)
  const findingCrossesModules = findingModules.size > 1 ||
    Boolean(selectedFinding?.affected_edge_ids.some((id) => id.startsWith('mod:') || id.startsWith('http:')))
  const affectedModules = [...new Set(selectedFinding?.affected_node_ids.map((id) => fileById.get(id)?.module_id ?? id) ?? [])]
  const blastZones = blastActive ? (selectedFile?.blast_radius?.modules ?? []).flatMap((id) => moduleById.get(id)?.layer ?? []) : []
  const openZones = effectiveOpenZones(
    [...(route.zones ?? []), ...blastZones],
    levelModule,
    zones,
  )
  // Layers is the start view. A finding between modules and the blast radius are drawn on the
  // zone graph, and links that open zones (`zones=`) predate the tabs and mean the graph.
  const layout: AtlasLayout =
    (selectedFinding && !showModule) || blastActive ? 'graph' : route.layout ?? (route.zones?.length ? 'graph' : 'layers')
  const zoneKinds = new Set(graph.modules.map((module) => module.layer))
  const columnDefault = defaultExpanded.filter((layer) => zoneKinds.has(layer))
  const expandedColumns = (route.cols ?? (columnDefault.length ? columnDefault : layerOrder)).filter((layer) => zoneKinds.has(layer))
  const zoneFocusNodes = blastActive ? selectedFile?.blast_radius?.modules : affectedModules
  const zoneOfCrumb = showModule ? levelModule : undefined
  const showInspector = Boolean(selectedFinding || selectedFile || selectedModule)
  const level = showFile ? 'file' : showCluster ? 'cluster' : showModule ? 'module' : 'zones'
  const health = report.health_scores

  function go(next: AtlasTarget = {}) {
    setBlastFileId(null)
    navigate({
      ...baseRoute,
      layout: route.layout,
      group: route.group,
      findingsOnly: route.findingsOnly,
      domain: route.domain,
      links: route.links,
      cols: route.cols,
      zones: layout === 'graph' && openZones.length ? openZones : undefined,
      ...next,
    })
  }

  /** Controls of the Layers start view; they only exist while no level is zoomed. */
  function layersNav(patch: AtlasTarget) {
    navigate({
      ...baseRoute,
      group: route.group,
      findingsOnly: route.findingsOnly,
      domain: route.domain,
      links: route.links,
      cols: route.cols,
      ...patch,
    })
  }

  function toggleColumn(layer: Layer) {
    const next = new Set(expandedColumns)
    if (next.has(layer)) next.delete(layer)
    else next.add(layer)
    if (!next.size) return
    const ordered = layerOrder.filter((candidate) => next.has(candidate))
    const fallback = columnDefault.length ? columnDefault : layerOrder
    const isDefault = ordered.length === fallback.length && fallback.every((layer) => next.has(layer))
    layersNav({ cols: isDefault ? undefined : ordered })
  }

  const withZone = (layer: Layer) => (openZones.includes(layer) ? openZones : layerOrder.filter((l) => l === layer || openZones.includes(l)))

  function selectModule(moduleId: string) {
    const layer = moduleById.get(moduleId)?.layer
    go({ moduleId, zones: layout === 'graph' ? (layer ? withZone(layer) : openZones) : undefined })
  }

  function openCluster(clusterId: string) {
    if (levelModule) go({ moduleId: levelModule.id, cluster: clusterId })
  }

  function selectFile(fileId: string) {
    const file = fileById.get(fileId)
    if (!file) return
    go({
      moduleId: file.module_id,
      fileId,
      cluster: file.module_id === levelModule?.id ? route.cluster : undefined,
    })
  }

  function selectSymbol(id: string | undefined) {
    if (!levelFile) return
    go({ moduleId: levelFile.module_id, fileId: levelFile.id, cluster: route.cluster, symbolId: id })
  }

  function showFinding(findingId: string, evidenceIndex = 0) {
    const finding = report.findings.find((candidate) => candidate.id === findingId)
    if (!finding) return
    const ref = finding.evidence_refs[evidenceIndex]
    const file = ref ? fileByPath.get(ref.file_path) : undefined
    const owners = new Set(finding.affected_node_ids.map((id) => fileById.get(id)?.module_id ?? id))
    const crosses = owners.size > 1 || finding.affected_edge_ids.some((id) => id.startsWith('mod:') || id.startsWith('http:'))
    const layers = [...owners].flatMap((id) => moduleById.get(id)?.layer ?? [])
    if (crosses && !(route.findingId === findingId && levelModule)) {
      // A finding between modules is shown on the zone map with its zones opened.
      go({
        findingId,
        evidenceIndex,
        layout: 'graph',
        zones: layerOrder.filter((layer) => openZones.includes(layer) || layers.includes(layer)),
      })
      return
    }
    go({
      moduleId: file?.module_id ?? levelModule?.id ?? [...owners][0],
      fileId: file?.id,
      cluster: route.cluster,
      findingId,
      evidenceIndex,
    })
  }

  function zoomOut() {
    if (route.symbolId) selectSymbol(undefined)
    else if (selectedFinding) go({ moduleId: route.moduleId, fileId: route.fileId, cluster: route.cluster })
    else if (levelFile) go({ moduleId: levelFile.module_id, cluster: route.cluster })
    else if (cluster) go({ moduleId: levelModule?.id })
    else if (levelModule) go({})
  }

  useKeydown((event) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return
    const target = event.target as HTMLElement | null
    if (target?.closest('input, select, textarea') || document.body.classList.contains('palette-open')) return
    if (level === 'zones' && !selectedFinding && layout === 'layers') {
      if (route.domain) {
        event.preventDefault()
        layersNav({ domain: undefined, links: undefined })
      }
      return
    }
    if (level === 'zones' && !selectedFinding) {
      // Collapse the zone that holds the focused card.
      const zone = target?.closest<HTMLElement>('[data-zone]')?.dataset.zone as Layer | undefined
      const key = (target as HTMLElement | null)?.dataset?.moduleId
      const layer = zone ?? (key ? moduleById.get(key)?.layer : undefined)
      if (layer && openZones.includes(layer)) {
        event.preventDefault()
        go({ zones: toggleZone(openZones, layer) })
      }
      return
    }
    if (level !== 'zones' || selectedFinding) {
      event.preventDefault()
      zoomOut()
    }
  })

  // Focus follows the zoom: into the new level when it opens, back onto its node when it closes.
  const zoomKey = showFile ? `file:${levelFile?.id}` : showCluster ? `cluster:${cluster?.id}` : showModule ? `module:${levelModule?.id}` : ''
  const previousZoomKey = useRef(zoomKey)
  useEffect(() => {
    const previous = previousZoomKey.current
    previousZoomKey.current = zoomKey
    if (previous === zoomKey) return
    const frame = requestAnimationFrame(() => {
      const stage = graphRegion.current
      if (!stage) return
      if (zoomKey && (!previous || zoomKey.split(':')[0] !== previous.split(':')[0] || previous.length < zoomKey.length)) {
        const layers = stage.querySelectorAll<HTMLElement>('.zoom-layer:not(.is-covered):not(.is-leaving)')
        const top = layers[layers.length - 1]
        const preferred = top?.querySelector<HTMLElement>('[aria-pressed="true"], [aria-current="location"]')
        ;(preferred ?? top?.querySelector<HTMLElement>('[data-nav]'))?.focus({ preventScroll: true })
      } else if (previous) {
        const node = [...stage.querySelectorAll<HTMLElement>('[data-zoom-key]')].find((el) => el.dataset.zoomKey === previous)
        ;(node ?? stage).focus({ preventScroll: true })
      }
    })
    return () => cancelAnimationFrame(frame)
  }, [zoomKey])

  const findingId = selectedFinding?.id
  const previousFinding = useRef(findingId)
  useEffect(() => {
    if (findingId && previousFinding.current !== findingId) inspectorRegion.current?.focus({ preventScroll: true })
    previousFinding.current = findingId
  }, [findingId])

  const crumbCluster = cluster
  const scoreTone = healthTone(health.overall_score)
  const http = report.meta.http_links

  return (
    <main className="page atlas-page atlas-workspace" data-level={level}>
      <header className="atlas-head">
        <div className="atlas-head__copy">
          <h1><strong>{summary.short_name}</strong> <span>Architecture</span></h1>
          <p>
            {zones.length} {zones.length === 1 ? 'zone' : 'zones'} · {formatNumber(graph.modules.length)} modules · {formatNumber(importEdges.length)} dependencies
            {hasHttp && http ? ` · ${formatNumber(http.matched)} HTTP links` : ''} · {formatNumber(markedCount)} flagged
          </p>
        </div>
        <div
          className="atlas-health"
          data-tone={scoreTone}
          title={`Coupling ${health.coupling_score.toFixed(1)} · Cohesion ${health.cohesion_score.toFixed(1)} · Modularity ${health.modularity_score.toFixed(1)} · Evolutionary stability ${health.evolutionary_stability.toFixed(1)}`}
        >
          <span className="atlas-health__label">Overall health</span>
          <strong className="atlas-health__score">{health.overall_score.toFixed(1)}<small>/100</small></strong>
          <span className="atlas-health__delta" aria-label={`${formatDelta(health.deltas.overall_score)} versus the baseline snapshot`}>
            {formatDelta(health.deltas.overall_score)} <span>vs baseline</span>
          </span>
        </div>
      </header>

      {showModule && (
        <details className="atlas-location" open={minimapOpen}>
          <summary>
            <LayersIcon size={16} />
            <span>Repository map</span>
            <strong>{levelModule?.name}</strong>
          </summary>
          <div className="atlas-location__map" aria-label="Repository zones and modules">
            {zones.map((zone) => (
              <div className="atlas-location__row" key={zone.layer}>
                <span>{layerLabels[zone.layer].label}</span>
                <div>
                  {zone.modules.map((module) => (
                    <button
                      key={module.id}
                      type="button"
                      data-layer={zone.layer}
                      title={module.full_name}
                      aria-label={`${module.name} · ${layerLabels[zone.layer].label}`}
                      aria-current={module.id === levelModule?.id ? 'location' : undefined}
                      onClick={() => selectModule(module.id)}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </details>
      )}

      <div className="atlas-toolbar">
        <nav className="atlas-breadcrumb" aria-label="Atlas breadcrumb">
          <button className="atlas-crumb" type="button" onClick={() => go({ zones: undefined })} aria-current={level === 'zones' && !selectedFinding ? 'location' : undefined}>
            {summary.short_name}
          </button>
          {zoneOfCrumb && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">›</span>
            <button className="atlas-crumb" type="button" onClick={() => go({})} data-crumb="zone">
              {layerLabels[zoneOfCrumb.layer].label}
            </button>
          </>}
          {showModule && levelModule && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">›</span>
            <button className="atlas-crumb" type="button" onClick={() => selectModule(levelModule.id)} aria-current={level === 'module' ? 'location' : undefined} data-crumb="module">
              {levelModule.name}
            </button>
          </>}
          {crumbCluster && levelModule && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">›</span>
            <button className="atlas-crumb" type="button" onClick={() => go({ moduleId: levelModule.id, cluster: crumbCluster.id })} aria-current={level === 'cluster' ? 'location' : undefined} data-crumb="cluster">
              {crumbCluster.label}
            </button>
          </>}
          {showFile && levelFile && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">›</span>
            <button className="atlas-crumb" type="button" title={levelFile.path} onClick={() => selectFile(levelFile.id)} aria-current={!selectedSymbol ? 'location' : undefined} data-crumb="file">
              {basename(levelFile.path)}
            </button>
          </>}
          {showFile && selectedSymbol && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">›</span>
            <span className="atlas-crumb" aria-current="location" data-crumb="symbol">{selectedSymbol.name}</span>
          </>}
        </nav>
        {level !== 'zones' && (
          <button type="button" className="text-action text-action--small atlas-zoomout" onClick={zoomOut}>
            <ArrowLeftIcon size={13} /> Zoom out <kbd>Esc</kbd>
          </button>
        )}
      </div>


      {level === 'zones' && (
        <div className="atlas-tools">
          <div className="seg" role="group" aria-label="Start view">
            <button type="button" aria-pressed={layout === 'layers'} onClick={() => layersNav({})}>Layers</button>
            <button type="button" aria-pressed={layout === 'graph'} onClick={() => navigate({ ...baseRoute, layout: 'graph' })}>Graph</button>
          </div>
          {layout === 'layers' && (
            <>
              <div className="seg" role="group" aria-label="Group by">
                <span className="seg__label">Group by</span>
                <button type="button" aria-pressed={(route.group ?? 'domain') === 'domain'} onClick={() => layersNav({ group: undefined, domain: route.domain })}>Domain</button>
                <button type="button" aria-pressed={route.group === 'zone'} onClick={() => layersNav({ group: 'zone', domain: route.domain })}>Zone</button>
              </div>
              <button
                type="button"
                className="chip-toggle"
                aria-pressed={Boolean(route.findingsOnly)}
                onClick={() => layersNav({ findingsOnly: route.findingsOnly ? undefined : true, domain: route.domain })}
              >
                Findings only
              </button>
              <span className="atlas-legend" aria-label="Legend">
                <span className="atlas-legend__item"><i className="lg-line" aria-hidden="true" /> Data flow</span>
                <span className="atlas-legend__item"><i className="lg-line is-selected" aria-hidden="true" /> Selected</span>
                <span className="atlas-legend__item"><Badge count={1} /> Findings</span>
                <span className="atlas-legend__item"><Badge count={2} /> 2 or more</span>
              </span>
            </>
          )}
        </div>
      )}

      {(route.moduleId && !moduleById.get(route.moduleId) || route.fileId && !levelFile || route.symbolId && !selectedSymbol || route.findingId && !selectedFinding) && (
        <p className="atlas-notice" role="status">Part of this selection is unavailable in the current snapshot.</p>
      )}

      <div className={cn('atlas-layout', !showInspector && 'is-solo')}>
        <section ref={graphRegion} tabIndex={-1} className="atlas-stage" aria-label="Architecture graph" data-level={level}>
          <div className={cn('zoom-layer is-base', showModule && 'is-covered')} data-level="zones" data-layout={layout} inert={showModule} onKeyDown={arrowNavigation}>
            {layout === 'layers' ? (
              <LayeredOverview
                modules={graph.modules}
                files={graph.files}
                findings={report.findings}
                edges={graph.edges}
                expanded={expandedColumns}
                group={route.group ?? 'domain'}
                findingsOnly={Boolean(route.findingsOnly)}
                domain={route.domain && graph.modules.some((module) => module.name === route.domain) ? route.domain : undefined}
                links={Boolean(route.links)}
                onToggleColumn={toggleColumn}
                onSelectDomain={(name) => layersNav({ domain: name, links: undefined })}
                onToggleLinks={() => layersNav({ domain: route.domain, links: route.links ? undefined : true })}
                onOpenModule={selectModule}
                onOpenCase={(findingId) => navigate({ repo: summary.slug, name: 'finding', findingId })}
              />
            ) : (
              <ZoneMap
                zones={zones}
                openZones={openZones}
                edges={moduleEdges}
                zoneFindings={zoneFindings}
                criticalByModule={criticalByModule}
                selectedModuleId={showModule ? undefined : selectedModule?.id}
                focusNodeIds={blastActive || (findingCrossesModules && !showModule) ? zoneFocusNodes : undefined}
                focusEdgeIds={selectedFinding?.affected_edge_ids}
                onToggleZone={(layer) => navigate({ ...route, layout: 'graph', zones: toggleZone(openZones, layer) })}
                onSelectModule={selectModule}
              />
            )}
          </div>

          <ZoomLayer show={showModule} originKey={levelModule ? `module:${levelModule.id}` : undefined} covered={showCluster || showFile} level="module" label={`Inside module ${levelModule?.name ?? ''}`}>
            {levelModule && (
              <ModuleZoom
                key={levelModule.id}
                module={levelModule}
                modules={graph.modules}
                files={graph.files}
                edges={graph.edges}
                selectedFileId={levelFile?.id}
                focusNodeIds={selectedFinding?.affected_node_ids}
                focusEdgeIds={selectedFinding?.affected_edge_ids}
                fileFindings={fileFindings}
                onSelectFile={selectFile}
                onOpenCluster={openCluster}
                onOpenModule={selectModule}
              />
            )}
          </ZoomLayer>

          <ZoomLayer show={showCluster} originKey={cluster ? `cluster:${cluster.id}` : undefined} covered={showFile} level="cluster" label={`Inside cluster ${cluster?.label ?? ''}`}>
            {levelModule && cluster && (
              <ModuleZoom
                key={`${levelModule.id}/${cluster.id}`}
                module={levelModule}
                modules={graph.modules}
                files={graph.files}
                edges={graph.edges}
                clusterId={cluster.id}
                selectedFileId={levelFile?.id}
                focusNodeIds={selectedFinding?.affected_node_ids}
                focusEdgeIds={selectedFinding?.affected_edge_ids}
                fileFindings={fileFindings}
                onSelectFile={selectFile}
                onOpenCluster={openCluster}
                onOpenModule={selectModule}
              />
            )}
          </ZoomLayer>

          <ZoomLayer show={showFile} originKey={levelFile ? `file:${levelFile.id}` : undefined} covered={false} level="file" label={`Inside file ${levelFile ? basename(levelFile.path) : ''}`}>
            {levelFile && (
              <FileSymbolMap
                key={levelFile.id}
                file={levelFile}
                symbols={report.file_inspections?.[levelFile.id]?.symbols}
                selectedSymbolId={route.symbolId}
                onSelectSymbol={selectSymbol}
              />
            )}
          </ZoomLayer>
        </section>

        {showInspector && (
          <aside ref={inspectorRegion} tabIndex={-1} className="atlas-inspector" aria-label="Inspector">
            {selectedFinding && (
              <FindingInspector
                finding={selectedFinding}
                activeEvidence={activeEvidence}
                onSelectEvidence={(index) => showFinding(selectedFinding.id, index)}
                onClose={() => go({ moduleId: route.moduleId, fileId: route.fileId, cluster: route.cluster })}
                onOpenCase={() => navigate({ repo: summary.slug, name: 'finding', findingId: selectedFinding.id })}
              />
            )}
            {sourcePath && (
              <div className="atlas-source">
                <CodeViewer
                  filePath={sourcePath}
                  refs={sourceRefs}
                  snippets={source.snippets}
                  highlightLabel={selectedSymbol ? 'definition' : 'cited'}
                  activeIndex={0}
                  loading={source.loading}
                  error={source.error}
                  onRetry={source.retry}
                />
              </div>
            )}
            {selectedFile ? (
              <FileInspector
                file={selectedFile}
                moduleName={selectedModule?.name ?? ''}
                onBack={() => selectModule(selectedFile.module_id)}
                onShowBlastRadius={() => setBlastFileId(blastActive ? null : selectedFile.id)}
                blastActive={blastActive}
                moduleNames={Object.fromEntries(graph.modules.map((module) => [module.id, module.name]))}
                inspection={inspection}
                relatedFindings={relatedFindings}
                onOpenFinding={showFinding}
              />
            ) : selectedModule && (
              <ModuleInspector
                module={selectedModule}
                files={graph.files.filter((file) => file.module_id === selectedModule.id)}
                findings={report.findings}
                onClose={() => go({})}
                onSelectFile={selectFile}
                onOpenFinding={showFinding}
              />
            )}
          </aside>
        )}
      </div>

      <footer className="atlas-foot">
        <span className="atlas-foot__note">Static imports and detected HTTP calls, not runtime traffic.</span>
        <span className={cn('atlas-key', level === 'zones' && layout === 'layers' && 'is-hidden')} aria-label="Arrow legend">
          <span className="atlas-key__item"><span className="legend-line legend-line--import" /> import</span>
          {hasHttp && <span className="atlas-key__item"><span className="legend-line legend-line--http" /> HTTP call</span>}
          <span className="atlas-key__item"><span className="legend-line legend-line--cycle" /> cycle</span>
          <span className="atlas-key__item"><span className="legend-line legend-line--layer" /> layer break</span>
        </span>
        <button
          type="button"
          className="text-action text-action--small"
          onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
        >
          Open findings <ArrowUpRightIcon size={13} />
        </button>
      </footer>
    </main>
  )
}

function FindingInspector({ finding, activeEvidence, onSelectEvidence, onClose, onOpenCase }: {
  finding: Finding
  activeEvidence: number
  onSelectEvidence: (index: number) => void
  onClose: () => void
  onOpenCase: () => void
}) {
  return (
    <section className="atlas-finding" aria-label="Architecture finding">
      <header className="inspector__head">
        <SeverityMark severity={finding.severity} />
        <button type="button" className="toolbar-clear" onClick={onClose}>Close finding <CloseIcon size={12} /></button>
      </header>
      <h2>{finding.title}</h2>
      <h3>Measured facts</h3>
      <ul>{finding.deterministic_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul>
      <h3>Diagnosis</h3>
      <p>{finding.diagnosis}</p>
      <h3>Suggested fix</h3>
      <p>{finding.actionable_fix}</p>
      {finding.evidence_refs.length > 0 && (
        <label className="atlas-evidence">
          <span>Code evidence</span>
          <select value={activeEvidence} onChange={(event) => onSelectEvidence(Number(event.target.value))}>
            {finding.evidence_refs.map((ref, index) => (
              <option key={index} value={index}>{basename(ref.file_path)} · L{ref.start_line}–{ref.end_line}</option>
            ))}
          </select>
        </label>
      )}
      <button type="button" className="text-action text-action--small" onClick={onOpenCase}>Open case <ArrowUpRightIcon size={13} /></button>
    </section>
  )
}

function ModuleInspector({
  module,
  files,
  findings,
  onClose,
  onSelectFile,
  onOpenFinding,
}: {
  module: RepoBundle['report']['graph']['modules'][number]
  files: RepoBundle['report']['graph']['files']
  findings: RepoBundle['report']['findings']
  onClose: () => void
  onSelectFile: (fileId: string) => void
  onOpenFinding: (id: string) => void
}) {
  const sortedFiles = [...files].sort((a, b) => b.hotspot_score - a.hotspot_score).slice(0, KEY_FILES)
  const related = findings.filter((finding) =>
    finding.affected_node_ids.includes(module.id)
  )

  return (
    <div className="inspector inspector--module">
      <header className="inspector__head">
        <span className="eyebrow">Module / {layerLabels[module.layer].label}</span>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Clear selection">
          <CloseIcon size={15} />
        </button>
      </header>
      <div className="inspector__scroll">
        <div className="module-intro">
          <h2>{module.name}</h2>
          <p>{module.full_name}</p>
        </div>

        <div className="module-health">
          <div className="module-health__value">
            <span className={cn('health-dot', healthTone(module.health_score))} />
            {module.health_score}
            <span>/100</span>
          </div>
          <span className="module-health__label">module health</span>
          <div className="module-health__track">
            <span
              className={cn('module-health__fill', `is-${healthTone(module.health_score)}`)}
              style={{ width: `${module.health_score}%` }}
            />
          </div>
        </div>

        <dl className="module-metrics">
          <div>
            <dt>LOC</dt>
            <dd>{formatNumber(module.loc)}</dd>
          </div>
          <div>
            <dt>Files</dt>
            <dd>{module.file_count}</dd>
          </div>
        </dl>

        {related.length > 0 && (
          <div className="module-related">
            <span className="eyebrow">Findings · {related.length}</span>
            {related.map((finding) => (
              <button
                type="button"
                key={finding.id}
                className="module-related__row"
                onClick={() => onOpenFinding(finding.id)}
              >
                <span className="module-related__rank">
                  {String(finding.rank).padStart(2, '0')}
                </span>
                <span>{finding.title}</span>
                <ArrowUpRightIcon size={13} />
              </button>
            ))}
          </div>
        )}

        <div className="module-files">
          <div className="module-files__head">
            <span className="eyebrow">Key files</span>
            <span className="mono">top {sortedFiles.length} of {module.file_count}</span>
          </div>
          {sortedFiles.length ? (
            <div className="module-file-list">
              {sortedFiles.map((file) => (
                <button
                  type="button"
                  key={file.id}
                  className="module-file-row"
                  onClick={() => onSelectFile(file.id)}
                  title={file.path}
                >
                  <span className="module-file-row__top">
                    <span className="module-file-row__name">{basename(file.path)}</span>
                    <span className={cn('health-dot', healthTone(100 - file.hotspot_score))} />
                  </span>
                  <span className="module-file-row__path">{dirname(file.path)}</span>
                  <span className="module-file-row__meta">
                    <span>{formatNumber(file.loc)} LOC</span>
                    <span className="module-file-row__hotspot">
                      <span className="hotspot-label">H</span>
                      {file.hotspot_score}
                    </span>
                    <span
                      className={cn('test-dot', file.has_test_file && 'has-test')}
                      title={file.has_test_file ? 'Has test file' : 'No test file'}
                    />
                  </span>
                  <span className="module-file-row__track" aria-hidden>
                    <span style={{ width: `${file.hotspot_score}%` }} />
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <p className="inspector-empty">No sampled files for this module.</p>
          )}
        </div>

      </div>
    </div>
  )
}

function FileInspector({
  file,
  moduleName,
  onBack,
  onShowBlastRadius,
  blastActive,
  moduleNames,
  inspection,
  relatedFindings,
  onOpenFinding,
}: {
  file: RepoBundle['report']['graph']['files'][number]
  moduleName: string
  onBack: () => void
  onShowBlastRadius: (moduleIds: string[]) => void
  blastActive: boolean
  moduleNames: Record<string, string>
  inspection?: FileInspection
  relatedFindings: RepoBundle['report']['findings']
  onOpenFinding: (id: string) => void
}) {
  const radius = file.blast_radius
  return (
    <div className="inspector inspector--file">
      <header className="inspector__head">
        <button type="button" className="back-link back-link--small" onClick={onBack}>
          <span className="back-link__arrow">←</span> {moduleName}
        </button>
        <span className="file-inspector__tag">file lens</span>
      </header>
      <div className="inspector__scroll">
        <div className="module-intro file-intro">
          <span className="eyebrow">File / {file.language}</span>
          <h2>{basename(file.path)}</h2>
          <p className="file-intro__path">{dirname(file.path)}</p>
        </div>

        <div className="file-hotspot">
          <div className="file-hotspot__head">
            <span className="eyebrow">Hotspot score</span>
            <span className="file-hotspot__value">{file.hotspot_score}</span>
          </div>
          <div className="file-hotspot__track">
            <span style={{ width: `${file.hotspot_score}%` }} />
          </div>
          <span className="file-hotspot__note">
            {file.hotspot_score >= 75
              ? 'High churn and high reach — inspect carefully.'
              : 'Moderate churn; not a primary hotspot.'}
          </span>
        </div>

        {radius && (
          <section className="file-blast" aria-label="Blast radius">
            <div className="file-hotspot__head">
              <span className="eyebrow">Blast radius</span>
              <span className="file-hotspot__value">{formatNumber(radius.files)}</span>
            </div>
            <p className="file-hotspot__note">
              {radius.files === 0
                ? 'Nothing in the analysed code imports this file.'
                : `A change here can ripple into ${formatNumber(radius.files)} file${radius.files === 1 ? '' : 's'} across ${radius.modules.length} module${radius.modules.length === 1 ? '' : 's'} (${radius.direct} import it directly).`}
            </p>
            {radius.modules.length > 0 && (
              <>
                <p className="file-blast__modules">
                  {radius.modules
                    .slice(0, 8)
                    .map((id) => moduleNames[id] ?? id)
                    .join(' · ')}
                  {radius.modules.length > 8 ? ` · +${radius.modules.length - 8}` : ''}
                </p>
                <button
                  type="button"
                  className="primary-button primary-button--wide"
                  aria-pressed={blastActive}
                  onClick={() => onShowBlastRadius(radius.modules)}
                >
                  Highlight on the map
                </button>
              </>
            )}
          </section>
        )}

        <dl className="module-metrics file-metrics">
          <div>
            <dt>LOC</dt>
            <dd>{formatNumber(file.loc)}</dd>
          </div>
          <div>
            <dt>LCOM</dt>
            <dd>{file.lcom.toFixed(2)}</dd>
          </div>
          <div>
            <dt>Fan in</dt>
            <dd>{file.fan_in}</dd>
          </div>
          <div>
            <dt>Fan out</dt>
            <dd>{file.fan_out}</dd>
          </div>
          <div>
            <dt>Churn</dt>
            <dd>{file.churn}</dd>
          </div>
          <div>
            <dt>Tests</dt>
            <dd className={cn(file.has_test_file ? 'is-positive' : 'is-negative')}>
              {file.has_test_file ? 'present' : 'missing'}
            </dd>
          </div>
        </dl>

        <div className="file-related">
          <div className="module-files__head">
            <span className="eyebrow">Cited in</span>
            <span className="mono">{relatedFindings.length}</span>
          </div>
          {relatedFindings.length ? (
            relatedFindings.map((finding) => (
              <button
                type="button"
                key={finding.id}
                className="file-related__row"
                onClick={() => onOpenFinding(finding.id)}
              >
                <span className={cn('file-related__index', `severity-${finding.severity}`)}>
                  {String(finding.rank).padStart(2, '0')}
                </span>
                <span>
                  <span className="file-related__cat">{categoryShort[finding.category]}</span>
                  <span className="file-related__title">{finding.title}</span>
                </span>
                <ArrowUpRightIcon size={14} />
              </button>
            ))
          ) : (
            <p className="inspector-empty">
              This file is not the direct evidence for a finding. Its role is visible in the
              structural footprint above.
            </p>
          )}
        </div>

        {inspection && (
          <>
            {(inspection.imports.length > 0 || inspection.imported_by.length > 0) && (
              <section className="file-blast" aria-label="File dependencies">
                <div className="file-hotspot__head">
                  <span className="eyebrow">Dependencies</span>
                  <span className="mono">
                    {inspection.imports.length} out · {inspection.imported_by.length} in
                  </span>
                </div>
                {inspection.imports.length > 0 && (
                  <p className="file-blast__modules">
                    <strong>Imports:</strong>{' '}
                    {inspection.imports
                      .slice(0, 5)
                      .map((dep) => dep.label)
                      .join(' · ')}
                    {inspection.imports.length > 5 ? ` · +${inspection.imports.length - 5}` : ''}
                  </p>
                )}
                {inspection.imported_by.length > 0 && (
                  <p className="file-blast__modules">
                    <strong>Imported by:</strong>{' '}
                    {inspection.imported_by
                      .slice(0, 5)
                      .map((dep) => dep.label)
                      .join(' · ')}
                    {inspection.imported_by.length > 5
                      ? ` · +${inspection.imported_by.length - 5}`
                      : ''}
                  </p>
                )}
              </section>
            )}

            {inspection.similar_files.length > 0 && (
              <section className="file-blast" aria-label="Semantically similar files">
                <div className="file-hotspot__head">
                  <span className="eyebrow">Similar files</span>
                  <span className="mono">{inspection.similar_files.length}</span>
                </div>
                {inspection.similar_files.slice(0, 4).map((peer) => (
                  <p key={peer.file_id} className="file-blast__modules">
                    <strong>{peer.label}</strong> ({Math.round(peer.similarity * 100)}%) —{' '}
                    {peer.reason}
                  </p>
                ))}
              </section>
            )}

            {inspection.co_changed_with.length > 0 && (
              <section className="file-blast" aria-label="Co-changed files">
                <div className="file-hotspot__head">
                  <span className="eyebrow">Co-changed with</span>
                  <span className="mono">{inspection.co_changed_with.length}</span>
                </div>
                <p className="file-blast__modules">
                  {inspection.co_changed_with
                    .slice(0, 4)
                    .map((p) => `${p.label} (${p.shared_commits}x)`)
                    .join(' · ')}
                </p>
              </section>
            )}

            {inspection.related_docs.length > 0 && (
              <section className="file-blast" aria-label="Related documentation">
                <div className="file-hotspot__head">
                  <span className="eyebrow">Related docs</span>
                  <span className="mono">{inspection.related_docs.length}</span>
                </div>
                {inspection.related_docs.slice(0, 3).map((doc) => (
                  <p key={doc.path} className="file-blast__modules">
                    <strong>{doc.title}</strong> ({doc.path})
                  </p>
                ))}
              </section>
            )}
          </>
        )}
      </div>
      <footer className="inspector__foot">
        <button type="button" className="primary-button primary-button--wide" onClick={onBack}>
          Back to module
          <ArrowLeftIcon size={14} />
        </button>
      </footer>
    </div>
  )
}
