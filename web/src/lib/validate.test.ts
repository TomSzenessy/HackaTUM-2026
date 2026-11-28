import { describe, expect, it } from 'vitest'
import { ContractError, assertReport, assertSnippets, assertSummaries } from './validate'

const report = {
  meta: { name: 'acme/demo' },
  health_scores: { overall_score: 80 },
  graph: { modules: [], files: [], edges: [] },
  findings: [{ id: 'f1', evidence_refs: [] }],
  snapshot_diff: {},
}

describe('contract validation', () => {
  it('accepts a well-formed bundle', () => {
    expect(() => assertReport(report)).not.toThrow()
    expect(() => assertSummaries([{ slug: 'demo', name: 'acme/demo' }])).not.toThrow()
    expect(() => assertSnippets({ 'A.java': 'class A {}' })).not.toThrow()
  })

  it('rejects partial or wrong-shaped files with a ContractError', () => {
    expect(() => assertReport({ ...report, graph: { modules: [] } })).toThrow(ContractError)
    expect(() => assertReport({ ...report, findings: [{ evidence_refs: [] }] })).toThrow(ContractError)
    expect(() => assertReport([])).toThrow(ContractError)
    expect(() => assertSummaries({})).toThrow(ContractError)
    expect(() => assertSnippets({ 'A.java': 3 })).toThrow(ContractError)
  })
})
