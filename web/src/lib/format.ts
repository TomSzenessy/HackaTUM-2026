import type { DiffClassification, FindingCategory, Layer, Severity } from '../types'

export const categoryLabels: Record<FindingCategory, string> = {
  cycle: 'Dependency cycle',
  layer_violation: 'Layer violation',
  hotspot: 'Hotspot',
  divergent_change: 'Divergent change',
  misplaced_method: 'Misplaced method',
  docs_drift: 'Docs drift',
}

export const categoryShort: Record<FindingCategory, string> = {
  cycle: 'Cycle',
  layer_violation: 'Layer break',
  hotspot: 'Hotspot',
  divergent_change: 'Divergence',
  misplaced_method: 'Misplaced',
  docs_drift: 'Docs drift',
}

export const severityLabels: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
}

export const classificationLabels: Record<DiffClassification, string> = {
  healthy_evolution: 'Healthy evolution',
  mixed: 'Mixed signals',
  ai_induced_decay: 'AI-induced decay',
}

/** `layer` in the bundle means the zone of the architecture a module belongs to. */
export const layerLabels: Record<Layer, { index: string; label: string }> = {
  frontend: { index: '01', label: 'Frontend' },
  controller: { index: '02', label: 'API' },
  service: { index: '03', label: 'Business logic' },
  repository: { index: '04', label: 'Data & infra' },
}

export const layerOrder: Layer[] = ['frontend', 'controller', 'service', 'repository']

const numberFormat = new Intl.NumberFormat('en-US')

export function formatNumber(value: number): string {
  return numberFormat.format(value)
}

export function compactNumber(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(value >= 10_000_000 ? 0 : 1)}m`
  if (value >= 1_000) return `${(value / 1_000).toFixed(value >= 100_000 ? 0 : 1)}k`
  return String(value)
}

export function formatSigned(value: number, digits = 1): string {
  const fixed = Math.abs(value).toFixed(digits)
  if (value > 0) return `+${fixed}`
  if (value < 0) return `−${fixed}`
  return '0.0'
}

export function formatDelta(value: number, digits = 1): string {
  if (value > 0) return `↗ ${formatSigned(value, digits)}`
  if (value < 0) return `↘ ${formatSigned(value, digits)}`
  return '→ 0.0'
}

export function formatDate(value: string): string {
  const date = new Date(`${value}T12:00:00Z`)
  if (Number.isNaN(date.getTime())) return 'no baseline'
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })
    .format(date)
    .replace(/ ([A-Za-z]{3}) /, ' $1 ')
}

export function shortDate(value: string): string {
  const date = new Date(`${value}T12:00:00Z`)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    timeZone: 'UTC',
  }).format(date)
}

export function shortSha(sha: string): string {
  return sha ? sha.slice(0, 7) : '—'
}

export function basename(path: string): string {
  return path.split('/').pop() ?? path
}

export function dirname(path: string): string {
  return path.split('/').slice(0, -1).join('/')
}

export function lowerFirst(value: string): string {
  return value.charAt(0).toLowerCase() + value.slice(1)
}

export function cn(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ')
}

export function healthTone(score: number): 'good' | 'watch' | 'risk' {
  if (score >= 80) return 'good'
  if (score >= 65) return 'watch'
  return 'risk'
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`
}

export function pathParts(path: string): string[] {
  return path.split('/')
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}
