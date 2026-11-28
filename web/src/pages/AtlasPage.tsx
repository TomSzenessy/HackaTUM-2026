import { useEffect, useMemo, useState } from 'react'
import type { FileInspection, RepoBundle, Route } from '../types'
import { ArchitectureMap } from '../components/ArchitectureMap'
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
import {
  basename,
  categoryShort,
  cn,
  dirname,
  formatNumber,
  healthTone,
  lowerFirst,
} from '../lib/format'
import { useKeydown } from '../lib/hooks'

interface AtlasPageProps {
  bundle: RepoBundle
  initialModuleId?: string
  initialFileId?: string
  navigate: (route: Route) => void
}

export function AtlasPage({ bundle, initialModuleId, initialFileId, navigate }: AtlasPageProps) {
  const { report, summary } = bundle
  const { graph } = report
  const initialFile = initialFileId
    ? graph.files.find((file) => file.id === initialFileId) ?? null
    : null
  const initial =
    initialFile?.module_id ??
    graph.modules.find((module) => module.id === initialModuleId)?.id ??
    null
  const [selectedModuleId, setSelectedModuleId] = useState<string | null>(initial)
  const [fileView, setFileView] = useState(Boolean(initialFile))
  const [selectedFileId, setSelectedFileId] = useState<string | null>(initialFile?.id ?? null)
  const [blastModuleIds, setBlastModuleIds] = useState<string[] | null>(null)

  const moduleNames = useMemo(
    () => Object.fromEntries(graph.modules.map((m) => [m.id, m.name])),
    [graph.modules]
  )
  const couplingCount = useMemo(() => {
    const ids = new Set(graph.modules.map((m) => m.id))
    return graph.edges.filter((edge) => ids.has(edge.source_id) && ids.has(edge.target_id)).length
  }, [graph.modules, graph.edges])
  const knownFileIds = useMemo(() => new Set(graph.files.map((f) => f.id)), [graph.files])
  const selectedModule = graph.modules.find((module) => module.id === selectedModuleId) ?? null
  const selectedFile = graph.files.find((file) => file.id === selectedFileId) ?? null
  const moduleFiles = useMemo(
    () => graph.files.filter((file) => file.module_id === selectedModuleId),
    [graph.files, selectedModuleId]
  )

  useEffect(() => {
    setSelectedModuleId(initial)
    setFileView(Boolean(initialFile))
    setSelectedFileId(initialFile?.id ?? null)
    setBlastModuleIds(null)
  }, [initial, initialFile])

  useKeydown(
    (event) => {
      if (event.key === 'Escape') {
        if (selectedFileId) {
          setSelectedFileId(null)
        } else if (selectedModuleId) {
          setSelectedModuleId(null)
          setFileView(false)
        }
      }
    },
    [selectedFileId, selectedModuleId]
  )

  const markedCount = graph.edges.filter(
    (edge) => edge.is_cycle || edge.is_layer_violation || edge.edge_type === 'co_change_hidden'
  ).length
  const weakest = [...graph.modules].sort((a, b) => a.health_score - b.health_score).slice(0, 4)

  function selectModule(moduleId: string) {
    if (moduleId === selectedModuleId) {
      setSelectedModuleId(null)
      setFileView(false)
      setSelectedFileId(null)
      return
    }
    setSelectedModuleId(moduleId)
    setFileView(false)
    setSelectedFileId(null)
  }

  function unfoldFiles(moduleId: string, fileId?: string) {
    setSelectedModuleId(moduleId)
    setFileView(true)
    const firstFile = [...graph.files]
      .filter((file) => file.module_id === moduleId)
      .sort((a, b) => b.hotspot_score - a.hotspot_score)[0]
    setSelectedFileId(fileId ?? firstFile?.id ?? null)
  }

  function selectFile(fileId: string) {
    const target = graph.files.find((file) => file.id === fileId)
    if (target && target.module_id !== selectedModuleId) {
      setSelectedModuleId(target.module_id)
    }
    setFileView(true)
    setSelectedFileId(fileId)
    setBlastModuleIds(null)
  }

  function showBlastRadius(moduleIds: string[]) {
    setFileView(false)
    setBlastModuleIds(moduleIds)
  }

  const selectedModuleFileFindings = selectedFile
    ? report.findings.filter((finding) =>
        finding.evidence_refs.some((ref) => ref.file_path === selectedFile.path)
      )
    : []

  return (
    <main className="page atlas-page">
      <header className="atlas-head">
        <div className="atlas-head__copy">
          <div className="eyebrow-row">
            <span className="eyebrow">System atlas / {summary.snapshot_label}</span>
            <span className="atlas-head__note">
              <span className="status-dot status-dot--quiet" /> interactive plate
            </span>
          </div>
          <h1>
            Every module. <em>Every seam.</em>
          </h1>
          <p>
            Layers read top to bottom. Marked edges are the only anomalies — everything
            else is a clean import. Select a module to open its dossier.
          </p>
        </div>
        <div className="atlas-head__stats">
          <div>
            <span className="atlas-stat__value">{String(graph.modules.length).padStart(2, '0')}</span>
            <span className="atlas-stat__label">Modules</span>
          </div>
          <div>
            <span className="atlas-stat__value">
              {String(
                couplingCount
              ).padStart(2, '0')}
            </span>
            <span className="atlas-stat__label">Couplings</span>
          </div>
          <div>
            <span className="atlas-stat__value is-accent">{String(markedCount).padStart(2, '0')}</span>
            <span className="atlas-stat__label">Marked</span>
          </div>
        </div>
      </header>

      <div className="atlas-toolbar">
        <div className="atlas-breadcrumb">
          <button
            type="button"
            className={cn('atlas-crumb', !selectedModule && 'is-active')}
            onClick={() => {
              setSelectedModuleId(null)
              setFileView(false)
              setSelectedFileId(null)
            }}
          >
            All modules
          </button>
          {selectedModule && (
            <>
              <span className="atlas-breadcrumb__slash">/</span>
              <button
                type="button"
                className={cn('atlas-crumb', !fileView && 'is-active')}
                onClick={() => {
                  setFileView(false)
                  setSelectedFileId(null)
                }}
              >
                {selectedModule.name}
              </button>
            </>
          )}
          {fileView && selectedModule && (
            <>
              <span className="atlas-breadcrumb__slash">/</span>
              <span className="atlas-crumb is-current">files</span>
            </>
          )}
        </div>

        <div className="atlas-controls">
          <div className="segmented" role="group" aria-label="Atlas view">
            <button
              type="button"
              className={cn(!fileView && 'is-active')}
              aria-pressed={!fileView}
              onClick={() => {
                setFileView(false)
                setSelectedFileId(null)
              }}
            >
              <LayersIcon size={13} />
              Modules
            </button>
            <button
              type="button"
              className={cn(fileView && 'is-active')}
              aria-pressed={fileView}
              onClick={() => {
                if (selectedModule && moduleFiles.length) {
                  const firstFile = [...moduleFiles].sort(
                    (a, b) => b.hotspot_score - a.hotspot_score
                  )[0]
                  setFileView(true)
                  setSelectedFileId(firstFile?.id ?? null)
                }
              }}
              disabled={!selectedModule || moduleFiles.length === 0}
              title={!selectedModule ? 'Select a module first' : undefined}
            >
              <FileIcon size={13} />
              Files
            </button>
          </div>
          {selectedModule && (
            <button
              type="button"
              className="toolbar-clear"
              onClick={() => {
                setSelectedModuleId(null)
                setFileView(false)
                setSelectedFileId(null)
              }}
            >
              Clear
              <CloseIcon size={12} />
            </button>
          )}
        </div>
      </div>

      <div className="atlas-layout">
        <section className={cn('atlas-stage', fileView && 'is-file-view')}>
          {fileView && selectedModule ? (
            <ModuleFileMap
              module={selectedModule}
              files={graph.files}
              edges={graph.edges}
              selectedFileId={selectedFileId}
              onSelectFile={selectFile}
              height={520}
            />
          ) : (
            <ArchitectureMap
              modules={graph.modules}
              edges={graph.edges}
              findings={report.findings}
              selectedModuleId={selectedModuleId}
              onSelectModule={selectModule}
              focusNodeIds={blastModuleIds ?? undefined}
              height={520}
            />
          )}
        </section>

        <aside className="atlas-inspector" aria-label="Inspector">
          {selectedFile ? (
            <FileInspector
              file={selectedFile}
              moduleName={
                graph.modules.find((module) => module.id === selectedFile.module_id)?.name ?? ''
              }
              onBack={() => {
                setSelectedFileId(null)
                setBlastModuleIds(null)
              }}
              onShowBlastRadius={showBlastRadius}
              blastActive={blastModuleIds !== null}
              moduleNames={moduleNames}
              inspection={report.file_inspections?.[selectedFile.id]}
              knownFileIds={knownFileIds}
              onJumpToFile={selectFile}
              relatedFindings={selectedModuleFileFindings}
              onOpenFinding={(findingId) =>
                navigate({ repo: summary.slug, name: 'finding', findingId })
              }
            />
          ) : selectedModule ? (
            <ModuleInspector
              module={selectedModule}
              files={moduleFiles}
              findings={report.findings}
              onClose={() => {
                setSelectedModuleId(null)
                setFileView(false)
              }}
              onUnfold={() => unfoldFiles(selectedModule.id)}
              onSelectFile={(fileId) => unfoldFiles(selectedModule.id, fileId)}
              onOpenFinding={(findingId) =>
                navigate({ repo: summary.slug, name: 'finding', findingId })
              }
            />
          ) : (
            <GuideInspector
              modules={weakest}
              findings={report.findings}
              onSelectModule={selectModule}
            />
          )}
        </aside>
      </div>

      <footer className="atlas-foot">
        <span>
          <span className="status-dot status-dot--quiet" />
          Node health is normalized 0–100. Colored lines are computed from imports and git
          co-change.
        </span>
        <button
          type="button"
          className="text-action text-action--small"
          onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
        >
          Open findings
          <ArrowUpRightIcon size={13} />
        </button>
      </footer>
    </main>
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
          <span className="eyebrow">Reading key</span>
          <h2>
            Follow the flow.
            <br />
            <em>Notice what breaks it.</em>
          </h2>
          <p>
            Each horizontal band is a layer. Solid grey lines are declared imports;
            everything colored is a structural exception worth a closer look.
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
              git history, not imports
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
  knownFileIds,
  onJumpToFile,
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
  knownFileIds: Set<string>
  onJumpToFile: (fileId: string) => void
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
                  <span className="mono">
                    {inspection.embedding_source
                      ? inspection.embedding_source.replace(/^[^:]+:/, '')
                      : inspection.similar_files.length}
                  </span>
                </div>
                <div className="semantic-peer-list">
                  {inspection.similar_files.slice(0, 5).map((peer) => {
                    const clickable = knownFileIds.has(peer.file_id)
                    return clickable ? (
                      <button
                        type="button"
                        key={peer.file_id}
                        className="semantic-peer-row"
                        onClick={() => onJumpToFile(peer.file_id)}
                      >
                        <span className="semantic-peer-row__top">
                          <strong>{peer.label}</strong>
                          <span className="mono">{Math.round(peer.similarity * 100)}%</span>
                        </span>
                        <span className="semantic-peer-row__sub">{peer.reason}</span>
                      </button>
                    ) : (
                      <p key={peer.file_id} className="file-blast__modules">
                        <strong>{peer.label}</strong> ({Math.round(peer.similarity * 100)}%) —{' '}
                        {peer.reason}
                      </p>
                    )
                  })}
                </div>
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
