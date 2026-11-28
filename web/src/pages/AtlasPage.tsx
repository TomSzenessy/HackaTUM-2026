import { useEffect, useMemo, useRef, useState } from 'react'
import type { FileInspection, FileSymbol, Finding, GraphEdge, RepoBundle, Route } from '../types'
import { ArchitectureMap, MiniEdgeLegend } from '../components/ArchitectureMap'
import { CodeViewer } from '../components/CodeViewer'
import { ModuleFileMap } from '../components/ModuleFileMap'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  ArrowUpRightIcon,
  CloseIcon,
  FileIcon,
  LayersIcon,
} from '../components/Icons'
import { SeverityMark } from '../components/Primitives'
import { useSource } from '../lib/data'
import {
  basename,
  categoryShort,
  cn,
  dirname,
  formatNumber,
  healthTone,
  layerLabels,
  layerOrder,
  lowerFirst,
} from '../lib/format'

interface AtlasPageProps {
  bundle: RepoBundle
  route: Route
  navigate: (route: Route) => void
}

function symbolId(symbol: FileSymbol) {
  return `${symbol.kind}:${symbol.start_line}:${symbol.end_line}:${symbol.name}`
}

export function AtlasPage({ bundle, route, navigate }: AtlasPageProps) {
  const { report, summary } = bundle
  const { graph } = report
  const baseRoute = { repo: summary.slug, name: 'atlas' } as const
  const [blastFileId, setBlastFileId] = useState<string | null>(null)
  const [overviewOpen] = useState(() => window.matchMedia('(min-width: 1021px)').matches)
  const selectedFinding = report.findings.find((finding) => finding.id === route.findingId)
  const activeEvidence = Math.min(route.evidenceIndex ?? 0, (selectedFinding?.evidence_refs.length ?? 0) - 1)
  const evidence = selectedFinding?.evidence_refs[activeEvidence]
  const fileById = useMemo(() => new Map(graph.files.map((file) => [file.id, file])), [graph.files])
  const fileByPath = useMemo(() => new Map(graph.files.map((file) => [file.path, file])), [graph.files])
  const selectedFile = (route.fileId ? fileById.get(route.fileId) : undefined) ??
    (evidence ? fileByPath.get(evidence.file_path) : undefined)
  const selectedModuleId = selectedFile?.module_id ?? route.moduleId
  const selectedModule = graph.modules.find((module) => module.id === selectedModuleId)
  const moduleFiles = graph.files.filter((file) => file.module_id === selectedModule?.id)
  const blastActive = Boolean(selectedFile && blastFileId === selectedFile.id)
  const findingModules = new Set(selectedFinding?.affected_node_ids.map((id) =>
    fileById.get(id)?.module_id ?? id
  ))
  if (selectedModule) findingModules.add(selectedModule.id)
  const findingCrossesModules = findingModules.size > 1 ||
    selectedFinding?.affected_edge_ids.some((id) => id.startsWith('mod:'))
  const fileView = Boolean(selectedModule && !blastActive && (
    route.atlasView === 'files' || (route.atlasView !== 'modules' && !findingCrossesModules)
  ))
  const inspection = selectedFile ? report.file_inspections?.[selectedFile.id] : undefined
  const symbols = useMemo(() => {
    const unique = new Map(inspection?.symbols?.map((symbol) => [symbolId(symbol), symbol]))
    return [...unique.values()].sort((a, b) => a.start_line - b.start_line || b.end_line - a.end_line)
  }, [inspection])
  const selectedSymbol = symbols.find((symbol) => symbolId(symbol) === route.symbolId)
  const sourcePath = evidence?.file_path ?? selectedFile?.path
  const source = useSource(bundle, sourcePath)
  const graphRegion = useRef<HTMLElement>(null)
  const inspectorRegion = useRef<HTMLElement>(null)
  const inspectedId = selectedFinding?.id ?? selectedFile?.id
  const graphScope = fileView ? selectedModule?.id : null
  const previousLocation = useRef({ inspectedId, graphScope })

  useEffect(() => {
    const previous = previousLocation.current
    previousLocation.current = { inspectedId, graphScope }
    if (inspectedId && previous.inspectedId !== inspectedId) {
      inspectorRegion.current?.focus({ preventScroll: true })
    } else if (!inspectedId && (
      previous.graphScope !== graphScope || previous.inspectedId
    )) {
      graphRegion.current?.focus({ preventScroll: true })
    }
  }, [inspectedId, graphScope])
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
  const moduleIds = new Set(graph.modules.map((module) => module.id))
  const moduleEdges = graph.edges.filter((edge) =>
    moduleIds.has(edge.source_id) && moduleIds.has(edge.target_id)
  )
  const coChangeByModule = new Map<string, GraphEdge>()
  for (const edge of graph.edges) {
    if (edge.edge_type !== 'co_change_hidden') continue
    const a = fileById.get(edge.source_id)?.module_id
    const b = fileById.get(edge.target_id)?.module_id
    if (!a || !b || a === b) continue
    const [source_id, target_id] = [a, b].sort()
    const id = JSON.stringify(['module-cochange', source_id, target_id])
    const existing = coChangeByModule.get(id)
    if (existing) existing.weight += edge.weight
    else coChangeByModule.set(id, { ...edge, id, source_id, target_id })
  }
  const markedCount = moduleEdges.filter((edge) =>
    edge.is_cycle || edge.is_layer_violation || edge.is_intended_mismatch
  ).length
  const weakest = [...graph.modules].sort((a, b) => a.health_score - b.health_score).slice(0, 4)
  const relatedIds = selectedFinding?.affected_node_ids ?? []
  const affectedModules = [...new Set(relatedIds.map((id) => fileById.get(id)?.module_id ?? id))]

  function open(next: Omit<Route, 'repo' | 'name'> = {}) {
    setBlastFileId(null)
    navigate({ ...baseRoute, ...next })
  }

  function selectModule(moduleId: string) {
    open({ moduleId, atlasView: 'files' })
  }

  function selectFile(fileId: string) {
    open({ moduleId: fileById.get(fileId)?.module_id, fileId, atlasView: 'files' })
  }

  function showFinding(findingId: string, evidenceIndex = 0) {
    const finding = report.findings.find((candidate) => candidate.id === findingId)
    if (!finding) return
    const ref = finding.evidence_refs[evidenceIndex]
    const file = ref ? fileByPath.get(ref.file_path) : undefined
    open({
      moduleId: file?.module_id ?? selectedModule?.id,
      fileId: file?.id,
      findingId,
      evidenceIndex,
      atlasView: route.findingId === findingId ? route.atlasView : undefined,
    })
  }

  return (
    <main className="page atlas-page atlas-workspace">
      <header className="atlas-head">
        <div className="atlas-head__copy">
          <h1>Architecture atlas</h1>
          <p>{summary.short_name} · {formatNumber(graph.modules.length)} modules · {formatNumber(moduleEdges.length)} dependencies · {formatNumber(markedCount)} flagged</p>
        </div>
        <details className="atlas-location" open={overviewOpen}>
          <summary>
            <LayersIcon size={16} />
            <span>Repository map</span>
            <strong>{selectedModule?.name ?? 'All modules'}</strong>
          </summary>
          <div className="atlas-location__map" aria-label="Repository modules">
            {layerOrder.map((layer) => {
              const modules = graph.modules.filter((module) => module.layer === layer)
              if (!modules.length) return null
              return (
                <div className="atlas-location__row" key={layer}>
                  <span>{layerLabels[layer].label}</span>
                  <div>
                    {modules.map((module) => (
                      <button
                        key={module.id}
                        type="button"
                        data-layer={layer}
                        title={module.full_name}
                        aria-label={`${module.name} · ${layerLabels[layer].label}`}
                        aria-current={module.id === selectedModule?.id ? 'location' : undefined}
                        onClick={() => selectModule(module.id)}
                      />
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        </details>
      </header>

      <div className="atlas-toolbar">
        <nav className="atlas-breadcrumb" aria-label="Atlas breadcrumb">
          <button className="atlas-crumb" type="button" onClick={() => open()} aria-current={!selectedModule ? 'location' : undefined}>
            {summary.short_name}
          </button>
          {selectedModule && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">/</span>
            <button className="atlas-crumb" type="button" onClick={() => selectModule(selectedModule.id)} aria-current={!selectedFile ? 'location' : undefined}>
              {selectedModule.name}
            </button>
          </>}
          {sourcePath && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">/</span>
            {selectedFile ? (
              <button className="atlas-crumb" type="button" title={sourcePath} onClick={() => selectFile(selectedFile.id)} aria-current={!selectedSymbol ? 'location' : undefined}>
                {basename(sourcePath)}
              </button>
            ) : <span aria-current="location">{basename(sourcePath)}</span>}
          </>}
          {selectedSymbol && <>
            <span className="atlas-breadcrumb__slash" aria-hidden="true">/</span>
            <span className="atlas-crumb" aria-current="location">{selectedSymbol.name}</span>
          </>}
        </nav>
        <div className="atlas-controls">
          <div className="segmented" role="group" aria-label="Atlas view">
            <button
              type="button"
              className={cn(!fileView && 'is-active')}
              aria-pressed={!fileView}
              onClick={() => {
                if (selectedFinding) open({
                  moduleId: selectedModule?.id,
                  fileId: selectedFile?.id,
                  findingId: selectedFinding.id,
                  evidenceIndex: route.evidenceIndex,
                  atlasView: 'modules',
                })
                else open()
              }}
            >
              <LayersIcon size={13} /> Modules
            </button>
            <button
              type="button"
              className={cn(fileView && 'is-active')}
              aria-pressed={fileView}
              disabled={!selectedModule}
              onClick={() => {
                if (!selectedModule) return
                if (selectedFile) open({
                  moduleId: selectedModule.id,
                  fileId: selectedFile.id,
                  symbolId: route.symbolId,
                  findingId: route.findingId,
                  evidenceIndex: route.evidenceIndex,
                  atlasView: 'files',
                })
                else selectModule(selectedModule.id)
              }}
            >
              <FileIcon size={13} /> Files
            </button>
          </div>
        </div>
      </div>

      {(route.moduleId && !selectedModule || route.fileId && !selectedFile || route.symbolId && !selectedSymbol || route.findingId && !selectedFinding) && (
        <p className="atlas-notice" role="status">Part of this selection is unavailable in the current snapshot.</p>
      )}

      <div className="atlas-layout">
        <section ref={graphRegion} tabIndex={-1} className={cn('atlas-stage', fileView && 'is-file-view')} aria-label="Dependency graph">
          {fileView && selectedModule ? (
            <>
              <ModuleFileMap
                module={selectedModule}
                files={graph.files}
                edges={graph.edges}
                selectedFileId={selectedFile?.id}
                focusNodeIds={selectedFinding?.affected_node_ids}
                focusEdgeIds={selectedFinding?.affected_edge_ids}
                onSelectFile={selectFile}
                height={520}
              />
              <MiniEdgeLegend />
            </>
          ) : (
            <div className="atlas-graph-scroll" tabIndex={0} aria-label="Scrollable module graph">
                <ArchitectureMap
                  modules={graph.modules}
                  edges={[...moduleEdges, ...coChangeByModule.values()]}
                  findings={report.findings}
                  selectedModuleId={selectedModule?.id}
                  onSelectModule={selectModule}
                  focusNodeIds={blastActive ? selectedFile?.blast_radius?.modules : affectedModules}
                  focusEdgeIds={selectedFinding?.affected_edge_ids}
                  height={520}
                  wrap
                />
            </div>
          )}
        </section>

        <aside ref={inspectorRegion} tabIndex={-1} className="atlas-inspector" aria-label="Inspector">
          {selectedFinding && (
            <FindingInspector
              finding={selectedFinding}
              activeEvidence={activeEvidence}
              onSelectEvidence={(index) => showFinding(selectedFinding.id, index)}
              onClose={() => selectedFile ? selectFile(selectedFile.id) : open()}
              onOpenCase={() => navigate({ repo: summary.slug, name: 'finding', findingId: selectedFinding.id })}
            />
          )}
          {sourcePath && (
            <div className="atlas-source">
              {!selectedFinding && selectedFile && (
                <div className="atlas-symbols">
                  {symbols.length > 0 ? (
                    <label>
                      <span>Jump to a definition</span>
                      <select
                        value={selectedSymbol ? symbolId(selectedSymbol) : ''}
                        onChange={(event) => open({
                          moduleId: selectedFile.module_id,
                          fileId: selectedFile.id,
                          symbolId: event.target.value || undefined,
                          atlasView: 'files',
                        })}
                      >
                        <option value="">Whole file</option>
                        {symbols.map((symbol) => (
                          <option key={symbolId(symbol)} value={symbolId(symbol)}>
                            {symbol.name} · {symbol.kind} · L{symbol.start_line}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : <p>{inspection?.symbols ? 'No functions or classes detected.' : 'Symbol data is unavailable for this file.'}</p>}
                </div>
              )}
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
          ) : selectedModule ? (
            <ModuleInspector
              module={selectedModule}
              files={moduleFiles}
              findings={report.findings}
              onClose={() => open()}
              onUnfold={() => selectModule(selectedModule.id)}
              onSelectFile={selectFile}
              onOpenFinding={showFinding}
            />
          ) : !selectedFinding && (
            <GuideInspector modules={weakest} findings={report.findings} onSelectModule={selectModule} />
          )}
        </aside>
      </div>

      <footer className="atlas-foot">
        <span>Static import dependencies and Git co-change.</span>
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

function GuideInspector({
  modules,
  findings,
  onSelectModule,
}: {
  modules: RepoBundle['report']['graph']['modules']
  findings: RepoBundle['report']['findings']
  onSelectModule: (id: string) => void
}) {
  return (
    <div className="inspector inspector--guide">
      <header className="inspector__head">
        <span className="eyebrow">Inspector</span>
        <span className="mono muted">no selection</span>
      </header>
      <div className="inspector__scroll">
        <div className="guide-intro">
          <h2>Inspect the graph</h2>
          <p>
            Select a module to explore its files. Arrow direction follows imports.
            Thicker lines show more imports between two modules.
          </p>
        </div>

        <div className="guide-key">
          <div className="guide-key__row">
            <span className="guide-key__node">
              <span className="health-dot good" />
            </span>
            <span>
              <strong>Node</strong>
              health dot, LOC and fan-in / out
            </span>
          </div>
          <div className="guide-key__row">
            <span className="guide-key__line guide-key__line--cycle" />
            <span>
              <strong>Cycle</strong>
              reciprocal import path
            </span>
          </div>
          <div className="guide-key__row">
            <span className="guide-key__line guide-key__line--layer" />
            <span>
              <strong>Layer break</strong>
              skips a declared boundary
            </span>
          </div>
          <div className="guide-key__row">
            <span className="guide-key__line guide-key__line--cochange" />
            <span>
              <strong>Co-change</strong>
              shared Git history
            </span>
          </div>
        </div>

        <div className="guide-weakest">
          <div className="guide-weakest__head">
            <span className="eyebrow">Lowest health</span>
            <span className="mono">open</span>
          </div>
          {modules.map((module) => (
            <button
              type="button"
              key={module.id}
              className="weak-module"
              onClick={() => onSelectModule(module.id)}
            >
              <span className={cn('health-dot', healthTone(module.health_score))} />
              <span className="weak-module__name">{module.name}</span>
              <span className="weak-module__layer">{lowerFirst(module.layer)}</span>
              <span className="weak-module__score">{module.health_score}</span>
              <ArrowUpRightIcon size={13} />
            </button>
          ))}
        </div>

        <div className="guide-note">
          <SeverityMark severity="critical" withLabel={false} />
          <span>
            {findings.filter((finding) => finding.severity === 'critical').length} critical
            finding
            {findings.filter((finding) => finding.severity === 'critical').length === 1 ? '' : 's'}{' '}
            in this snapshot. Critical nodes are marked with a count.
          </span>
        </div>
      </div>
    </div>
  )
}

function ModuleInspector({
  module,
  files,
  findings,
  onClose,
  onUnfold,
  onSelectFile,
  onOpenFinding,
}: {
  module: RepoBundle['report']['graph']['modules'][number]
  files: RepoBundle['report']['graph']['files']
  findings: RepoBundle['report']['findings']
  onClose: () => void
  onUnfold: () => void
  onSelectFile: (fileId: string) => void
  onOpenFinding: (id: string) => void
}) {
  const sortedFiles = [...files].sort((a, b) => b.hotspot_score - a.hotspot_score)
  const related = findings.filter((finding) =>
    finding.affected_node_ids.includes(module.id)
  )

  return (
    <div className="inspector inspector--module">
      <header className="inspector__head">
        <span className="eyebrow">Module / {lowerFirst(module.layer)}</span>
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
          <div>
            <dt>Fan in / out</dt>
            <dd>{module.fan_in} / {module.fan_out}</dd>
          </div>
          <div>
            <dt>Avg. churn</dt>
            <dd>{module.avg_churn.toFixed(1)}</dd>
          </div>
        </dl>

        <div className="module-flags">
          <span className={cn('archunit-flag', module.has_archunit_rule && 'is-enforced')}>
            <span className="archunit-flag__mark">A</span>
            {module.has_archunit_rule ? 'ArchUnit enforced' : 'No ArchUnit rule'}
          </span>
          <span className="module-flags__layer">{module.layer}</span>
        </div>

        <div className="module-files">
          <div className="module-files__head">
            <span className="eyebrow">Key files</span>
            <span className="mono">{module.file_count} total</span>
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

        {related.length > 0 && (
          <div className="module-related">
            <span className="eyebrow">Linked findings</span>
            {related.slice(0, 2).map((finding) => (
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
      </div>
      <footer className="inspector__foot">
        <button
          type="button"
          className="primary-button primary-button--wide"
          onClick={onUnfold}
          disabled={!sortedFiles.length}
        >
          Unfold {sortedFiles.length} file{sortedFiles.length === 1 ? '' : 's'}
          <ArrowRightIcon size={15} />
        </button>
      </footer>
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
