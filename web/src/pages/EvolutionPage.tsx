import type { ReactNode } from 'react'
import type { RepoBundle, Route } from '../types'
import {
  ArrowRightIcon,
  ArrowUpRightIcon,
  CycleIcon,
  LayersIcon,
  SparkIcon,
} from '../components/Icons'
import { ClassificationStamp, Delta } from '../components/Primitives'
import {
  classificationLabels,
  cn,
  formatDate,
  healthTone,
  shortDate,
  shortSha,
} from '../lib/format'

interface EvolutionPageProps {
  bundle: RepoBundle
  navigate: (route: Route) => void
}

const healthMetrics = [
  { key: 'coupling_score' as const, label: 'Coupling' },
  { key: 'cohesion_score' as const, label: 'Cohesion' },
  { key: 'modularity_score' as const, label: 'Modularity' },
  { key: 'evolutionary_stability' as const, label: 'Stability' },
]

export function EvolutionPage({ bundle, navigate }: EvolutionPageProps) {
  const { report, summary } = bundle
  const { snapshot_diff, health_scores, meta } = report
  const addedCount =
    snapshot_diff.new_cycles.length +
    snapshot_diff.emerging_hotspots.length +
    snapshot_diff.new_layer_violations.length
  const releasedCount =
    snapshot_diff.resolved_cycles.length + snapshot_diff.healthy_refactors.length
  const movementTotal = Math.max(addedCount + releasedCount, 1)
  const overallBaseline = health_scores.overall_score - health_scores.deltas.overall_score

  return (
    <main className="page evolution-page">
      <header className="evo-head">
        <div className="evo-head__copy">
          <div className="evo-kicker">
            <span className="eyebrow">Evolution</span>
            <span className="evo-kicker__slash">/</span>
            <span className="evo-kicker__dates">
              {formatDate(meta.baseline_date)}
              <span className="evo-kicker__arrow">→</span>
              {formatDate(meta.current_date)}
            </span>
            <ClassificationStamp
              classification={snapshot_diff.classification}
              label={classificationLabels[snapshot_diff.classification]}
              compact
            />
          </div>
          <h1 className="evo-title">{renderVerdict(snapshot_diff.verdict_headline)}</h1>
          <p className="evo-summary">{snapshot_diff.summary}</p>
        </div>

        <aside className="verdict-card" data-classification={snapshot_diff.classification}>
          <div className="verdict-card__top">
            <span className="eyebrow eyebrow--light">The verdict</span>
            <span className="verdict-card__verified">
              <span className="status-dot" />
              supported
            </span>
          </div>
          <div className="verdict-card__class">
            {classificationLabels[snapshot_diff.classification]}
          </div>
          <p className="verdict-card__note">{snapshot_diff.verdict_note}</p>

          <div className="verdict-balance" aria-label="Structural tension added versus released">
            <div className="verdict-balance__labels">
              <span>
                <strong>{String(addedCount).padStart(2, '0')}</strong> added
              </span>
              <span>
                <strong>{String(releasedCount).padStart(2, '0')}</strong> released
              </span>
            </div>
            <div className="verdict-balance__track">
              <span
                className="verdict-balance__added"
                style={{ width: `${(addedCount / movementTotal) * 100}%` }}
              />
              <span
                className="verdict-balance__released"
                style={{ width: `${(releasedCount / movementTotal) * 100}%` }}
              />
            </div>
          </div>

          <div className="verdict-card__dates">
            <span>
              <span className="eyebrow eyebrow--light">Baseline</span>
              <span>{shortDate(meta.baseline_date)}</span>
              <span className="mono">{shortSha(meta.baseline_commit_sha)}</span>
            </span>
            <span className="verdict-card__date-line" />
            <span>
              <span className="eyebrow eyebrow--light">Now</span>
              <span>{shortDate(meta.current_date)}</span>
              <span className="mono">{shortSha(meta.current_commit_sha)}</span>
            </span>
          </div>
        </aside>
      </header>

      <section className="health-movement" aria-label="Health score movement">
        <div className="health-movement__intro">
          <span className="eyebrow">Overall movement</span>
          <div className="health-movement__overall">
            <span>{health_scores.overall_score.toFixed(1)}</span>
            <Delta value={health_scores.deltas.overall_score} />
          </div>
          <span className="health-movement__before">
            from {overallBaseline.toFixed(1)} on 28 Feb
          </span>
        </div>
        <div className="health-movement__metrics">
          {healthMetrics.map((metric) => {
            const current = health_scores[metric.key]
            const delta = health_scores.deltas[metric.key]
            const baseline = current - delta
            return (
              <div className="health-shift" key={metric.key}>
                <div className="health-shift__top">
                  <span className="eyebrow">{metric.label}</span>
                  <Delta value={delta} />
                </div>
                <div className="health-shift__numbers">
                  <span className="health-shift__current">{current.toFixed(1)}</span>
                  <span className="health-shift__from">from {baseline.toFixed(1)}</span>
                </div>
                <div className="health-shift__rail" aria-hidden>
                  <span className="health-shift__baseline" style={{ left: `${baseline}%` }} />
                  <span
                    className={cn(
                      'health-shift__current-mark',
                      `is-${healthTone(current)}`
                    )}
                    style={{ left: `${current}%` }}
                  />
                  <span
                    className="health-shift__span"
                    style={{
                      left: `${Math.min(baseline, current)}%`,
                      width: `${Math.abs(current - baseline)}%`,
                    }}
                  />
                </div>
              </div>
            )
          })}
        </div>
      </section>

      <section className="evo-ledger">
        <div className="evo-column evo-column--negative">
          <header className="evo-column__head">
            <div>
              <span className="eyebrow eyebrow--accent">Tension added</span>
              <h2>What moved against.</h2>
            </div>
            <span className="evo-column__count">{String(addedCount).padStart(2, '0')}</span>
          </header>

          <ChangeGroup
            label="New cycles"
            count={snapshot_diff.new_cycles.length}
            icon={<CycleIcon size={14} />}
            tone="negative"
          >
            {snapshot_diff.new_cycles.map((cycle, index) => (
              <div className="change-row change-row--cycle" key={cycle.title}>
                <span className="change-row__index">{String(index + 1).padStart(2, '0')}</span>
                <div className="change-row__body">
                  <div className="change-row__title">{cycle.title}</div>
                  <div className="cycle-chain">
                    {cycle.path.map((step, stepIndex) => (
                      <span key={`${step}-${stepIndex}`}>
                        <span>{step}</span>
                        {stepIndex < cycle.path.length - 1 && (
                          <span className="cycle-chain__arrow">→</span>
                        )}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="change-row__meta">
                  <span>{cycle.introduced_in}</span>
                  <span className="mono">w{cycle.weight}</span>
                </div>
              </div>
            ))}
          </ChangeGroup>

          {snapshot_diff.new_layer_violations.length > 0 && (
          <ChangeGroup
            label="New layer breaks"
            count={snapshot_diff.new_layer_violations.length}
            icon={<LayersIcon size={14} />}
            tone="negative"
          >
            {snapshot_diff.new_layer_violations.map((violation, index) => (
              <div className="change-row" key={violation.title}>
                <span className="change-row__index">{String(index + 1).padStart(2, '0')}</span>
                <div className="change-row__body">
                  <div className="change-row__title">{violation.title}</div>
                  <div className="change-row__sub">{violation.path}</div>
                </div>
                <div className="change-row__meta">
                  <span>{violation.introduced_in}</span>
                  <span className="mono">w{violation.weight}</span>
                </div>
              </div>
            ))}
          </ChangeGroup>
          )}

          <ChangeGroup
            label="Emerging hotspots"
            count={snapshot_diff.emerging_hotspots.length}
            icon={<SparkIcon size={14} />}
            tone="negative"
          >
            {snapshot_diff.emerging_hotspots.map((hotspot, index) => (
              <div className="change-row change-row--hotspot" key={hotspot.file_path}>
                <span className="change-row__index">{String(index + 1).padStart(2, '0')}</span>
                <div className="change-row__body">
                  <div className="change-row__title">
                    {hotspot.file_path.split('/').pop()}
                  </div>
                  <div className="change-row__sub">
                    {hotspot.module}
                    <span className="dot-sep">·</span>
                    {hotspot.note}
                  </div>
                  <div className="hotspot-meter">
                    <span style={{ width: `${hotspot.hotspot_score}%` }} />
                  </div>
                </div>
                <div className="change-row__meta">
                  <span className="mono">{hotspot.churn_growth}</span>
                  <span className="hotspot-score">{hotspot.hotspot_score}</span>
                </div>
              </div>
            ))}
          </ChangeGroup>
        </div>

        <div className="evo-column evo-column--positive">
          <header className="evo-column__head">
            <div>
              <span className="eyebrow eyebrow--positive">Tension released</span>
              <h2>What moved for.</h2>
            </div>
            <span className="evo-column__count">{String(releasedCount).padStart(2, '0')}</span>
          </header>

          <ChangeGroup
            label="Resolved cycles"
            count={snapshot_diff.resolved_cycles.length}
            icon={<CycleIcon size={14} />}
            tone="positive"
          >
            {snapshot_diff.resolved_cycles.map((cycle, index) => (
              <div className="change-row change-row--resolved" key={cycle.title}>
                <span className="change-row__index">
                  <span className="check-mark">✓</span>
                </span>
                <div className="change-row__body">
                  <div className="change-row__title">{cycle.title}</div>
                  <div className="cycle-chain cycle-chain--resolved">
                    {cycle.path.map((step, stepIndex) => (
                      <span key={`${step}-${stepIndex}`}>
                        <span>{step}</span>
                        {stepIndex < cycle.path.length - 1 && (
                          <span className="cycle-chain__arrow">→</span>
                        )}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="change-row__meta">
                  <span>{cycle.introduced_in}</span>
                </div>
              </div>
            ))}
          </ChangeGroup>

          <ChangeGroup
            label="Healthy refactors"
            count={snapshot_diff.healthy_refactors.length}
            icon={<ArrowUpRightIcon size={14} />}
            tone="positive"
          >
            {snapshot_diff.healthy_refactors.map((refactor) => (
              <div className="change-row change-row--refactor" key={refactor.module}>
                <span className="change-row__index">
                  <span className="check-mark">✓</span>
                </span>
                <div className="change-row__body">
                  <div className="change-row__title">{refactor.module}</div>
                  <div className="change-row__sub">{refactor.note}</div>
                </div>
                <div className="refactor-deltas">
                  <span>{refactor.loc_delta}</span>
                  <span className="is-good">{refactor.coupling_delta}</span>
                </div>
              </div>
            ))}
          </ChangeGroup>
        </div>
      </section>

      <footer className="evo-foot">
        <div className="evo-foot__copy">
          <span className="eyebrow">How this was measured</span>
          <p>
            Both snapshots were parsed with the same static analyzer and normalized against
            the same layer contract. Only structural changes above the noise floor are
            reported.
          </p>
        </div>
        <div className="evo-foot__meta">
          <span>Baseline {shortSha(meta.baseline_commit_sha)} · {formatDate(meta.baseline_date)}</span>
          <span>Current {shortSha(meta.current_commit_sha)} · {formatDate(meta.current_date)}</span>
        </div>
        <button
          type="button"
          className="text-action"
          onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
        >
          Read the findings
          <ArrowRightIcon size={14} />
        </button>
      </footer>
    </main>
  )
}

function renderVerdict(headline: string) {
  const commaIndex = headline.indexOf(',')
  if (commaIndex > 0) {
    return (
      <>
        {headline.slice(0, commaIndex + 1)}
        <br />
        <em>{headline.slice(commaIndex + 1).trim()}</em>
      </>
    )
  }
  const words = headline.split(' ')
  if (words.length > 3) {
    return (
      <>
        {words.slice(0, -2).join(' ')} <em>{words.slice(-2).join(' ')}</em>
      </>
    )
  }
  return headline
}

function ChangeGroup({
  label,
  count,
  icon,
  tone,
  children,
}: {
  label: string
  count: number
  icon: ReactNode
  tone: 'positive' | 'negative'
  children: ReactNode
}) {
  return (
    <section className={cn('change-group', `change-group--${tone}`)}>
      <header className="change-group__head">
        <span className="change-group__label">
          {icon}
          {label}
        </span>
        <span className="change-group__count">{String(count).padStart(2, '0')}</span>
      </header>
      <div className="change-group__list">{children}</div>
    </section>
  )
}
