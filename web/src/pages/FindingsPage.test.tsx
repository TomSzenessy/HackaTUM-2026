// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FindingsPage } from './FindingsPage'
import type { Finding, RepoBundle } from '../types'

afterEach(cleanup)

const finding = (rank: number, over: Partial<Finding> = {}): Finding => ({
  id: `f-${rank}`, rank, title: `Break the cycle ${rank}`, category: 'cycle', severity: 'high', impact_score: 90 - rank,
  deterministic_facts: ['FACT-ONE-MARKER', 'FACT-TWO-MARKER'], diagnosis: 'd', actionable_fix: 'f',
  affected_node_ids: ['a', 'b', 'c'], affected_edge_ids: [], evidence_refs: [], ...over,
})

const bundle = {
  summary: { slug: 'demo', short_name: 'Demo' },
  report: {
    meta: { snapshot_label: 'abcd', current_date: '2026-11-28' },
    findings: [finding(1), finding(2, { category: 'hotspot', severity: 'critical' }), finding(3, { category: 'layer_violation', severity: 'medium' })],
  },
} as unknown as RepoBundle

describe('FindingsPage', () => {
  it('lists each finding with rank, category, title, impact and nothing else', () => {
    render(<FindingsPage bundle={bundle} navigate={vi.fn()} />)
    const rows = screen.getAllByRole('button')
    expect(rows).toHaveLength(4 - 1 + 1) // three findings and the architecture link
    const first = within(rows[0])
    expect(first.getByText('01')).toBeTruthy()
    expect(first.getByText('Cycle')).toBeTruthy()
    expect(first.getByText('Break the cycle 1')).toBeTruthy()
    expect(first.getByText('89')).toBeTruthy()
    expect(within(rows[1]).getByText('Hotspot')).toBeTruthy()
    expect(within(rows[2]).getByText('Layer break')).toBeTruthy()
  })

  it('has no summary box, no explanatory paragraph and no fact line under a finding', () => {
    const { container } = render(<FindingsPage bundle={bundle} navigate={vi.fn()} />)
    expect(screen.queryByText(/Open findings/i)).toBeNull()
    expect(screen.queryByText(/ranked deterministically/i)).toBeNull()
    expect(screen.queryByText(/FACT-ONE-MARKER/)).toBeNull()
    expect(screen.queryByText(/traced/)).toBeNull()
    for (const gone of ['.index-head__aside', '.severity-strip', '.severity-distribution', '.ranking-rule', '.docket-row__fact', '.index-head p']) {
      expect(container.querySelector(gone), gone).toBeNull()
    }
    expect(container.querySelectorAll('h1')).toHaveLength(1)
  })

  it('opens the case of the clicked finding', () => {
    const navigate = vi.fn()
    render(<FindingsPage bundle={bundle} navigate={navigate} />)
    fireEvent.click(screen.getByText('Break the cycle 2'))
    expect(navigate).toHaveBeenCalledWith({ repo: 'demo', name: 'finding', findingId: 'f-2' })
  })
})
