import { useEffect, useRef, useState } from 'react'
import type { RepoMeta, RepoSummary } from '../types'
import { compactNumber, formatDate, formatNumber, shortSha } from '../lib/format'
import { CheckIcon, ChevronDownIcon, CopyIcon, LogoMark, SearchIcon } from './Icons'
import { RepoSwitcher } from './RepoSwitcher'

interface TopbarProps {
  repositories: RepoSummary[]
  current: RepoSummary
  meta: RepoMeta
  onSelectRepo: (slug: string) => void
  onOpenSearch: () => void
}

export function Topbar({
  repositories,
  current,
  meta,
  onSelectRepo,
  onOpenSearch,
}: TopbarProps) {
  return (
    <header className="topbar">
      <div className="topbar__left">
        <div className="topbar__mobile-brand" aria-label="checkGPT">
          <LogoMark size={18} />
          <span>checkGPT</span>
        </div>
        <span className="topbar__label">Repository</span>
        <RepoSwitcher repositories={repositories} current={current} onSelect={onSelectRepo} />
      </div>

      <div className="topbar__right">
        <RunReceipt meta={meta} />
        <span className="topbar__divider" />
        <button type="button" className="search-trigger" onClick={onOpenSearch}>
          <SearchIcon size={15} />
          <span>Search</span>
          <kbd>⌘K</kbd>
        </button>
      </div>
    </header>
  )
}

function RunReceipt({ meta }: { meta: RepoMeta }) {
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    setCopied(false)
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  async function copyHash() {
    try {
      await navigator.clipboard.writeText(meta.determinism_hash)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="run" ref={rootRef}>
      <button
        type="button"
        className={`run-trigger ${open ? 'is-open' : ''}`}
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="dialog"
      >
        <span className="run-trigger__live" />
        <span className="run-trigger__label">Snapshot {meta.snapshot_label}</span>
        <span className="run-trigger__date">{formatDate(meta.current_date)}</span>
        <ChevronDownIcon size={12} />
      </button>

      {open && (
        <div className="receipt" role="dialog" aria-label="Review provenance">
          <header className="receipt__head">
            <div>
              <span className="eyebrow">Run receipt</span>
              <h3>Deterministic review</h3>
            </div>
            <span className="receipt__stamp">S/{meta.snapshot_label}</span>
          </header>

          <div className="receipt__status">
            <span className="status-dot" />
            <span>Verified · same inputs, same report</span>
            <span className="mono">{meta.pipeline_runtime_sec.toFixed(1)}s</span>
          </div>

          <dl className="receipt__grid">
            <div>
              <dt>Current snapshot</dt>
              <dd>
                {shortSha(meta.current_commit_sha)} <span>·</span> {formatDate(meta.current_date)}
              </dd>
            </div>
            <div>
              <dt>Baseline</dt>
              <dd>
                {shortSha(meta.baseline_commit_sha)} <span>·</span> {formatDate(meta.baseline_date)}
              </dd>
            </div>
            <div>
              <dt>Code surface</dt>
              <dd>
                {compactNumber(meta.total_loc)} LOC <span>·</span> {formatNumber(meta.total_files)} files
              </dd>
            </div>
            <div>
              <dt>Imports resolved</dt>
              <dd>
                {Object.entries(meta.import_resolution ?? {}).length === 0
                  ? '—'
                  : Object.entries(meta.import_resolution ?? {}).map(([lang, pct], i) => (
                      <span key={lang}>
                        {i > 0 && <span> · </span>}
                        {pct}% {lang === 'typescript' ? 'TS' : 'Java'}
                      </span>
                    ))}
              </dd>
            </div>
            <div>
              <dt>Model spend</dt>
              <dd>
                €{meta.llm_cost_eur.toFixed(2)} <span>·</span>{' '}
                {formatNumber(meta.llm_tokens_used)} tokens
              </dd>
            </div>
            {meta.naive_llm && meta.naive_llm.tokens > 0 && (
              <div>
                <dt>Whole repo into an LLM</dt>
                <dd>
                  {compactNumber(meta.naive_llm.tokens)} tokens <span>·</span> €
                  {meta.naive_llm.cost_eur.toFixed(2)} per read <span>·</span>{' '}
                  {meta.naive_llm.context_windows} context windows
                </dd>
              </div>
            )}
          </dl>

          <button type="button" className="receipt__hash" onClick={copyHash}>
            <span>
              <span className="eyebrow">Determinism hash</span>
              <code>{meta.determinism_hash}</code>
            </span>
            <span className="receipt__copy">
              {copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
              {copied ? 'Copied' : 'Copy'}
            </span>
          </button>

          <footer className="receipt__foot">
            <span>No sampling. No hidden edits. Facts are computed before the model speaks.</span>
          </footer>
        </div>
      )}
    </div>
  )
}
