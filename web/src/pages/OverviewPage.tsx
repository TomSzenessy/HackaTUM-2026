import { useState, type ReactNode } from 'react'
import type { RepoBundle, RepoSummary, Route, SemanticInsights } from '../types'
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
  basename,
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

      {report.semantic_insights && (
        <SemanticRadar
          insights={report.semantic_insights}
          repoSlug={summary.slug}
          navigate={navigate}
        />
      )}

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

function SemanticRadar({
  insights,
  repoSlug,
  navigate,
}: {
  insights: SemanticInsights
  repoSlug: string
  navigate: (route: Route) => void
}) {
  const [activeConcept, setActiveConcept] = useState(0)
  const concept = insights.concept_queries[activeConcept] ?? null

  return (
    <section className="semantic-radar" aria-label="Semantic bottleneck radar">
      <header className="semantic-radar__head">
        <div>
          <span className="eyebrow">01B / Semantic bottleneck radar</span>
          <h2 className="semantic-radar__title">
            What embeddings reveal <em>beyond imports.</em>
          </h2>
        </div>
        <span className="semantic-radar__badge mono">
          <SparkIcon size={13} />
          {insights.model} · {insights.dimensions}d · {insights.embedded_files} files &amp;{' '}
          {insights.embedded_docs} docs
        </span>
      </header>

      {insights.concept_queries.length > 0 && (
        <div className="semantic-concepts">
          <div className="semantic-concepts__bar" role="group" aria-label="Neural concept explorer">
            <span className="eyebrow">Ask by concept:</span>
            {insights.concept_queries.map((q, idx) => (
              <button
                type="button"
                key={q.label}
                className={cn('concept-pill', idx === activeConcept && 'is-active')}
                aria-pressed={idx === activeConcept}
                onClick={() => setActiveConcept(idx)}
              >
                {q.label}
              </button>
            ))}
          </div>
          {concept && (
            <div className="semantic-concepts__hits">
              {concept.hits.map((hit) => (
                <button
                  type="button"
                  key={hit.file_id}
                  className="concept-hit"
                  onClick={() => navigate({ repo: repoSlug, name: 'files', fileId: hit.file_id })}
                >
                  <div className="concept-hit__top">
                    <strong>{basename(hit.file_id)}</strong>
                    <span className="mono concept-hit__pct">
                      {Math.round(hit.similarity * 100)}%
                    </span>
                  </div>
                  <div className="concept-hit__meta">
                    <span>{hit.module_name}</span>
                    {hit.blast_files > 0 && (
                      <span className="concept-hit__blast">
                        breaks {formatNumber(hit.blast_files)} files
                      </span>
                    )}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="semantic-radar__grid">
        <div className="semantic-card">
          <div className="semantic-card__head">
            <div>
              <span className="eyebrow">Cross-module semantic twins</span>
              <h3>Near-duplicate logic split across different modules</h3>
            </div>
            <span className="mono">{insights.cross_module_twins.length}</span>
          </div>
          <p className="semantic-card__note">
            Files in separate modules doing almost the same job — fixing a bug in one often means
            forgetting the other. Click either file to open its X-Ray.
          </p>
          <div className="semantic-list">
            {insights.cross_module_twins.slice(0, 4).map((twin) => (
              <div className="semantic-row" key={`${twin.file_a}::${twin.file_b}`}>
                <div className="semantic-row__top">
                  <span className="semantic-pill semantic-pill--match mono">
                    {Math.round(twin.similarity * 100)}% similar
                  </span>
                  <span className="semantic-pill">
                    {twin.has_direct_import ? 'Direct import' : 'Zero direct import'}
                  </span>
                  {twin.blast_files_combined > 0 && (
                    <span className="semantic-row__blast mono">
                      blast {formatNumber(twin.blast_files_combined)}
                    </span>
                  )}
                </div>
                <div className="semantic-twin-links">
                  <button
                    type="button"
                    className="semantic-file-btn"
                    onClick={() => navigate({ repo: repoSlug, name: 'files', fileId: twin.file_a })}
                  >
                    <strong>{basename(twin.file_a)}</strong>
                    <span>{twin.module_a_name}</span>
                  </button>
                  <span className="semantic-twin-sep" aria-hidden>↔</span>
                  <button
                    type="button"
                    className="semantic-file-btn"
                    onClick={() => navigate({ repo: repoSlug, name: 'files', fileId: twin.file_b })}
                  >
                    <strong>{basename(twin.file_b)}</strong>
                    <span>{twin.module_b_name}</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="semantic-card">
          <div className="semantic-card__head">
            <div>
              <span className="eyebrow">Undocumented bottlenecks</span>
              <h3>High blast-radius files with weak doc coverage</h3>
            </div>
            <span className="mono">{insights.undocumented_hotspots.length}</span>
          </div>
          <p className="semantic-card__note">
            Changing these files ripples across dozens of dependents, yet existing docs barely match
            them semantically.
          </p>
          <div className="semantic-list">
            {insights.undocumented_hotspots.slice(0, 4).map((item) => (
              <button
                type="button"
                key={item.file_id}
                className="semantic-row semantic-row--btn"
                onClick={() => navigate({ repo: repoSlug, name: 'files', fileId: item.file_id })}
              >
                <div className="semantic-row__top">
                  <strong>{basename(item.file_id)}</strong>
                  <span className="semantic-pill semantic-pill--warn mono">
                    doc match {Math.round(item.best_doc_sim * 100)}%
                  </span>
                </div>
                <p className="semantic-row__plain">
                  Touches <strong>{formatNumber(item.blast_files)} files</strong> across{' '}
                  {item.blast_modules} modules · changed {item.churn}× ·{' '}
                  {item.has_test_file ? 'has tests' : 'no test file'}
                </p>
                <div className="semantic-row__foot">
                  <span>{item.module_name}</span>
                  <ArrowUpRightIcon size={13} />
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </section>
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
