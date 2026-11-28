// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { CasePage } from './CasePage'
import type { Finding, RepoBundle } from '../types'

function makeBundle(findingCount: number): RepoBundle {
  // Typed against the current RepoBundle schema (tsconfig.test.json type-checks tests, #74).
  const findings: Finding[] = Array.from({ length: findingCount }, (_, idx) => ({
    id: `f-${idx + 1}`,
    rank: idx + 1,
    category: 'cycle',
    severity: 'high',
    impact_score: 80 - idx,
    title: `Finding ${idx + 1}`,
    diagnosis: 'Diagnosis text.',
    actionable_fix: 'Recommendation text.',
    deterministic_facts: ['Fact A'],
    affected_node_ids: ['mod:a'],
    affected_edge_ids: [],
    evidence_refs: [],
  }))
  const health = { overall_score: 80, coupling_score: 80, cohesion_score: 80, modularity_score: 80, evolutionary_stability: 80 }

  return {
    summary: {
      slug: 'demo',
      name: 'Demo',
      short_name: 'Demo',
      description: 'Demo repo',
      languages: ['Java'],
      snapshot_label: 'Now',
      overall_score: 80,
      delta: 0,
      classification: 'healthy_evolution',
    },
    report: {
      meta: {
        name: 'Demo',
        short_name: 'Demo',
        org: 'org',
        description: 'Demo repo',
        languages: ['Java'],
        total_loc: 1000,
        total_files: 10,
        total_modules: 2,
        current_commit_sha: 'abc1234',
        current_date: '2026-11-28',
        baseline_commit_sha: '0000000',
        baseline_date: '2025-03-01',
        determinism_hash: 'sha256:test',
        llm_cost_eur: 0,
        llm_tokens_used: 0,
        pipeline_runtime_sec: 1,
        snapshot_label: 'Now',
        headline: 'Demo',
        headline_emphasis: '',
        lede: '',
      },
      health_scores: { ...health, deltas: { overall_score: 0, coupling_score: 0, cohesion_score: 0, modularity_score: 0, evolutionary_stability: 0 } },
      graph: {
        modules: [
          {
            id: 'mod:a',
            name: 'a',
            full_name: 'a',
            layer: 'service',
            loc: 500,
            file_count: 5,
            fan_in: 1,
            fan_out: 1,
            avg_churn: 3,
            health_score: 80,
            has_archunit_rule: false,
          },
        ],
        files: [],
        edges: [],
      },
      findings,
      snapshot_diff: {
        classification: 'healthy_evolution',
        summary: '',
        verdict_headline: '',
        verdict_note: '',
        new_cycles: [],
        resolved_cycles: [],
        emerging_hotspots: [],
        new_layer_violations: [],
        healthy_refactors: [],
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
