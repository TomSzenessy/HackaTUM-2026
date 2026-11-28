import { useEffect, useId, useMemo, useState } from 'react'
import type { CommitTopicsExport } from '../types'
import { assessCommitTopics, commitUrl, topCoChangedPaths } from '../lib/commitTopics'
import { loadCommitTopics } from '../lib/data'
import { pluralize } from '../lib/format'
import { ChevronDownIcon } from './Icons'

interface CommitTopicsPanelProps {
  slug: string
  snapshot: string
  available: boolean
}

type LoadResult = { data: CommitTopicsExport } | { error: true }
const PAGE_SIZE = 8

export function CommitTopicsPanel({ slug, snapshot, available }: CommitTopicsPanelProps) {
  const [request, setRequest] = useState(0)
  const [result, setResult] = useState<LoadResult | null>(null)

  useEffect(() => {
    if (!available || !request) return
    const controller = new AbortController()
    loadCommitTopics(slug, snapshot, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setResult({ data })
      })
      .catch(() => {
        if (!controller.signal.aborted) setResult({ error: true })
      })
    return () => controller.abort()
  }, [slug, snapshot, available, request])

  function retry() {
    setResult(null)
    setRequest((previous) => previous + 1)
  }

  return (
    <details
      className="commit-topics"
      onToggle={(event) => {
        if (event.currentTarget.open) setRequest((previous) => Math.max(previous, 1))
      }}
    >
      <summary className="commit-topics__summary">
        <span>Commit topics</span>
        <ChevronDownIcon size={20} />
      </summary>
      <div className="commit-topics__body">
        {!available ? (
          <p>Commit topics are unavailable for this snapshot. Regenerate its export with embeddings enabled to explore them.</p>
        ) : result === null ? (
          <p role="status">Loading commit topics…</p>
        ) : 'error' in result ? (
          <div>
            <p role="alert">Commit topics could not be loaded for this snapshot.</p>
            <button className="commit-topics__button" type="button" onClick={retry}>Retry</button>
          </div>
        ) : result.data.commits.length === 0 ? (
          <p>No commits were available in the exported history.</p>
        ) : (
          <CommitTopicsResults data={result.data} />
        )}
      </div>
    </details>
  )
}

function CommitTopicsResults({ data }: { data: CommitTopicsExport }) {
  const available = data.commits.length
  const initial = Math.min(100, available)
  const [windowSize, setWindowSize] = useState(initial)
  const [draft, setDraft] = useState(String(initial))
  const [limit, setLimit] = useState(PAGE_SIZE)
  const inputId = useId()
  const helpId = useId()
  const valid = /^[0-9]+$/.test(draft) && Number(draft) >= 1 && Number(draft) <= available
  const { files, skipped } = useMemo(() => assessCommitTopics(data, windowSize), [data, windowSize])

  function changeWindow(value: string) {
    setDraft(value)
    const count = Number(value)
    if (/^[0-9]+$/.test(value) && count >= 1 && count <= available) {
      setWindowSize(count)
      setLimit(PAGE_SIZE)
    }
  }

  return (
    <>
      <p>
        Explore files changed repeatedly for different topics. Topics come from commit messages.
        Each result has at least two topics backed by two commits each and suggests a file may span several responsibilities.
      </p>
      <div className="commit-topics__controls">
        <label htmlFor={inputId}>Recent commits</label>
        <input
          id={inputId}
          type="number"
          inputMode="numeric"
          min={1}
          max={available}
          step={1}
          value={draft}
          aria-describedby={helpId}
          aria-invalid={!valid}
          onChange={(event) => changeWindow(event.currentTarget.value)}
          onBlur={() => setDraft(String(windowSize))}
        />
        <span id={helpId}>
          {valid ? `Up to ${available} exported` : `Enter a whole number from 1 to ${available}.`}
        </span>
      </div>
      <p className="commit-topics__status" role="status">
        {pluralize(files.length, 'candidate file')} · {pluralize(windowSize, 'commit')} · {skipped} skipped
      </p>
      {(data.embedding_model || data.embedding_backend || data.shallow) && (
        <p className="commit-topics__status">
          {[data.embedding_backend, data.embedding_model].filter(Boolean).join(' / ')}
          {data.shallow && <> {data.embedding_model || data.embedding_backend ? '· ' : ''}Shallow Git history</>}
        </p>
      )}
      {files.length === 0 ? (
        <div>
          <p>No files meet the evidence threshold in this window.</p>
          {windowSize < available && <p>Increase the commit count to include more history.</p>}
        </div>
      ) : (
        <ol className="commit-topics__results">
          {files.slice(0, limit).map(({ path, fanIn, totalCommits, topics }) => (
            <li key={path} className="commit-topics__result">
              <h3><code>{path}</code></h3>
              <p className="commit-topics__status">
                {pluralize(topics.length, 'supported topic')} · {pluralize(totalCommits, 'eligible change')}
                {' · '}{pluralize(fanIn, 'direct import', 'direct imports')} into this file
              </p>
              <ul className="commit-topics__groups">
                {topics.map(({ id, commits }) => {
                  const coChanged = topCoChangedPaths(path, commits)
                  return (
                    <li key={id}>
                      <h4>Topic {id} · {pluralize(commits.length, 'commit')} ({Math.round(commits.length * 100 / totalCommits)}%)</h4>
                      <ul className="commit-topics__evidence">
                        {commits.slice(0, 2).map(({ sha, subject }) => {
                          const href = commitUrl(data.commit_url_prefix, sha)
                          const shortSha = sha.slice(0, 12)
                          return (
                            <li key={sha}>
                              <span>{subject}</span>{' '}
                              {href ? (
                                <a href={href} aria-label={`Open commit ${sha}`}><code>{shortSha}</code></a>
                              ) : (
                                <code title={sha}>{shortSha}</code>
                              )}
                            </li>
                          )
                        })}
                      </ul>
                      {coChanged.length > 0 && (
                        <p className="commit-topics__status">
                          Other files changed in these commits: {coChanged.map((other, index) => (
                            <span key={other}>{index > 0 && ', '}<code>{other}</code></span>
                          ))}
                        </p>
                      )}
                    </li>
                  )
                })}
              </ul>
            </li>
          ))}
        </ol>
      )}
      {files.length > limit && (
        <button
          className="commit-topics__button"
          type="button"
          onClick={() => setLimit((previous) => previous + PAGE_SIZE)}
        >
          Show more files ({files.length - limit} remaining)
        </button>
      )}
    </>
  )
}
