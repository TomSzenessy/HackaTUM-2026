import type { ReactNode } from 'react'
import type { RepoBundle, RepoSummary, Route } from '../types'
import { ArchitectureMap } from '../components/ArchitectureMap'
import {
  ArrowRightIcon,
  ArrowUpRightIcon,
  CycleIcon,
  InfoIcon,
  SparkIcon,
} from '../components/Icons'
import {
  ClassificationStamp,
  Delta,
  RankingRule,
  SeverityMark,
} from '../components/Primitives'
import {
  categoryShort,
  classificationLabels,
  cn,
  compactNumber,
  formatDate,
  formatNumber,
  healthTone,
  pluralize,
  shortSha,
} from '../lib/format'

interface OverviewPageProps {
  bundle: RepoBundle
  repositories: RepoSummary[]
  navigate: (route: Route) => void
}

const metricDefinitions = [
  {
    key: 'coupling_score' as const,
    label: 'Coupling',
    note: 'How entangled the modules are',
  },
  {
    key: 'cohesion_score' as const,
    label: 'Cohesion',
    note: 'How focused each module is',
  },
  {
    key: 'modularity_score' as const,
    label: 'Modularity',
    note: 'Integrity of the declared boundaries',
  },
  {
    key: 'evolutionary_stability' as const,
    label: 'Stability',
    note: 'Direction and pace of structural change',
  },
]

export function OverviewPage({ bundle, navigate }: OverviewPageProps) {
  const { report, summary } = bundle
  const { meta, health_scores, graph, findings, snapshot_diff } = report
  const moduleIds = new Set(graph.modules.map((module) => module.id))
  const moduleEdges = graph.edges.filter(
    (edge) => moduleIds.has(edge.source_id) && moduleIds.has(edge.target_id)
  )
  const markedEdges = moduleEdges.filter(
    (edge) => edge.is_cycle || edge.is_layer_violation || edge.edge_type === 'co_change_hidden'
  )
  const cycles = findings.filter((finding) => finding.category === 'cycle').length
  const topFindings = findings.slice(0, 4)
  const score = health_scores.overall_score
  const ledger = metricDefinitions.map((definition) => ({
    ...definition,
    value: health_scores[definition.key],
    delta: health_scores.deltas[definition.key],
  }))

  return (
    <main className="page overview-page">
      <section className="overview-hero">
        <div className="overview-hero__intro">
          <div className="review-kicker">
            <span className="review-kicker__state">
              <span className="status-dot" />
              Deterministic review
            </span>
            <span className="review-kicker__slash">/</span>
            <span>{formatDate(meta.current_date)}</span>
            <span className="review-kicker__slash">/</span>
            <span>Snapshot {meta.snapshot_label}</span>
          </div>
          <h1 className="overview-title">
            <span>{meta.headline}</span>
            <em>{meta.headline_emphasis}</em>
          </h1>
          <p className="overview-lede">{meta.lede}</p>
        </div>

        <div className="health-card">
          <div className="health-card__head">
            <span className="eyebrow eyebrow--light">Overall health</span>
            <span className="health-card__code">H / {meta.snapshot_label}</span>
          </div>
          <div className="health-card__scoreline">
            <span className="health-card__number">
              {score.toFixed(1).split('.')[0]}
              <span>.{score.toFixed(1).split('.')[1]}</span>
            </span>
            <div className="health-card__delta">
              <Delta value={health_scores.deltas.overall_score} />
              <span className="health-card__since">vs. {formatDate(meta.baseline_date)}</span>
            </div>
          </div>
          <div className="health-ruler" aria-hidden>
            <div className="health-ruler__track">
              <span
                className="health-ruler__fill"
                style={{ width: `${Math.min(100, score)}%` }}
              />
              <span
                className="health-ruler__marker"
                style={{ left: `${Math.min(100, score)}%` }}
              />
            </div>
            <div className="health-ruler__scale">
              <span>0</span>
              <span>
                <span
                  className={cn(
                    'health-dot',
                    summary.classification === 'healthy_evolution'
                      ? 'good'
                      : summary.classification === 'mixed'
                        ? 'watch'
                        : 'risk'
                  )}
                />
                {classificationLabels[summary.classification]}
              </span>
              <span>100</span>
            </div>
          </div>
          <div className="health-card__foot">
            <span>
              {compactNumber(meta.total_loc)} LOC
              <span className="dot-sep">·</span>
              {formatNumber(meta.total_files)} files
              <span className="dot-sep">·</span>
              {meta.total_modules} modules
            </span>
            <span className="health-card__stamp">
              <span className="status-dot" /> Verified
            </span>
          </div>
        </div>
      </section>

      <section className="vitals" aria-label="Health dimensions">
        {ledger.map((metric) => (
          <div className="vital" key={metric.key} title={metric.note}>
            <div className="vital__top">
              <span className="eyebrow">{metric.label}</span>
              <Delta value={metric.delta} />
            </div>
            <div className="vital__body">
              <span className="vital__value">{metric.value.toFixed(1)}</span>
              <span className="vital__outof">/ 100</span>
            </div>
            <div className="vital__track" aria-hidden>
              <span
                className={cn('vital__fill', `is-${healthTone(metric.value)}`)}
                style={{ width: `${metric.value}%` }}
              />
            </div>
          </div>
        ))}
      </section>

      <div className="overview-grid">
        <section className="plate map-plate">
          <header className="plate-head">
            <div className="plate-head__left">
              <span className="eyebrow">System map</span>
              <span className="plate-head__meta">
                {graph.modules.length} modules
                <span className="dot-sep">·</span>
                {moduleEdges.length} couplings
                <span className="dot-sep">·</span>
                <span className="plate-head__anomaly">{markedEdges.length} marked</span>
              </span>
            </div>
            <div className="plate-head__actions">
              <span className="plate-head__layers">
                <span className="status-dot status-dot--quiet" />
                Layers, top to bottom
              </span>
              <button
                type="button"
                className="text-action"
                onClick={() => navigate({ repo: summary.slug, name: 'atlas' })}
              >
                Open atlas
                <ArrowUpRightIcon size={14} />
              </button>
            </div>
          </header>
          <ArchitectureMap
            compact
            modules={graph.modules}
            edges={graph.edges}
            findings={findings}
            height={410}
            onSelectModule={(moduleId) =>
              navigate({ repo: summary.slug, name: 'atlas', moduleId })
            }
          />
        </section>

        <aside className="signals-panel">
          <div className="signals-panel__head">
            <span className="eyebrow eyebrow--light">Findings</span>
            <span className="signals-panel__count mono">01—10</span>
          </div>
          <h2 className="signals-panel__title">
            What deserves <em>attention.</em>
          </h2>
          <div className="signal-list">
            {topFindings.map((finding) => (
              <button
                type="button"
                className={cn('signal-row', `severity-row--${finding.severity}`)}
                key={finding.id}
                onClick={() =>
                  navigate({ repo: summary.slug, name: 'finding', findingId: finding.id })
                }
              >
                <div className="signal-row__meta">
                  <span className="signal-row__rank">{String(finding.rank).padStart(2, '0')}</span>
                  <span className="signal-row__category">{categoryShort[finding.category]}</span>
                  <SeverityMark severity={finding.severity} />
                </div>
                <span className="signal-row__title">{finding.title}</span>
                <span className="signal-row__foot">
                  <span>Impact {finding.impact_score}</span>
                  <span className="signal-row__arrow">
                    <ArrowUpRightIcon size={14} />
                  </span>
                </span>
              </button>
            ))}
          </div>
          <footer className="signals-panel__foot">
            <RankingRule />
            <button
              type="button"
              className="signals-panel__all"
              onClick={() => navigate({ repo: summary.slug, name: 'findings' })}
            >
              All ten findings
              <ArrowRightIcon size={15} />
            </button>
          </footer>
        </aside>
      </div>

      <button
        type="button"
        className="evolution-teaser"
        onClick={() => navigate({ repo: summary.slug, name: 'evolution' })}
      >
        <div className="evolution-teaser__intro">
          <span className="eyebrow">02 / What changed</span>
          <span className="evolution-teaser__headline">{snapshot_diff.verdict_headline}</span>
        </div>
        <div className="evolution-teaser__stats">
          <TeaserStat
            icon={<CycleIcon size={14} />}
            label="New cycles"
            value={snapshot_diff.new_cycles.length}
            tone="negative"
          />
          <TeaserStat
            label="Resolved"
            value={snapshot_diff.resolved_cycles.length}
            tone="positive"
          />
          <TeaserStat
            icon={<SparkIcon size={14} />}
            label="Emerging hotspots"
            value={snapshot_diff.emerging_hotspots.length}
            tone="negative"
          />
          <TeaserStat
            label="Healthy refactors"
            value={snapshot_diff.healthy_refactors.length}
            tone="positive"
          />
        </div>
        <div className="evolution-teaser__right">
          <ClassificationStamp
            classification={snapshot_diff.classification}
            label={classificationLabels[snapshot_diff.classification]}
            compact
          />
          <span className="evolution-teaser__link">
            Read the diff
            <ArrowUpRightIcon size={15} />
          </span>
        </div>
      </button>

      <footer className="provenance">
        <div className="provenance__group provenance__group--hash">
          <span className="eyebrow">Provenance</span>
          <code>{meta.determinism_hash}</code>
          <InfoIcon size={13} className="provenance__info" />
        </div>
        <div className="provenance__group">
          <span className="eyebrow">Baseline</span>
          <span>{formatDate(meta.baseline_date)}</span>
          <span className="mono">{shortSha(meta.baseline_commit_sha)}</span>
        </div>
        <div className="provenance__group">
          <span className="eyebrow">Model cost</span>
          <span>
            {formatNumber(meta.llm_tokens_used)} tokens
            <span className="dot-sep">·</span>€{meta.llm_cost_eur.toFixed(2)}
          </span>
        </div>
        <div className="provenance__group">
          <span className="eyebrow">Pipeline</span>
          <span>{meta.pipeline_runtime_sec.toFixed(1)}s</span>
          <span className="mono">no sampling</span>
        </div>
        <div className="provenance__sign">
          <span className="status-dot" />
          <span>{pluralize(findings.length, 'verified finding')}</span>
        </div>
      </footer>
    </main>
  )
}

function TeaserStat({
  icon,
  label,
  value,
  tone,
}: {
  icon?: ReactNode
  label: string
  value: number
  tone: 'positive' | 'negative' | 'neutral'
}) {
  return (
    <span className="teaser-stat">
      <span className={cn('teaser-stat__value', `is-${tone}`)}>{value}</span>
      <span className="teaser-stat__label">
        {icon}
        {label}
      </span>
    </span>
  )
}
