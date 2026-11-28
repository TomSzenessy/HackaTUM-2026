import type { RepoBundle, Route } from '../types'
import { CommitTopicsPanel } from '../components/CommitTopicsPanel'
import {
  ArrowRightIcon,
  ArrowUpRightIcon,
  CycleIcon,
  LayersIcon,
  SparkIcon,
} from '../components/Icons'
import { CategoryTag, RankingRule, SeverityMark } from '../components/Primitives'
import {
  categoryShort,
  cn,
  formatDate,
  pluralize,
  severityLabels,
} from '../lib/format'

interface FindingsPageProps {
  bundle: RepoBundle
  navigate: (route: Route) => void
}

const categoryGlyphs = {
  cycle: CycleIcon,
  layer_violation: LayersIcon,
  hotspot: SparkIcon,
  divergent_change: LayersIcon,
  misplaced_method: LayersIcon,
  docs_drift: LayersIcon,
}

export function FindingsPage({ bundle, navigate }: FindingsPageProps) {
  const { report, summary } = bundle
  const { findings, meta } = report
  const severityCounts = findings.reduce<Record<string, number>>((counts, finding) => {
    counts[finding.severity] = (counts[finding.severity] ?? 0) + 1
    return counts
  }, {})

  return (
    <main className="page findings-page">
      <header className="index-head">
        <div className="index-head__top">
          <span className="eyebrow">Findings / Index</span>
          <span className="index-head__top-meta">
            Snapshot {meta.snapshot_label}
            <span className="dot-sep">·</span>
            {formatDate(meta.current_date)}
          </span>
        </div>
        <div className="index-head__main">
          <div className="index-head__copy">
            <h1>
              What deserves <em>attention.</em>
            </h1>
            <p>
              Ten investigations, ranked deterministically. Every architectural claim
              resolves to a module, an edge, and an exact line of source.
            </p>
          </div>
          <div className="index-head__aside">
            <div className="index-head__count">
              <span>{String(findings.length).padStart(2, '0')}</span>
              <span className="eyebrow">Open findings</span>
            </div>
            <div className="severity-strip" aria-label="Findings ordered by rank and severity">
              {findings.map((finding) => (
                <span
                  key={finding.id}
                  className={cn('severity-strip__cell', `is-${finding.severity}`)}
                  title={`${String(finding.rank).padStart(2, '0')} · ${severityLabels[finding.severity]}`}
                />
              ))}
            </div>
            <div className="severity-distribution" aria-label="Finding severity distribution">
              {(['critical', 'high', 'medium'] as const).map((severity) => (
                <div className="severity-distribution__row" key={severity}>
                  <SeverityMark severity={severity} />
                  <span className="severity-distribution__count">
                    {String(severityCounts[severity] ?? 0).padStart(2, '0')}
                  </span>
                </div>
              ))}
            </div>
            <RankingRule />
          </div>
        </div>
      </header>

      <CommitTopicsPanel
        key={`${summary.slug}:${meta.current_commit_sha}`}
        slug={summary.slug}
        snapshot={meta.current_commit_sha}
        available={report.commit_topics_available === true}
      />

      <section className="docket" aria-label="Findings ranked by priority">
        <div className="docket__labels" aria-hidden>
          <span>Rank</span>
          <span>Investigation</span>
          <span>Impact</span>
          <span />
        </div>
        <ol className="docket__list">
          {findings.map((finding) => {
            const Glyph = categoryGlyphs[finding.category]
            const isFeatured = finding.rank === 1
            return (
              <li key={finding.id}>
                <button
                  type="button"
                  className={cn(
                    'docket-row',
                    isFeatured && 'is-featured',
                    `docket-row--${finding.severity}`
                  )}
                  onClick={() =>
                    navigate({ repo: summary.slug, name: 'finding', findingId: finding.id })
                  }
                >
                  <span className="docket-row__rank">
                    <span className="docket-row__rank-number">
                      {String(finding.rank).padStart(2, '0')}
                    </span>
                    <span className="docket-row__rank-rule" />
                    <SeverityMark severity={finding.severity} withLabel={false} />
                  </span>

                  <span className="docket-row__body">
                    <span className="docket-row__meta">
                      <span className={cn('docket-row__category', `category--${finding.category}`)}>
                        <Glyph size={13} />
                        {categoryShort[finding.category]}
                      </span>
                      <span className="docket-row__sep">/</span>
                      <span>{pluralize(finding.affected_node_ids.length, 'node')} traced</span>
                      <span className="docket-row__sep">/</span>
                      <span>{severityLabels[finding.severity]}</span>
                    </span>
                    <span className="docket-row__title">{finding.title}</span>
                    <span className="docket-row__fact">
                      {finding.deterministic_facts[0]}
                      <span className="docket-row__sep">·</span>
                      {finding.deterministic_facts[1]}
                    </span>
                  </span>

                  <span className="docket-row__impact">
                    <span className="docket-row__impact-value">{finding.impact_score}</span>
                    <span className="docket-row__impact-label">impact</span>
                    <span className="docket-row__impact-track" aria-hidden>
                      <span style={{ width: `${finding.impact_score}%` }} />
                    </span>
                  </span>

                  <span className="docket-row__action">
                    <span className="docket-row__action-label">Open case</span>
                    <span className="docket-row__arrow">
                      <ArrowUpRightIcon size={17} />
                    </span>
                  </span>
                </button>
              </li>
            )
          })}
        </ol>
      </section>

      <footer className="index-foot">
        <div className="index-foot__note">
          <span className="status-dot" />
          Facts are computed before language models see them. Diagnoses are grounded on
          deterministic evidence only.
        </div>
        <button
          type="button"
          className="index-foot__link"
          onClick={() => navigate({ repo: summary.slug, name: 'atlas' })}
        >
          Explore affected architecture
          <ArrowRightIcon size={15} />
        </button>
      </footer>
    </main>
  )
}
