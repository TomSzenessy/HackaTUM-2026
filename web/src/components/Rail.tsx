import type { Route } from '../types'
import { cn } from '../lib/format'
import {
  AtlasIcon,
  EvolutionIcon,
  FileIcon,
  FindingsIcon,
  LogoMark,
  OverviewIcon,
} from './Icons'

interface RailProps {
  route: Route
  navigate: (route: Route) => void
  findingCount: number
}

const items = [
  { name: 'overview' as const, label: 'Overview', icon: OverviewIcon },
  { name: 'atlas' as const, label: 'Atlas', icon: AtlasIcon },
  { name: 'files' as const, label: 'Inspector', icon: FileIcon },
  { name: 'findings' as const, label: 'Findings', icon: FindingsIcon },
  { name: 'evolution' as const, label: 'Evolution', icon: EvolutionIcon },
]

export function Rail({ route, navigate, findingCount }: RailProps) {
  return (
    <aside className="rail" aria-label="Primary">
      <button
        type="button"
        className="rail-brand"
        aria-label="checkGPT — overview"
        onClick={() => navigate({ repo: route.repo, name: 'overview' })}
      >
        <LogoMark />
        <span className="rail-wordmark">checkGPT</span>
      </button>

      <nav className="rail-nav">
        {items.map((item) => {
          const active =
            item.name === 'findings'
              ? route.name === 'findings' || route.name === 'finding'
              : route.name === item.name
          const Icon = item.icon
          return (
            <button
              type="button"
              key={item.name}
              className={cn('rail-item', active && 'is-active')}
              onClick={() =>
                navigate({
                  repo: route.repo,
                  name: item.name,
                })
              }
              aria-current={active ? 'page' : undefined}
            >
              <span className="rail-item-icon">
                <Icon size={19} />
                {item.name === 'findings' && <span className="rail-badge">{findingCount}</span>}
              </span>
              <span className="rail-item-label">{item.label}</span>
            </button>
          )
        })}
      </nav>

      <div className="rail-foot">
        <span className="rail-foot-mark">v1</span>
        <span className="rail-foot-rule" />
        <span className="rail-foot-vertical">ARCHITECTURE INTELLIGENCE</span>
      </div>
    </aside>
  )
}
