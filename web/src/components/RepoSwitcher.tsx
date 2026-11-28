import { useEffect, useRef, useState } from 'react'
import type { RepoSummary } from '../types'
import { prefetchOtherBundles } from '../lib/data'
import { classificationLabels, formatSigned, cn } from '../lib/format'
import { ChevronDownIcon } from './Icons'

interface RepoSwitcherProps {
  repositories: RepoSummary[]
  current: RepoSummary
  onSelect: (slug: string) => void
}

export function RepoSwitcher({ repositories, current, onSelect }: RepoSwitcherProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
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

  const warm = () => prefetchOtherBundles(current.slug, repositories)

  return (
    <div className="repo-switcher" ref={rootRef} onPointerEnter={warm} onFocus={warm}>
      <button
        type="button"
        className={cn('repo-trigger', open && 'is-open')}
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="listbox"
      >
        <span className="repo-trigger__org">{current.name.split('/')[0]}</span>
        <span className="repo-trigger__slash">/</span>
        <span className="repo-trigger__name">{current.name.split('/')[1]}</span>
        <span className="repo-trigger__dot" data-classification={current.classification} />
        <ChevronDownIcon size={14} className="repo-trigger__chevron" />
      </button>

      {open && (
        <div className="repo-popover" role="listbox" aria-label="Repositories">
          <header className="repo-popover__head">
            <span>Repositories</span>
            <span className="mono muted">{repositories.length} analysed</span>
          </header>
          <div className="repo-popover__list">
            {repositories.map((repo, index) => {
              const active = repo.slug === current.slug
              return (
                <button
                  type="button"
                  key={repo.slug}
                  role="option"
                  aria-selected={active}
                  className={cn('repo-option', active && 'is-active')}
                  onClick={() => {
                    setOpen(false)
                    onSelect(repo.slug)
                  }}
                >
                  <span className="repo-option__index">{String(index + 1).padStart(2, '0')}</span>
                  <span className="repo-option__body">
                    <span className="repo-option__name">{repo.short_name}</span>
                    <span className="repo-option__meta">{repo.name}</span>
                    <span className="repo-option__langs">{repo.languages.join(' + ')}</span>
                  </span>
                  <span className="repo-option__right">
                    <span className="repo-option__score">
                      {repo.overall_score.toFixed(1)}
                      <small>{formatSigned(repo.delta)}</small>
                    </span>
                    <span className="repo-option__classification">
                      {classificationLabels[repo.classification]}
                    </span>
                  </span>
                  <span className="repo-option__arrow">↗</span>
                </button>
              )
            })}
          </div>
          <footer className="repo-popover__foot">
            <span className="status-dot" />
            Same deterministic snapshot for every repository
          </footer>
        </div>
      )}
    </div>
  )
}
