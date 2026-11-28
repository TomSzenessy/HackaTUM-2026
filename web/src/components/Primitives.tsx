import type { ReactNode } from 'react'
import type { Severity } from '../types'
import { cn, categoryShort, formatDelta, formatSigned, severityLabels } from '../lib/format'

export function Delta({
  value,
  className,
  suffix,
  invert = false,
}: {
  value: number
  className?: string
  suffix?: ReactNode
  invert?: boolean
}) {
  const positive = invert ? value < 0 : value > 0
  const negative = invert ? value > 0 : value < 0
  return (
    <span
      className={cn(
        'delta',
        positive && 'delta--positive',
        negative && 'delta--negative',
        value === 0 && 'delta--neutral',
        className
      )}
    >
      <span className="delta__glyph">{value > 0 ? '↗' : value < 0 ? '↘' : '→'}</span>
      <span>{formatSigned(value)}</span>
      {suffix && <span className="delta__suffix">{suffix}</span>}
    </span>
  )
}

export function SeverityMark({
  severity,
  withLabel = true,
  className,
}: {
  severity: Severity
  withLabel?: boolean
  className?: string
}) {
  return (
    <span className={cn('severity', `severity--${severity}`, className)}>
      <span className="severity__dot" />
      {withLabel && <span className="severity__label">{severityLabels[severity]}</span>}
    </span>
  )
}

export function CategoryTag({
  category,
  tone = 'muted',
}: {
  category: keyof typeof categoryShort
  tone?: 'muted' | 'light'
}) {
  return <span className={cn('category-tag', `category-tag--${tone}`)}>{categoryShort[category]}</span>
}

export function MetaLabel({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn('eyebrow', className)}>{children}</span>
}

export function ClassificationStamp({
  classification,
  label,
  compact = false,
}: {
  classification: 'healthy_evolution' | 'mixed' | 'ai_induced_decay'
  label: string
  compact?: boolean
}) {
  return (
    <span className={cn('classification-stamp', `classification-stamp--${classification}`, compact && 'is-compact')}>
      <span className="classification-stamp__dot" />
      <span>{label}</span>
    </span>
  )
}

export function RankingRule() {
  return (
    <span className="ranking-rule">
      severity <span>×</span> reach <span>×</span> churn
    </span>
  )
}

export function formatMetricDelta(value: number): string {
  return formatDelta(value)
}
