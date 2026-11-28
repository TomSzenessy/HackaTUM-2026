// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import type { EvidenceRef } from '../types'
import { CodeViewer } from './CodeViewer'

afterEach(cleanup)

const ref = (file_path: string, start_line = 1, end_line = 2): EvidenceRef =>
  ({ file_path, start_line, end_line, annotation: 'because' }) as EvidenceRef

const renderViewer = (snippets: Record<string, string>, refs = [ref('A.java')]) =>
  render(<CodeViewer refs={refs} snippets={snippets} activeIndex={0} onSelect={() => undefined} />)

describe('CodeViewer', () => {
  it('renders an empty-string snippet as an empty file, not as missing', () => {
    renderViewer({ 'A.java': '' })
    expect(screen.getByText('This file is empty.')).toBeTruthy()
    expect(screen.queryByText(/not included/)).toBeNull()
  })

  it('says so when the snippet is absent', () => {
    renderViewer({})
    expect(screen.getByText(/not included in the snapshot/)).toBeTruthy()
  })

  it('highlights the cited range', () => {
    const { container } = renderViewer({ 'A.java': 'a\nb\nc\nd' }, [ref('A.java', 2, 3)])
    const lit = [...container.querySelectorAll('.code-line.is-evidence')].map((el) =>
      el.getAttribute('data-line')
    )
    expect(lit).toEqual(['2', '3'])
  })

  it('mounts a bounded window of rows on a 2,500-line file', () => {
    const code = Array.from({ length: 2500 }, (_, i) => `int v${i} = ${i};`).join('\n')
    const { container } = renderViewer({ 'A.java': code }, [ref('A.java', 1200, 1210)])
    const rows = container.querySelectorAll('.code-line').length
    expect(rows).toBeGreaterThan(0)
    expect(rows).toBeLessThan(150)
  })

  it('renders every row of a small file', () => {
    const { container } = renderViewer({ 'A.java': 'a\nb\nc' })
    expect(container.querySelectorAll('.code-line')).toHaveLength(3)
  })
})
