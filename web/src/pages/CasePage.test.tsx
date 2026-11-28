// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { CasePage } from './CasePage'
import type { RepoBundle } from '../types'

function makeBundle(findingCount: number): RepoBundle {
  const findings = Array.from({ length: findingCount }, (_, idx) => ({
    id: `f-${idx + 1}`,
    rank: idx + 1,
    category: 'cycle' as const,
    severity: 'high' as const,
    score: 80 - idx,
    score_breakdown: { severity: 8, reach: 10, churn: 5 },
    title: `Finding ${idx + 1}`,
    diagnosis: 'Diagnosis text.',
    recommendation: 'Recommendation text.',
    deterministic_facts: ['Fact A'],
    affected_node_ids: ['mod:a'],
    affected_edge_ids: [],
    evidence_refs: [],
  }))

  return {
    summary: {
      slug: 'demo',
      name: 'Demo',
      org: 'org',
      tagline: 'Demo repo',
      language: 'Java',
      files: 10,
      loc: 1000,
      modules: 2,
      overall_health: 80,
      findings_count: findingCount,
      critical_count: 0,
      cycle_count: 1,
      violation_count: 0,
      analysis_seconds: 1.0,
      llm_cost_eur: 0,
    },
    report: {
      meta: {
        repo_name: 'Demo',
        repo_slug: 'demo',
        commit_sha: 'abc1234',
        commit_date: '2026-11-28',
        analyzed_at: '2026-11-28T10:00:00Z',
        languages: ['Java'],
        total_files: 10,
        total_loc: 1000,
        total_modules: 2,
        analysis_seconds: 1.0,
        determinism_hash: 'sha256:test',
        llm_model: 'deterministic',
        llm_tokens_in: 0,
        llm_tokens_out: 0,
        llm_cost_eur: 0,
      },
      health: {
        overall: 80,
        modularity: 80,
        layering: 80,
        cohesion: 80,
        stability: 80,
        grades: { overall: 'B', modularity: 'B', layering: 'B', cohesion: 'B', stability: 'B' },
      },
      graph: {
        modules: [
          {
            id: 'mod:a',
            name: 'a',
            path: 'a',
            layer: 'service',
            language: 'Java',
            files: 5,
            loc: 500,
            fan_in: 1,
            fan_out: 1,
            lcom: 0.2,
            churn: 3,
            health: 80,
            in_cycle: true,
            violation_count: 0,
            finding_ids: ['f-1'],
            role: 'Core',
          },
        ],
        files: [],
        edges: [],
      },
      findings,
      snapshot_diff: {
        baseline_label: 'Before',
        baseline_date: '2025-03-01',
        baseline_sha: '0000000',
        current_label: 'Now',
        current_date: '2026-11-28',
        current_sha: 'abc1234',
        commits_between: 10,
        health_before: { overall: 80, modularity: 80, layering: 80, cohesion: 80, stability: 80 },
        health_after: { overall: 80, modularity: 80, layering: 80, cohesion: 80, stability: 80 },
        new_cycles: 0,
        resolved_cycles: 0,
        new_violations: 0,
        resolved_violations: 0,
        new_findings: [],
        resolved_findings: [],
        hotspot_shifts: [],
      },
    },
    snippets: {},
  }
}

describe('CasePage (#34)', () => {
  it('shows rank / findings.length rather than hard-coded / 10', () => {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as typeof ResizeObserver
    render(<CasePage bundle={makeBundle(4)} findingId="f-2" navigate={vi.fn()} />)
    expect(screen.getByText('CASE 02 / 04')).toBeTruthy()
  })
})
