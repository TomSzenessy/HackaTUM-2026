import { useMemo, useState } from 'react'
import type { Finding, RepoBundle, Route } from '../types'
import { CodeViewer } from '../components/CodeViewer'
import { FindingTrace } from '../components/FindingTrace'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  ArrowUpRightIcon,
  CheckIcon,
  FileIcon,
  SparkIcon,
} from '../components/Icons'
import { CategoryTag, Delta, SeverityMark } from '../components/Primitives'
import { useSource } from '../lib/data'
import {
  basename,
  cn,
  formatNumber,
  lowerFirst,
  severityLabels,
} from '../lib/format'

interface CasePageProps {
  bundle: RepoBundle
  findingId: string
  navigate: (route: Route) => void
}

export function CasePage({ bundle, findingId, navigate }: CasePageProps) {
  const { report, summary } = bundle
  const foundIndex = report.findings.findIndex((finding) => finding.id === findingId)
  const finding = report.findings[foundIndex]
  const [activeEvidence, setActiveEvidence] = useState(0)
  const source = useSource(bundle, finding?.evidence_refs[activeEvidence]?.file_path)

  const previous = useMemo(
    () => (foundIndex > 0 ? report.findings[foundIndex - 1] : null),
    [foundIndex, report.findings]
  )
  const next = useMemo(
    () =>
      foundIndex < report.findings.length - 1 ? report.findings[foundIndex + 1] : null,
    [foundIndex, report.findings]
  )

  if (!finding) {
    return (
      <main className="page case-page">
        <button
          type="button"
          className="back-link"
          onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
        >
          <ArrowLeftIcon size={15} /> All findings
        </button>
        <div className="case-missing">
          <span className="eyebrow">Not found</span>
          <h1>This case is not in the current snapshot.</h1>
          <button
            type="button"
            className="primary-button"
            onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
          >
            Return to the index
          </button>
        </div>
      </main>
    )
  }

  const firstModuleId = finding.affected_node_ids.find((id) =>
    report.graph.modules.some((module) => module.id === id)
  )
  const affectedNodes = finding.affected_node_ids
    .map((id) => {
      const module = report.graph.modules.find((item) => item.id === id)
      if (module) return { id, kind: 'module' as const, label: module.name, meta: `${lowerFirst(module.layer)} module` }
      const file = report.graph.files.find((item) => item.id === id)
      if (file) return { id, kind: 'file' as const, label: basename(file.path), meta: file.path }
      return null
    })
    .filter(Boolean) as Array<{ id: string; kind: 'module' | 'file'; label: string; meta: string }>

  return (
    <main className="page case-page">
      <div className="case-back-row">
        <button
          type="button"
          className="back-link"
          onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
        >
          <ArrowLeftIcon size={15} />
          All findings
        </button>
        <div className="case-catalog">
          <span>
            CASE {String(finding.rank).padStart(2, '0')} / {String(report.findings.length).padStart(2, '0')}
          </span>
          <span className="dot-sep">·</span>
          <span>{finding.id}</span>
        </div>
      </div>

      <header className="case-head">
        <div className="case-head__top">
          <CategoryTag category={finding.category} />
          <SeverityMark severity={finding.severity} />
          <span className="case-head__slash">/</span>
          <span className="case-head__meta">
            {finding.deterministic_facts.length} deterministic facts
          </span>
        </div>

        <div className="case-head__grid">
          <div className="case-head__copy">
            <h1>{finding.title}</h1>
            <div className="case-diagnosis">
              <div className="case-diagnosis__label">
                <SparkIcon size={14} />
                <span>Model reading</span>
                <span className="case-diagnosis__grounded">
                  <CheckIcon size={11} /> grounded
                </span>
              </div>
              <p>{finding.diagnosis}</p>
            </div>
          </div>

          <aside className="impact-card">
            <div className="impact-card__top">
              <span className="eyebrow">Composite impact</span>
              <span className="impact-card__severity">{severityLabels[finding.severity]}</span>
            </div>
            <div className="impact-card__score">
              <span>{finding.impact_score}</span>
              <span className="impact-card__outof">/ 100</span>
            </div>
            <div className="impact-card__meter" aria-hidden>
              <span style={{ width: `${finding.impact_score}%` }} />
            </div>
            <span className="impact-card__formula">
              severity <i>×</i> reach <i>×</i> churn
            </span>
            <dl className="impact-card__stats">
              <div>
                <dt>Reach</dt>
                <dd>{affectedNodes.length} nodes</dd>
              </div>
              <div>
                <dt>Couplings</dt>
                <dd>{finding.affected_edge_ids.length}</dd>
              </div>
              <div>
                <dt>Evidence</dt>
                <dd>{finding.evidence_refs.length} file{finding.evidence_refs.length > 1 ? 's' : ''}</dd>
              </div>
            </dl>
          </aside>
        </div>
      </header>

      <div className="case-body">
        <aside className="case-side">
          <section className="case-section case-facts">
            <header className="case-section__head">
              <span className="eyebrow">Deterministic facts</span>
              <span className="case-computed">
                <span className="status-dot" /> computed
              </span>
            </header>
            <ol className="facts-list">
              {finding.deterministic_facts.map((fact, index) => (
                <li key={fact}>
                  <span className="facts-list__index">{String(index + 1).padStart(2, '0')}</span>
                  <span>{fact}</span>
                </li>
              ))}
            </ol>
          </section>

          <section className="case-fix">
            <div className="case-fix__head">
              <span className="eyebrow eyebrow--light">Recommended move</span>
              <span className="case-fix__arrow">↳</span>
            </div>
            <p>{finding.actionable_fix}</p>
          </section>

          <section className="case-section case-affected">
            <header className="case-section__head">
              <span className="eyebrow">Affected surface</span>
              <span className="mono">{finding.affected_node_ids.length} nodes</span>
            </header>
            <ul className="affected-list">
              {affectedNodes.map((node) => (
                <li key={node.id}>
                  <span className={cn('affected-kind', `affected-kind--${node.kind}`)}>
                    {node.kind === 'file' ? <FileIcon size={12} /> : 'M'}
                  </span>
                  <span className="affected-copy">
                    <span className="affected-label">{node.label}</span>
                    <span className="affected-meta" title={node.meta}>
                      {node.meta}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
            <button
              type="button"
              className="text-action text-action--small case-affected__link"
              onClick={() =>
                navigate({
                  repo: summary.slug,
                  name: 'atlas',
                  moduleId: firstModuleId,
                  findingId,
                  evidenceIndex: activeEvidence,
                })
              }
            >
              Trace in the atlas
              <ArrowUpRightIcon size={13} />
            </button>
          </section>
        </aside>

        <div className="case-evidence">
          <FindingTrace
            finding={finding}
            modules={report.graph.modules}
            files={report.graph.files}
            edges={report.graph.edges}
            onOpenAtlas={() =>
              navigate({
                repo: summary.slug,
                name: 'atlas',
                moduleId: firstModuleId,
                findingId,
                evidenceIndex: activeEvidence,
              })
            }
          />
          <CodeViewer
            refs={finding.evidence_refs}
            snippets={source.snippets}
            activeIndex={activeEvidence}
            onSelect={setActiveEvidence}
            loading={source.loading}
            error={source.error}
            onRetry={source.retry}
          />
        </div>
      </div>

      <footer className="case-pager">
        {previous ? (
          <button
            type="button"
            className="case-pager__link case-pager__link--previous"
            onClick={() =>
              navigate({ repo: summary.slug, name: 'finding', findingId: previous.id })
            }
          >
            <ArrowLeftIcon size={16} />
            <span>
              <span className="eyebrow">Previous · {String(previous.rank).padStart(2, '0')}</span>
              <span>{previous.title}</span>
            </span>
          </button>
        ) : (
          <span />
        )}
        {next ? (
          <button
            type="button"
            className="case-pager__link case-pager__link--next"
            onClick={() => navigate({ repo: summary.slug, name: 'finding', findingId: next.id })}
          >
            <span>
              <span className="eyebrow">Next · {String(next.rank).padStart(2, '0')}</span>
              <span>{next.title}</span>
            </span>
            <ArrowRightIcon size={16} />
          </button>
        ) : (
          <span />
        )}
      </footer>
    </main>
  )
}
