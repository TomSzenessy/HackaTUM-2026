import type { RepoBundle, Route } from '../types'
import {
  ArrowRightIcon,
  ArrowUpRightIcon,
  CycleIcon,
  LayersIcon,
  SparkIcon,
} from '../components/Icons'
import { SeverityMark } from '../components/Primitives'
import { categoryShort, cn, formatDate } from '../lib/format'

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
        <h1>
          What deserves <em>attention.</em>
        </h1>
      </header>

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
                    </span>
                    <span className="docket-row__title">{finding.title}</span>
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
