// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CommitTopicEntry, CommitTopicsExport } from '../types'
import { assessCommitTopics, commitUrl, topCoChangedPaths } from '../lib/commitTopics'
import { CommitTopicsPanel } from './CommitTopicsPanel'

const path = 'src/SharedService.java'
const config = 'src/Configuration.java'
const other = 'src/OtherService.java'

function commit(id: number, topic: number | null, subject: string, files: string[]): CommitTopicEntry {
  return { sha: id.toString(16).padStart(40, '0'), subject, topic, files, skipped: topic === null ? 'mass_change' : null }
}

const data: CommitTopicsExport = {
  schema_version: 1,
  snapshot: '0123456789abcdef0123456789abcdef01234567',
  shallow: true,
  embedding_backend: 'local-tfidf',
  embedding_model: 'tfidf',
  commit_url_prefix: 'https://github.com/owner/repo/commit/',
  commits: [
    commit(1, 1, 'Add billing tax validation', [path, config, other]),
    commit(2, 1, 'Update billing tax validation', [path, config, other]),
    commit(3, null, 'Format files', [path, config]),
    commit(4, 2, 'Add notification delivery', [path, config]),
    commit(5, 2, 'Update notification delivery', [path, config, other]),
    commit(6, 3, 'Admin report timezone', [path, path]),
  ],
  files: {
    [path]: { role: 'logic', fan_in: 80 },
    [config]: { role: 'config', fan_in: 10 },
    [other]: { role: 'logic', fan_in: 0 },
  },
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('commit topic evidence', () => {
  it('requires two commits per topic and keeps excluded commits in the selectable window', () => {
    expect(assessCommitTopics(data, 4)).toEqual({ files: [], skipped: 1 })
    const { files, skipped } = assessCommitTopics(data, 6)
    expect(skipped).toBe(1)
    expect(files.map((file) => file.path)).toEqual([path])
    expect(files[0]).toMatchObject({ fanIn: 80, totalCommits: 5, supportedCommits: 4 })
    expect(files[0].topics.map(({ id, commits }) => [id, commits.length])).toEqual([[1, 2], [2, 2]])
    expect(topCoChangedPaths(path, files[0].topics[0].commits)).toEqual([config, other])
  })

  it('uses validated GitHub URLs for full commit hashes only', () => {
    const sha = data.commits[0].sha
    expect(commitUrl(data.commit_url_prefix, sha)).toBe(`https://github.com/owner/repo/commit/${sha}`)
    expect(commitUrl('https://github.com.evil/owner/repo/commit/', sha)).toBeUndefined()
    expect(commitUrl(data.commit_url_prefix, '0123456')).toBeUndefined()
  })
})

describe('CommitTopicsPanel', () => {
  it('loads evidence on open and recomputes it for a valid window', async () => {
    const fetch = vi.fn(async () => Response.json(data))
    vi.stubGlobal('fetch', fetch)
    render(<CommitTopicsPanel slug="an example" snapshot={data.snapshot.slice(0, 12)} available />)
    expect(fetch).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('Commit topics'))
    await screen.findByRole('heading', { name: path })
    expect(fetch).toHaveBeenCalledWith('/data/an%20example/commit_topics.json', expect.anything())
    expect(screen.getByText('Topic 1 · 2 commits (40%)')).toBeTruthy()
    expect(screen.getByRole('link', { name: `Open commit ${data.commits[0].sha}` }).getAttribute('href'))
      .toBe(`https://github.com/owner/repo/commit/${data.commits[0].sha}`)
    expect(screen.getByText('Shallow Git history', { exact: false })).toBeTruthy()

    const input = screen.getByRole('spinbutton', { name: 'Recent commits' })
    fireEvent.change(input, { target: { value: '0' } })
    expect(input.getAttribute('aria-invalid')).toBe('true')
    expect(screen.getByRole('heading', { name: path })).toBeTruthy()
    fireEvent.change(input, { target: { value: '4' } })
    expect(screen.queryByRole('heading', { name: path })).toBeNull()
    expect(screen.getByText('No files meet the evidence threshold in this window.')).toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('reports missing exports and retries a mismatched export', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(Response.json({ ...data, snapshot: 'different' }))
      .mockResolvedValueOnce(Response.json(data))
    vi.stubGlobal('fetch', fetch)
    const view = render(<CommitTopicsPanel key="old" slug="old" snapshot="old" available={false} />)
    fireEvent.click(screen.getByText('Commit topics'))
    expect(screen.getByText(/unavailable for this snapshot/)).toBeTruthy()
    expect(fetch).not.toHaveBeenCalled()

    view.rerender(<CommitTopicsPanel key="new" slug="new" snapshot={data.snapshot} available />)
    fireEvent.click(screen.getByText('Commit topics'))
    await screen.findByRole('alert')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await screen.findByRole('heading', { name: path })
    expect(fetch).toHaveBeenCalledTimes(2)
  })
})
