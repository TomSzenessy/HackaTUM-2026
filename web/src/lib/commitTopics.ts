import type { CommitTopicEntry, CommitTopicsExport } from '../types'

interface SupportedTopic {
  id: number
  commits: CommitTopicEntry[]
}

interface FileEvidence {
  path: string
  fanIn: number
  totalCommits: number
  supportedCommits: number
  topics: SupportedTopic[]
}

function comparePaths(a: string, b: string): number {
  let offset = 0
  for (const character of a) {
    const point = character.codePointAt(0)!
    const difference = point - (b.codePointAt(offset) ?? -1)
    if (difference) return difference
    offset += character.length
  }
  return offset - b.length
}

export function assessCommitTopics(data: CommitTopicsExport, windowSize: number) {
  const byFile = new Map<string, Map<number, CommitTopicEntry[]>>()
  let skipped = 0
  for (const commit of data.commits.slice(0, windowSize)) {
    const { topic } = commit
    if (topic === null || commit.skipped !== null) {
      skipped += 1
      continue
    }
    for (const path of new Set(commit.files)) {
      if (data.files[path]?.role !== 'logic') continue
      const byTopic = byFile.get(path) ?? new Map<number, CommitTopicEntry[]>()
      const commits = byTopic.get(topic) ?? []
      commits.push(commit)
      byTopic.set(topic, commits)
      byFile.set(path, byTopic)
    }
  }

  const files: FileEvidence[] = []
  for (const [path, byTopic] of byFile) {
    const topics: SupportedTopic[] = []
    let supportedCommits = 0
    let totalCommits = 0
    for (const [id, commits] of byTopic) {
      totalCommits += commits.length
      if (commits.length < 2) continue
      supportedCommits += commits.length
      topics.push({ id, commits })
    }
    if (topics.length < 2) continue
    topics.sort((a, b) => b.commits.length - a.commits.length || a.id - b.id)
    files.push({ path, fanIn: data.files[path].fan_in, totalCommits, supportedCommits, topics })
  }

  files.sort((a, b) => b.topics.length - a.topics.length
    || b.supportedCommits - a.supportedCommits || comparePaths(a.path, b.path))
  return { files, skipped }
}

export function topCoChangedPaths(path: string, commits: readonly CommitTopicEntry[]): string[] {
  const counts = new Map<string, number>()
  for (const commit of commits) {
    for (const changed of new Set(commit.files)) {
      if (changed !== path) counts.set(changed, (counts.get(changed) ?? 0) + 1)
    }
  }
  return [...counts.entries()]
    .sort(([a, countA], [b, countB]) => countB - countA || comparePaths(a, b))
    .slice(0, 3)
    .map(([changed]) => changed)
}

export function commitUrl(prefix: string | null | undefined, sha: string): string | undefined {
  return prefix && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/commit\/$/.test(prefix)
    && /^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(sha) ? prefix + sha : undefined
}
