import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { HealthScores, RepoBundle, Route, SnapshotDiff } from '../types'
import { ClassificationStamp, Delta } from '../components/Primitives'
import { ArrowUpRightIcon, CycleIcon, LayersIcon, SparkIcon } from '../components/Icons'
import {
  AnalysisError,
  fetchCommits,
  formatElapsed,
  runCompare,
  serverAvailable,
  withDeltas,
  type CommitInfo,
  type CommitList,
  type CompareResult,
  type Progress,
} from '../lib/analysis'
import {
  classificationLabels,
  cn,
  formatDate,
  healthTone,
  shortSha,
} from '../lib/format'

interface EvolutionPageProps {
  bundle: RepoBundle
  route: Route
  navigate: (route: Route) => void
}

const healthMetrics = [
  { key: 'coupling_score' as const, label: 'Coupling' },
  { key: 'cohesion_score' as const, label: 'Cohesion' },
  { key: 'modularity_score' as const, label: 'Modularity' },
  { key: 'evolutionary_stability' as const, label: 'Stability' },
]

/** Cycle and violation numbers; null where the data does not say (the lists are empty in bundles). */
interface DiffNumbers { newCycles: number; resolvedCycles: number; newViolations: number; resolvedViolations: number }

function diffNumbers(diff: SnapshotDiff, counts?: CompareResult['counts']): DiffNumbers | null {
  if (counts) {
    return {
      newCycles: counts.new_cycles, resolvedCycles: counts.resolved_cycles,
      newViolations: counts.new_violations, resolvedViolations: counts.resolved_violations,
    }
  }
  const listed = diff.new_cycles.length + diff.resolved_cycles.length + diff.new_layer_violations.length
  return listed > 0
    ? {
      newCycles: diff.new_cycles.length, resolvedCycles: diff.resolved_cycles.length,
      newViolations: diff.new_layer_violations.length, resolvedViolations: 0,
    }
    : null
}

type Compare =
  | { phase: 'baseline' }
  | { phase: 'running'; sha: string; progress: Progress }
  | { phase: 'done'; sha: string; result: CompareResult }
  | { phase: 'error'; sha: string; message: string }

/** Scores of the baseline, rebuilt from the current scores and their deltas in the bundle. */
function baselineScores(scores: HealthScores): HealthScores {
  const base = { ...scores, deltas: { ...scores.deltas } } as HealthScores
  for (const metric of ['overall_score', 'coupling_score', 'cohesion_score', 'modularity_score', 'evolutionary_stability'] as const) {
    base[metric] = scores[metric] - scores.deltas[metric]
    base.deltas[metric] = 0
  }
  return base
}

const sameCommit = (a: string, b: string) => a.length > 0 && b.length > 0 && (a.startsWith(b) || b.startsWith(a))

export function EvolutionPage({ bundle, route, navigate }: EvolutionPageProps) {
  const { report, summary } = bundle
  const { meta } = report
  const slug = summary.slug
  const baseline: CommitInfo = {
    sha: meta.baseline_commit_sha,
    date: meta.baseline_date,
    subject: 'Baseline snapshot of this bundle',
    label: 'baseline',
  }
  const selected = route.base && !sameCommit(route.base, baseline.sha) ? route.base : baseline.sha

  const [server, setServer] = useState<'checking' | 'up' | 'down'>('checking')
  const [list, setList] = useState<CommitList | null>(null)
  const [compare, setCompare] = useState<Compare>({ phase: 'baseline' })
  const [clock, setClock] = useState(0)
  const cache = useRef(new Map<string, CompareResult>())

  // Is the local analysis server there? Without it only the baseline is offered.
  useEffect(() => {
    let alive = true
    setServer('checking')
    setList(null)
    serverAvailable(slug).then(async (up) => {
      if (!alive) return
      if (!up) return setServer('down')
      try {
        const commits = await fetchCommits(slug)
        if (!alive) return
        setList(commits)
        setServer('up')
      } catch {
        if (alive) setServer('down')
      }
    })
    return () => { alive = false }
  }, [slug])

  // The chosen commit: the baseline needs no server, others are analysed (and cached) by it.
  useEffect(() => {
    if (selected === baseline.sha) {
      setCompare({ phase: 'baseline' })
      return
    }
    if (server !== 'up') {
      setCompare(server === 'down'
        ? { phase: 'error', sha: selected, message: 'The analysis server is not running.' }
        : { phase: 'running', sha: selected, progress: { status: 'queued', stage: 'Connecting', elapsed: 0 } })
      return
    }
    const known = cache.current.get(`${slug}/${selected}`)
    if (known) {
      setCompare({ phase: 'done', sha: selected, result: known })
      return
    }
    const controller = new AbortController()
    setCompare({ phase: 'running', sha: selected, progress: { status: 'queued', stage: 'Starting', elapsed: 0 } })
    runCompare(slug, selected, {
      signal: controller.signal,
      onProgress: (progress) => setCompare({ phase: 'running', sha: selected, progress }),
    }).then(
      (result) => {
        cache.current.set(`${slug}/${selected}`, result)
        setCompare({ phase: 'done', sha: selected, result })
      },
      (cause: unknown) => {
        if (controller.signal.aborted) return
        setCompare({ phase: 'error', sha: selected, message: cause instanceof AnalysisError ? cause.message : 'The comparison failed.' })
      },
    )
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, server, slug])

  // Elapsed time of a running comparison, counted here so it moves between server answers.
  const running = compare.phase === 'running'
  useEffect(() => {
    if (!running) return
    const started = Date.now()
    setClock(0)
    const timer = window.setInterval(() => setClock((Date.now() - started) / 1000), 500)
    return () => window.clearInterval(timer)
  }, [running, selected])

  const commits = useMemo(() => {
    const rest = (list?.commits ?? []).filter((commit) => !sameCommit(commit.sha, baseline.sha))
    const fromServer = (list?.commits ?? []).find((commit) => sameCommit(commit.sha, baseline.sha))
    return [{ ...baseline, subject: fromServer?.subject || baseline.subject }, ...rest]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, baseline.sha])

  const currentHealth = report.health_scores
  const current = { sha: list?.current.sha ?? meta.current_commit_sha, date: list?.current.date ?? meta.current_date }

  // Both sides once ready: from the bundle (baseline) or from the server's answer.
  const sides = useMemo(() => {
    if (compare.phase === 'baseline') {
      return {
        from: { sha: baseline.sha, date: baseline.date, scores: baselineScores(currentHealth) },
        to: { sha: current.sha, date: current.date, scores: currentHealth },
        diff: report.snapshot_diff,
        numbers: diffNumbers(report.snapshot_diff),
        check: undefined as CompareResult['current_check'],
      }
    }
    if (compare.phase === 'done') {
      const from = withDeltas(compare.result.base.health_scores)
      const to = withDeltas(compare.result.current.health_scores, from)
      return {
        from: { sha: compare.result.base.sha, date: compare.result.base.date, scores: from },
        to: { sha: compare.result.current.sha, date: compare.result.current.date, scores: to },
        diff: compare.result.snapshot_diff,
        numbers: diffNumbers(compare.result.snapshot_diff, compare.result.counts),
        check: compare.result.current_check,
      }
    }
    return null
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [compare, report.snapshot_diff, currentHealth])

  const choose = (sha: string) => navigate({ repo: slug, name: 'evolution', base: sameCommit(sha, baseline.sha) ? undefined : sha })

  return (
    <main className="page evolution-page">
      <header className="evo2-head">
        <h1 className="evo2-title">Evolution</h1>
        <div className="evo2-cards">
          <section className="evo2-card evo2-current" aria-label="Current snapshot">
            <span className="evo2-card__label">Current</span>
            <span className="evo2-sha">{shortSha(current.sha)}</span>
            <span className="evo2-date">{formatDate(current.date)}</span>
            <span className="evo2-health" data-tone={healthTone(currentHealth.overall_score)}>
              Health <strong>{currentHealth.overall_score.toFixed(1)}</strong>
            </span>
          </section>

          <span className="evo2-vs" aria-hidden="true">←</span>

          <section className="evo2-card evo2-compare" aria-label="Compare with">
            <span className="evo2-card__label">Compare with</span>
            <ul className="evo2-commits">
              {commits.map((commit) => {
                const active = sameCommit(commit.sha, selected)
                return (
                  <li key={commit.sha}>
                    <button
                      type="button"
                      className={cn('evo2-commit', active && 'is-active')}
                      aria-pressed={active}
                      data-sha={commit.sha}
                      onClick={() => choose(commit.sha)}
                    >
                      <span className="evo2-commit__date">{formatDate(commit.date)}</span>
                      <span className="evo2-commit__sha">{shortSha(commit.sha)}</span>
                      <span className="evo2-commit__subject">{commit.subject}</span>
                      {commit.label && <span className="evo2-commit__tag">{commit.label}</span>}
                    </button>
                  </li>
                )
              })}
            </ul>
            {server === 'down' && (
              <p className="evo2-notice" role="status">
                Start <code>python -m engine.serve</code> to compare other commits.
              </p>
            )}
            {server === 'checking' && <p className="evo2-notice" role="status">Looking for the analysis server…</p>}
          </section>
        </div>
      </header>

      {compare.phase === 'running' && (
        <p className="evo2-status" role="status" aria-live="polite">
          <span className="evo2-spinner" aria-hidden="true" />
          {compare.progress.stage}… <strong>{formatElapsed(Math.max(clock, compare.progress.elapsed))}</strong>
          <span className="evo2-status__sub">comparing {shortSha(compare.sha)} with {shortSha(current.sha)}</span>
        </p>
      )}
      {compare.phase === 'error' && (
        <p className="evo2-error" role="alert">
          {compare.message}
          <button type="button" className="text-action" onClick={() => choose(baseline.sha)}>Back to the baseline</button>
        </p>
      )}

      {sides && (
        <>
          {sides.check && !sides.check.matches && (
            <p className="evo2-error" role="alert">
              The server's analysis of the current commit ({sides.check.recomputed_overall.toFixed(1)}) differs from this bundle ({sides.check.bundle_overall.toFixed(1)}); the comparison may not be exact.
            </p>
          )}
          <Headline from={sides.from.scores} to={sides.to.scores} diff={sides.diff} numbers={sides.numbers} />
          <Details from={sides.from.scores} to={sides.to.scores} diff={sides.diff} numbers={sides.numbers} />
          <footer className="evo2-foot">
            <span>
              {shortSha(sides.from.sha)} · {formatDate(sides.from.date)} → {shortSha(sides.to.sha)} · {formatDate(sides.to.date)}
            </span>
            <button type="button" className="text-action" onClick={() => navigate({ repo: slug, name: 'findings' })}>
              Read the findings <ArrowUpRightIcon size={13} />
            </button>
          </footer>
        </>
      )}
    </main>
  )
}

// ---- headline numbers -----------------------------------------------------------------------------

function Headline({ from, to, diff, numbers }: { from: HealthScores; to: HealthScores; diff: SnapshotDiff; numbers: DiffNumbers | null }) {
  const delta = to.overall_score - from.overall_score
  const stat = (label: string, value: ReactNode, note?: string, tone?: 'bad' | 'good') => (
    <div className={cn('evo2-stat', tone && `is-${tone}`)}>
      <dt>{label}</dt>
      <dd>{value}</dd>
      {note && <span className="evo2-stat__note">{note}</span>}
    </div>
  )
  return (
    <dl className="evo2-stats" aria-label="Headline numbers">
      {stat('Overall health', <><span>{from.overall_score.toFixed(1)}</span><span className="evo2-stat__to" aria-hidden="true"> → </span><span className="visually-hidden"> to </span><span>{to.overall_score.toFixed(1)}</span></>, undefined)}
      <div className="evo2-stat evo2-stat--delta">
        <dt>Change</dt>
        <dd><Delta value={delta} /></dd>
      </div>
      {stat('New cycles', numbers ? numbers.newCycles : '—', numbers ? `${numbers.resolvedCycles} resolved` : 'not in this bundle', numbers && numbers.newCycles > 0 ? 'bad' : undefined)}
      {stat('Emerging hotspots', diff.emerging_hotspots.length, undefined, diff.emerging_hotspots.length > 0 ? 'bad' : undefined)}
      {stat('Boundary violations', numbers ? numbers.newViolations : '—', numbers ? `new · ${numbers.resolvedViolations} resolved` : 'not in this bundle', numbers && numbers.newViolations > 0 ? 'bad' : undefined)}
      <div className="evo2-stat evo2-stat--verdict">
        <dt>Verdict</dt>
        <dd>
          <ClassificationStamp classification={diff.classification} label={classificationLabels[diff.classification]} compact />
        </dd>
      </div>
    </dl>
  )
}

// ---- collapsed detail sections --------------------------------------------------------------------

function Section({ title, count, children, defaultOpen = false }: { title: string; count?: number | string; children: ReactNode; defaultOpen?: boolean }) {
  return (
    <details className="evo2-section" open={defaultOpen}>
      <summary>
        <span className="evo2-section__title">{title}</span>
        {count !== undefined && <span className="evo2-section__count">{count}</span>}
        <span className="evo2-section__chevron" aria-hidden="true">▾</span>
      </summary>
      <div className="evo2-section__body">{children}</div>
    </details>
  )
}

function Details({ from, to, diff, numbers }: { from: HealthScores; to: HealthScores; diff: SnapshotDiff; numbers: DiffNumbers | null }) {
  return (
    <div className="evo2-sections">
      <Section title="Health scores" count={`${to.overall_score.toFixed(1)}`}>
        <div className="health-movement__metrics evo2-metrics">
          {healthMetrics.map((metric) => {
            const now = to[metric.key]
            const before = from[metric.key]
            return (
              <div className="health-shift" key={metric.key}>
                <div className="health-shift__top">
                  <span className="eyebrow">{metric.label}</span>
                  <Delta value={now - before} />
                </div>
                <div className="health-shift__numbers">
                  <span className="health-shift__current">{now.toFixed(1)}</span>
                  <span className="health-shift__from">from {before.toFixed(1)}</span>
                </div>
                <div className="health-shift__rail" aria-hidden>
                  <span className="health-shift__baseline" style={{ left: `${before}%` }} />
                  <span className={cn('health-shift__current-mark', `is-${healthTone(now)}`)} style={{ left: `${now}%` }} />
                  <span className="health-shift__span" style={{ left: `${Math.min(before, now)}%`, width: `${Math.abs(now - before)}%` }} />
                </div>
              </div>
            )
          })}
        </div>
      </Section>

      <Section title="Cycles" count={numbers ? `${numbers.newCycles} new · ${numbers.resolvedCycles} resolved` : '—'}>
        <ChangeGroup label="New cycles" count={diff.new_cycles.length} total={numbers?.newCycles} icon={<CycleIcon size={14} />} tone="negative">
          {diff.new_cycles.map((cycle, index) => (
            <div className="change-row change-row--cycle" key={cycle.title}>
              <span className="change-row__index">{String(index + 1).padStart(2, '0')}</span>
              <div className="change-row__body">
                <div className="change-row__title">{cycle.title}</div>
                <CycleChain path={cycle.path} />
              </div>
              <div className="change-row__meta">
                <span>{cycle.introduced_in}</span>
                <span className="mono">w{cycle.weight}</span>
              </div>
            </div>
          ))}
        </ChangeGroup>
        <ChangeGroup label="Resolved cycles" count={diff.resolved_cycles.length} total={numbers?.resolvedCycles} icon={<CycleIcon size={14} />} tone="positive">
          {diff.resolved_cycles.map((cycle) => (
            <div className="change-row change-row--resolved" key={cycle.title}>
              <span className="change-row__index"><span className="check-mark">✓</span></span>
              <div className="change-row__body">
                <div className="change-row__title">{cycle.title}</div>
                <CycleChain path={cycle.path} resolved />
              </div>
              <div className="change-row__meta"><span>{cycle.introduced_in}</span></div>
            </div>
          ))}
        </ChangeGroup>
      </Section>

      <Section title="Hotspots" count={diff.emerging_hotspots.length}>
        <ChangeGroup label="Emerging hotspots" count={diff.emerging_hotspots.length} icon={<SparkIcon size={14} />} tone="negative">
          {diff.emerging_hotspots.map((hotspot, index) => (
            <div className="change-row change-row--hotspot" key={hotspot.file_path}>
              <span className="change-row__index">{String(index + 1).padStart(2, '0')}</span>
              <div className="change-row__body">
                <div className="change-row__title">{hotspot.file_path.split('/').pop()}</div>
                <div className="change-row__sub">
                  {hotspot.module}
                  <span className="dot-sep">·</span>
                  {hotspot.note}
                </div>
                <div className="hotspot-meter"><span style={{ width: `${hotspot.hotspot_score}%` }} /></div>
              </div>
              <div className="change-row__meta">
                <span className="mono">{hotspot.churn_growth}</span>
                <span className="hotspot-score">{hotspot.hotspot_score}</span>
              </div>
            </div>
          ))}
        </ChangeGroup>
      </Section>

      <Section title="Boundary violations" count={numbers ? numbers.newViolations : '—'}>
        <ChangeGroup label="New boundary violations" count={diff.new_layer_violations.length} total={numbers?.newViolations} icon={<LayersIcon size={14} />} tone="negative">
          {diff.new_layer_violations.map((violation, index) => (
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
      </Section>

      <Section title="Healthy refactors" count={diff.healthy_refactors.length}>
        <ChangeGroup label="Healthy refactors" count={diff.healthy_refactors.length} icon={<ArrowUpRightIcon size={14} />} tone="positive">
          {diff.healthy_refactors.map((refactor) => (
            <div className="change-row change-row--refactor" key={refactor.module}>
              <span className="change-row__index"><span className="check-mark">✓</span></span>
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
      </Section>

      <Section title="AI assistance" count={classificationLabels[diff.classification]}>
        <div className="evo2-ai" data-classification={diff.classification}>
          <ClassificationStamp classification={diff.classification} label={classificationLabels[diff.classification]} />
          {diff.ai_assistance ? (
            <>
              <p>
                {diff.ai_assistance.ai_commits.toLocaleString('en-US')} of {diff.ai_assistance.commits_total.toLocaleString('en-US')} commits
                since {formatDate(diff.ai_assistance.since)} declare AI assistance ({diff.ai_assistance.ai_share_pct}%).
              </p>
              <ul className="evo2-tools" aria-label="Tools declared in commits">
                {Object.entries(diff.ai_assistance.tools).map(([tool, count]) => <li key={tool}>{tool} <strong>{count}</strong></li>)}
              </ul>
            </>
          ) : (
            <p>{diff.verdict_note}</p>
          )}
        </div>
      </Section>
    </div>
  )
}

function CycleChain({ path, resolved }: { path: string[]; resolved?: boolean }) {
  return (
    <div className={cn('cycle-chain', resolved && 'cycle-chain--resolved')}>
      {path.map((step, index) => (
        <span key={`${step}-${index}`}>
          <span>{step}</span>
          {index < path.length - 1 && <span className="cycle-chain__arrow">→</span>}
        </span>
      ))}
    </div>
  )
}

function ChangeGroup({ label, count, total, icon, tone, children }: {
  label: string
  count: number
  /** Number from the counts when the list is empty: the data has no per-item detail. */
  total?: number
  icon: ReactNode
  tone: 'positive' | 'negative'
  children: ReactNode
}) {
  return (
    <section className={cn('change-group', `change-group--${tone}`)}>
      <header className="change-group__head">
        <span className="change-group__label">{icon}{label}</span>
        <span className="change-group__count">{count === 0 && total === undefined ? '—' : String(Math.max(count, total ?? 0)).padStart(2, '0')}</span>
      </header>
      <div className="change-group__list">
        {count > 0 ? children : total === undefined ? <p className="evo2-none">Not part of this bundle.</p> : total === 0 ? <p className="evo2-none">None.</p> : <p className="evo2-none">{total} found; the per-item detail is not part of the data.</p>}
      </div>
    </section>
  )
}
