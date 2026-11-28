import { useCallback, useEffect, useState } from 'react'
import type { Route } from './types'
import { CommandPalette } from './components/CommandPalette'
import { LogoMark } from './components/Icons'
import { Rail } from './components/Rail'
import { Topbar } from './components/Topbar'
import { useRepositories, useRepoBundle } from './lib/data'
import { useKeydown } from './lib/hooks'
import { routeToHash, useRoute } from './lib/router'
import { AtlasPage } from './pages/AtlasPage'
import { CasePage } from './pages/CasePage'
import { EvolutionPage } from './pages/EvolutionPage'
import { FindingsPage } from './pages/FindingsPage'
import { InspectorPage } from './pages/InspectorPage'
import { OverviewPage } from './pages/OverviewPage'

export default function App() {
  const { route, navigate } = useRoute()
  const { repositories, loading: repositoriesLoading, error: repositoriesError } =
    useRepositories()
  const {
    bundle,
    loading: bundleLoading,
    error: bundleError,
  } = useRepoBundle(route.repo, repositories, repositories.length > 0)
  const [paletteOpen, setPaletteOpen] = useState(false)

  useEffect(() => {
    if (!repositories.length) return
    if (!repositories.some((repo) => repo.slug === route.repo)) {
      navigate({ repo: repositories[0].slug, name: 'overview' }, { replace: true })
    }
  }, [repositories, route.repo, navigate])

  useEffect(() => {
    if (!bundle) return
    const labels: Record<string, string> = {
      overview: 'Overview',
      atlas: 'System atlas',
      files: 'File inspector',
      findings: 'Findings',
      finding: 'Case file',
      evolution: 'Evolution',
    }
    document.title = `${bundle.report.meta.short_name} · ${labels[route.name]} — checkGPT`
  }, [bundle, route.name])

  useKeydown(
    (event) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((open) => !open)
      }
      if (event.key === 'Escape' && paletteOpen) {
        setPaletteOpen(false)
      }
    },
    [paletteOpen]
  )

  const onSelectRepo = useCallback(
    (slug: string) => {
      if (slug === route.repo) return
      navigate({
        repo: slug,
        name: route.name === 'finding' ? 'findings' : route.name,
      })
    },
    [navigate, route.name, route.repo]
  )

  if (repositoriesError || bundleError) {
    return (
      <div className="fatal">
        <LogoMark size={34} />
        <span className="eyebrow">Failed to read snapshot</span>
        <h1>The data could not be loaded.</h1>
        <p>{repositoriesError ?? bundleError}</p>
        <button type="button" className="primary-button" onClick={() => window.location.reload()}>
          Retry
        </button>
      </div>
    )
  }

  if (repositoriesLoading || !bundle || (bundleLoading && route.repo !== bundle.summary.slug)) {
    return <BootScreen />
  }

  const pageKey = routeToHash(route)
  const currentRepository =
    repositories.find((repo) => repo.slug === bundle.summary.slug) ?? bundle.summary
  const findingCount = bundle.report.findings.length

  return (
    <div className="app">
      <Rail
        route={route}
        navigate={(next) => navigate(next)}
        findingCount={findingCount}
      />
      <div className="app-main">
        <Topbar
          repositories={repositories}
          current={currentRepository}
          meta={bundle.report.meta}
          onSelectRepo={onSelectRepo}
          onOpenSearch={() => setPaletteOpen(true)}
        />
        <div className="view" key={pageKey}>
          {route.name === 'overview' && (
            <OverviewPage
              bundle={bundle}
              repositories={repositories}
              navigate={navigate}
            />
          )}
          {route.name === 'atlas' && (
            <AtlasPage
              bundle={bundle}
              initialModuleId={route.moduleId}
              navigate={navigate}
            />
          )}
          {route.name === 'files' && (
            <InspectorPage
              bundle={bundle}
              initialFileId={route.fileId}
              navigate={navigate}
            />
          )}
          {route.name === 'findings' && <FindingsPage bundle={bundle} navigate={navigate} />}
          {route.name === 'finding' && (
            <CasePage
              bundle={bundle}
              findingId={route.findingId ?? ''}
              navigate={navigate}
            />
          )}
          {route.name === 'evolution' && (
            <EvolutionPage bundle={bundle} navigate={navigate} />
          )}
        </div>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        repositories={repositories}
        currentRepo={currentRepository}
        bundle={bundle}
        navigate={navigate}
      />
    </div>
  )
}

function BootScreen() {
  return (
    <div className="boot">
      <div className="boot__mark">
        <LogoMark size={36} />
      </div>
      <span className="boot__word">checkGPT</span>
      <span className="eyebrow boot__label">Architecture intelligence</span>
      <div className="boot__rule">
        <span />
      </div>
      <span className="boot__status">Reading deterministic snapshot</span>
    </div>
  )
}
