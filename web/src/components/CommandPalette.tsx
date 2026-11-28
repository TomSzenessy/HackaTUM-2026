import { useEffect, useMemo, useRef, useState } from 'react'
import type { RepoBundle, RepoSummary, Route } from '../types'
import {
  categoryShort,
  cn,
  formatSigned,
  healthTone,
  lowerFirst,
} from '../lib/format'
import {
  AtlasIcon,
  EvolutionIcon,
  FindingsIcon,
  OverviewIcon,
  SearchIcon,
} from './Icons'

interface CommandPaletteProps {
  open: boolean
  onClose: () => void
  repositories: RepoSummary[]
  currentRepo: RepoSummary
  bundle: RepoBundle
  navigate: (route: Route) => void
}

interface Command {
  id: string
  group: 'Go to' | 'Findings' | 'Files' | 'Modules' | 'Repositories'
  label: string
  description: string
  hint?: string
  icon: 'overview' | 'atlas' | 'findings' | 'evolution' | 'finding' | 'module' | 'file' | 'repo'
  keywords: string
  action: () => void
}

const groupOrder: Command['group'][] = ['Go to', 'Findings', 'Files', 'Modules', 'Repositories']

function CommandGlyph({ kind }: { kind: Command['icon'] }) {
  if (kind === 'overview') return <OverviewIcon size={17} />
  if (kind === 'atlas' || kind === 'module') return <AtlasIcon size={17} />
  if (kind === 'findings' || kind === 'finding' || kind === 'file') return <FindingsIcon size={17} />
  if (kind === 'evolution') return <EvolutionIcon size={17} />
  return <span className="palette-repo-glyph">R</span>
}

export function CommandPalette({
  open,
  onClose,
  repositories,
  currentRepo,
  bundle,
  navigate,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const activeOptionRef = useRef<HTMLButtonElement>(null)

  const { report } = bundle

  const commands = useMemo<Command[]>(() => {
    const closeAnd = (action: () => void) => () => {
      action()
      onClose()
    }

    const goTo: Command[] = [
      {
        id: 'go-overview',
        group: 'Go to',
        label: 'Overview',
        description: 'Health, system map and top findings',
        hint: 'G O',
        icon: 'overview',
        keywords: 'home dashboard health',
        action: closeAnd(() => navigate({ repo: currentRepo.slug, name: 'overview' })),
      },
      {
        id: 'go-atlas',
        group: 'Go to',
        label: 'System atlas',
        description: 'All modules and dependency edges',
        hint: 'G A',
        icon: 'atlas',
        keywords: 'graph map modules architecture',
        action: closeAnd(() => navigate({ repo: currentRepo.slug, name: 'atlas' })),
      },
      {
        id: 'go-findings',
        group: 'Go to',
        label: 'Findings',
        description: 'Ten deterministic investigations',
        hint: 'G F',
        icon: 'findings',
        keywords: 'signals findings investigations issues',
        action: closeAnd(() => navigate({ repo: currentRepo.slug, name: 'findings' })),
      },
      {
        id: 'go-evolution',
        group: 'Go to',
        label: 'Evolution',
        description: 'Snapshot diff from 28 February',
        hint: 'G E',
        icon: 'evolution',
        keywords: 'diff snapshot change history',
        action: closeAnd(() => navigate({ repo: currentRepo.slug, name: 'evolution' })),
      },
    ]

    const findings: Command[] = report.findings.map((finding) => ({
      id: `finding-${finding.id}`,
      group: 'Findings',
      label: finding.title,
      description: `${String(finding.rank).padStart(2, '0')} · ${categoryShort[finding.category]} · impact ${finding.impact_score}`,
      hint: finding.severity,
      icon: 'finding',
      keywords: `${finding.title} ${finding.category} ${finding.severity} ${finding.deterministic_facts.join(' ')}`,
      action: closeAnd(() =>
        navigate({ repo: currentRepo.slug, name: 'finding', findingId: finding.id })
      ),
    }))

    const modules: Command[] = report.graph.modules.map((module) => ({
      id: `module-${module.id}`,
      group: 'Modules',
      label: module.name,
      description: `${lowerFirst(module.layer)} · ${module.file_count} files · health ${module.health_score}`,
      hint: `${module.fan_in} in`,
      icon: 'module',
      keywords: `${module.name} ${module.full_name} ${module.layer}`,
      action: closeAnd(() =>
        navigate({ repo: currentRepo.slug, name: 'atlas', moduleId: module.id })
      ),
    }))

    const inspections = report.file_inspections ?? {}
    const files: Command[] = report.graph.files.map((file) => {
      const insp = inspections[file.id]
      const symText = insp?.symbols?.map((s) => s.name).join(' ') ?? ''
      const docText = insp?.related_docs?.map((d) => `${d.title} ${d.path}`).join(' ') ?? ''
      const peerText = insp?.similar_files?.map((p) => p.label).join(' ') ?? ''
      const blast = file.blast_radius?.files ?? 0
      const name = file.path.split('/').pop() ?? file.path
      return {
        id: `file-${file.id}`,
        group: 'Files',
        label: name,
        description: `${file.path}${blast ? ` · blast ${blast} files` : ''}`,
        hint: `hotspot ${file.hotspot_score}`,
        icon: 'file',
        keywords: `${file.path} ${file.language} ${symText} ${docText} ${peerText}`,
        action: closeAnd(() =>
          navigate({ repo: currentRepo.slug, name: 'files', fileId: file.id })
        ),
      }
    })

    const repos: Command[] = repositories
      .filter((repo) => repo.slug !== currentRepo.slug)
      .map((repo) => ({
        id: `repo-${repo.slug}`,
        group: 'Repositories',
        label: repo.name,
        description: `${repo.languages.join(' + ')} · health ${repo.overall_score.toFixed(1)}`,
        hint: `${formatSigned(repo.delta)}`,
        icon: 'repo',
        keywords: `${repo.name} ${repo.languages.join(' ')}`,
        action: closeAnd(() => navigate({ repo: repo.slug, name: 'overview' })),
      }))

    return [...goTo, ...findings, ...files, ...modules, ...repos]
  }, [report, repositories, currentRepo, navigate, onClose])

  const normalized = query.trim().toLowerCase()
  const filtered = useMemo(() => {
    if (!normalized) {
      return commands.filter(
        (command) =>
          command.group === 'Go to' ||
          (command.group === 'Findings' && ['01', '02', '03'].includes(command.description.slice(0, 2)))
      )
    }
    const terms = normalized.split(/\s+/)
    return commands.filter((command) => {
      const haystack = `${command.label} ${command.description} ${command.keywords}`.toLowerCase()
      return terms.every((term) => haystack.includes(term))
    })
  }, [commands, normalized])

  const grouped = useMemo(() => {
    return groupOrder
      .map((group) => ({
        group,
        items: filtered.filter((command) => command.group === group).slice(0, 6),
      }))
      .filter((section) => section.items.length > 0)
  }, [filtered])

  const flat = useMemo(() => grouped.flatMap((section) => section.items), [grouped])

  useEffect(() => {
    if (!open) return
    setQuery('')
    setActiveIndex(0)
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30)
    document.body.classList.add('palette-open')
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => {
      window.clearTimeout(timer)
      document.body.classList.remove('palette-open')
      document.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  useEffect(() => {
    setActiveIndex((index) => Math.min(index, Math.max(flat.length - 1, 0)))
  }, [flat.length])

  useEffect(() => {
    activeOptionRef.current?.scrollIntoView({ block: 'nearest' })
  }, [activeIndex])

  if (!open) return null

  const selectIndex = (index: number) => {
    const command = flat[index]
    if (command) command.action()
  }

  const onInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((index) => (flat.length ? (index + 1) % flat.length : 0))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((index) => (flat.length ? (index - 1 + flat.length) % flat.length : 0))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      selectIndex(activeIndex)
    }
  }

  let runningIndex = 0

  return (
    <div
      className="palette-backdrop"
      role="presentation"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <div className="palette__search">
          <SearchIcon size={20} />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setActiveIndex(0)
            }}
            onKeyDown={onInputKeyDown}
            placeholder="Find a module, finding or view…"
            aria-label="Search commands"
            autoComplete="off"
            spellCheck={false}
          />
          <kbd>esc</kbd>
        </div>

        <div className="palette__body" ref={listRef}>
          {grouped.length === 0 && (
            <div className="palette__empty">
              <span className="eyebrow">No matches</span>
              <p>Try a module like “assessment” or a category like “cycle”.</p>
            </div>
          )}
          {grouped.map((section) => (
            <div className="palette__group" key={section.group}>
              <div className="palette__group-label">
                <span>{section.group}</span>
                <span>{section.items.length}</span>
              </div>
              {section.items.map((command) => {
                const index = runningIndex++
                const active = index === activeIndex
                return (
                  <button
                    type="button"
                    ref={active ? activeOptionRef : undefined}
                    key={command.id}
                    className={cn('palette__item', active && 'is-active')}
                    onPointerMove={() => setActiveIndex(index)}
                    onClick={() => selectIndex(index)}
                  >
                    <span className="palette__item-icon">
                      <CommandGlyph kind={command.icon} />
                    </span>
                    <span className="palette__item-copy">
                      <span className="palette__item-label">{command.label}</span>
                      <span className="palette__item-description">{command.description}</span>
                    </span>
                    {command.hint && (
                      <span
                        className={cn(
                          'palette__item-hint',
                          command.hint === 'critical' && 'is-critical',
                          command.hint === 'high' && 'is-high'
                        )}
                      >
                        {command.hint}
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
          ))}
        </div>

        <footer className="palette__foot">
          <span>
            <kbd>↑</kbd><kbd>↓</kbd> navigate
          </span>
          <span>
            <kbd>↵</kbd> open
          </span>
          <span>
            <kbd>esc</kbd> close
          </span>
          <span className="palette__foot-brand">
            <span className={cn('health-dot', healthTone(currentRepo.overall_score))} />
            {currentRepo.name} · S{currentRepo.snapshot_label}
          </span>
        </footer>
      </div>
    </div>
  )
}
