import type { Route } from '../types'
import { cn } from '../lib/format'
import {
  AtlasIcon,
  EvolutionIcon,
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
  { name: 'atlas' as const, label: 'Atlas', icon: AtlasIcon },
  { name: 'overview' as const, label: 'Overview', icon: OverviewIcon },
  { name: 'findings' as const, label: 'Findings', icon: FindingsIcon },
  { name: 'evolution' as const, label: 'Evolution', icon: EvolutionIcon },
]

export function Rail({ route, navigate, findingCount }: RailProps) {
  return (
    <aside className="rail" aria-label="Primary">
      <button
        type="button"
        className="rail-brand"
        aria-label="checkgtp — atlas"
        onClick={() => navigate({ repo: route.repo, name: 'atlas' })}
      >
        <LogoMark />
        <span className="rail-wordmark">checkgtp</span>
      </button>

      <nav className="rail-nav">
        {items.map((item) => {
          const active =
            item.name === 'findings'
              ? route.name === 'findings' || route.name === 'finding'
              : route.name === item.name || (item.name === 'atlas' && route.name === 'files')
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
