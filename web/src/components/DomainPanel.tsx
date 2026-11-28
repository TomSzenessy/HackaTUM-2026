import { useState } from 'react'
import type { Finding, GraphModule } from '../types'
import { linkSummary, zoneLabel, type CrossLink, type DomainLink } from '../lib/domains'
import { categoryShort, cn, compactNumber, healthTone, layerLabels, pluralize } from '../lib/format'
import { CloseIcon } from './Icons'

interface DomainPanelProps {
  name: string
  /** The modules of the domain, one per zone, in column order. */
  members: GraphModule[]
  perModule: Map<string, Finding[]>
  links: DomainLink[]
  cross: CrossLink[]
  sentence: string
  linksOn: boolean
  onToggleLinks: () => void
  /** False on a phone: one column is shown, so there is nothing to draw the links on. */
  canShowLinks: boolean
  onClose: () => void
  onOpenModule: (moduleId: string) => void
  onOpenCase: (findingId: string) => void
}

const FINDINGS_SHOWN = 2

/** Right-hand panel of the Layers view: where one domain lives and how it talks. */
export function DomainPanel({
  name, members, perModule, links, cross, sentence, linksOn, onToggleLinks, canShowLinks, onClose, onOpenModule, onOpenCase,
}: DomainPanelProps) {
  const [all, setAll] = useState(false)
  // A finding can touch both counterparts: list it once, with every zone it touches.
  const seen = new Map<string, { finding: Finding; zones: string[] }>()
  for (const member of members) {
    for (const finding of perModule.get(member.id) ?? []) {
      const entry = seen.get(finding.id) ?? { finding, zones: [] }
      entry.zones.push(zoneLabel(member.layer))
      seen.set(finding.id, entry)
    }
  }
  const findings = [...seen.values()].sort((a, b) => a.finding.rank - b.finding.rank)
  const shown = all ? findings : findings.slice(0, FINDINGS_SHOWN)
  const primary = members[0]

  return (
    <aside className="lo-panel dp" aria-label={`Selected domain ${name}`}>
      <header className="dp__head">
        <span className="dp__eyebrow">Selected domain</span>
        <button type="button" className="icon-button" onClick={onClose} aria-label="Clear selected domain">
          <CloseIcon size={15} />
        </button>
      </header>
      <h2 className="dp__name">{name}</h2>
      <p className="dp__sentence">{sentence}</p>

      <div className="dp__cards">
        {members.map((member) => {
          const count = perModule.get(member.id)?.length ?? 0
          return (
            <button
              type="button"
              key={member.id}
              className="dp-card"
              data-layer={member.layer}
              onClick={() => onOpenModule(member.id)}
              aria-label={`${layerLabels[member.layer].label}: ${compactNumber(member.loc)} lines, score ${member.health_score}, ${count ? pluralize(count, 'finding') : 'no findings'}. Open in dependency graph.`}
            >
              <span className="dp-card__zone">{layerLabels[member.layer].label}</span>
              <strong className="dp-card__loc">{compactNumber(member.loc)}</strong>
              <span className="dp-card__meta">
                LOC · score <span className={cn('health-dot', healthTone(member.health_score))} aria-hidden="true" /> {member.health_score}
              </span>
              <span className={cn('dp-card__findings', count > 0 && 'has-findings')}>{count ? pluralize(count, 'finding') : 'no findings'}</span>
            </button>
          )
        })}
      </div>

      <section className="dp__section" aria-label="Data flow">
        <h3>Data flow</h3>
        {links.length > 0 ? (
          <ul className="dp__flows">
            {links.map((link) => (
              <li key={`${link.source.id}>${link.target.id}`}>
                <span className="dp__flow-line">
                  <span className="dp__zone" data-layer={link.source.layer}>{layerLabels[link.source.layer].label}</span>
                  <span className="dp__arrow" aria-label="flows to">→</span>
                  <span className="dp__zone" data-layer={link.target.layer}>{layerLabels[link.target.layer].label}</span>
                </span>
                <span className="dp__flow-count">{linkSummary(link)}{link.back > 0 ? ` · ${link.back} back` : ''}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="dp__muted">{members.length > 1 ? 'No direct link between the counterparts.' : 'This domain lives in one zone.'}</p>
        )}
        <div className="dp__row">
          <span>Cross-domain links</span>
          <span className="dp__count">[{cross.length}]</span>
        </div>
        {canShowLinks && <button
          type="button"
          className="dp__button"
          aria-pressed={linksOn}
          disabled={cross.length === 0}
          onClick={onToggleLinks}
        >
          {linksOn ? 'Hide cross-domain links' : 'Show cross-domain links on map'}
        </button>}
      </section>

      <section className="dp__section" aria-label="Findings">
        <h3>Findings · {findings.length}</h3>
        {findings.length === 0 && <p className="dp__muted">No findings touch this domain.</p>}
        <ul className="dp__findings">
          {shown.map(({ finding, zones }) => (
            <li key={finding.id}>
              <button type="button" className="dp-finding" onClick={() => onOpenCase(finding.id)}>
                <span className="dp-finding__title">{finding.title}</span>
                <span className="dp-finding__meta">{zones.join(' + ')} · {categoryShort[finding.category]}</span>
              </button>
            </li>
          ))}
        </ul>
        {findings.length > FINDINGS_SHOWN && (
          <button type="button" className="dp__link" aria-expanded={all} onClick={() => setAll(!all)}>
            {all ? 'Show fewer' : `Show all ${findings.length} findings`}
          </button>
        )}
      </section>

      <button type="button" className="dp__primary" onClick={() => onOpenModule(primary.id)}>
        Open in dependency graph
      </button>
    </aside>
  )
}
