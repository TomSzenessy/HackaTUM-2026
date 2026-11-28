import { useEffect, useMemo, useRef, useState } from 'react'
import type { CodeSnippets, EvidenceRef } from '../types'
import { basename, cn, dirname } from '../lib/format'
import { tokenizeFile } from '../lib/tokenize'
import { CheckIcon, CopyIcon, FileIcon } from './Icons'

interface CodeViewerProps {
  refs: EvidenceRef[]
  snippets: CodeSnippets
  activeIndex: number
  onSelect: (index: number) => void
}

/** Fixed row height (px) so long files can be windowed without measuring rows. */
const ROW_HEIGHT = 18
const CODE_PAD_TOP = 10
const WINDOW_THRESHOLD = 400
const OVERSCAN = 30

export function CodeViewer({ refs, snippets, activeIndex, onSelect }: CodeViewerProps) {
  const activeRef = refs[Math.min(activeIndex, refs.length - 1)]
  const snippet = activeRef ? snippets[activeRef.file_path] : undefined
  const missing = snippet === undefined
  const code = snippet ?? ''
  const [copied, setCopied] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  const tokenized = useMemo(() => tokenizeFile(code), [code])
  const [scrollTop, setScrollTop] = useState(0)
  const [viewport, setViewport] = useState(410)

  const lineCount = tokenized.length
  const windowed = lineCount > WINDOW_THRESHOLD
  const lineWidth = String(lineCount).length
  const firstRow = windowed
    ? Math.max(0, Math.floor((scrollTop - CODE_PAD_TOP) / ROW_HEIGHT) - OVERSCAN)
    : 0
  const lastRow = windowed
    ? Math.min(lineCount, Math.ceil((scrollTop + viewport) / ROW_HEIGHT) + OVERSCAN)
    : lineCount

  useEffect(() => {
    const container = scrollRef.current
    if (!container || !activeRef) return
    // Rows have a fixed height, so the target offset is arithmetic and works even
    // when the row is not mounted.
    const top = Math.max(0, (activeRef.start_line - 1) * ROW_HEIGHT + CODE_PAD_TOP - 26)
    container.scrollTop = top
    setScrollTop(top)
    setViewport(container.clientHeight)
  }, [activeRef, code])

  useEffect(() => {
    setCopied(false)
  }, [activeIndex])

  if (!activeRef) {
    return (
      <section className="code-panel code-panel--empty">
        <span className="eyebrow">Source</span>
        <p>No source reference attached.</p>
      </section>
    )
  }

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }

  return (
    <section className="code-panel" aria-label="Source evidence">
      <div className="code-tabs" role="tablist" aria-label="Evidence files">
        {refs.map((ref, index) => (
          <button
            type="button"
            key={`${ref.file_path}-${ref.start_line}-${index}`}
            role="tab"
            aria-selected={index === activeIndex}
            className={cn('code-tab', index === activeIndex && 'is-active')}
            onClick={() => onSelect(index)}
            title={ref.file_path}
          >
            <FileIcon size={12} />
            <span>{basename(ref.file_path)}</span>
            <small>
              {ref.start_line}–{ref.end_line}
            </small>
          </button>
        ))}
        <span className="code-tabs__spacer" />
        <span className="code-tabs__source">Full source</span>
      </div>

      <div className="code-head">
        <div className="code-head__path" title={activeRef.file_path}>
          <span className="code-head__dir">{dirname(activeRef.file_path)}/</span>
          <strong>{basename(activeRef.file_path)}</strong>
        </div>
        <div className="code-head__actions">
          <span className="code-range">
            L{activeRef.start_line}–{activeRef.end_line}
          </span>
          <button
            type="button"
            className="icon-button icon-button--dark"
            onClick={copyCode}
            aria-label="Copy source"
          >
            {copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        </div>
      </div>

      <div className="code-annotation">
        <span className="code-annotation__mark">↳</span>
        <span>{activeRef.annotation}</span>
      </div>

      <div
        className="code-body"
        ref={scrollRef}
        onScroll={
          windowed
            ? (event) => {
                setScrollTop(event.currentTarget.scrollTop)
                setViewport(event.currentTarget.clientHeight)
              }
            : undefined
        }
      >
        {missing ? (
          <p className="code-empty">Source for this file is not included in the snapshot.</p>
        ) : null}
        {!missing && code === '' ? <p className="code-empty">This file is empty.</p> : null}
        <pre className="code-pre">
          <code>
            {windowed && firstRow > 0 ? (
              <span className="code-spacer" style={{ height: firstRow * ROW_HEIGHT }} />
            ) : null}
            {tokenized.slice(firstRow, lastRow).map((tokens, offset) => {
              const index = firstRow + offset
              const lineNumber = index + 1
              const highlighted =
                lineNumber >= activeRef.start_line && lineNumber <= activeRef.end_line
              const first = lineNumber === activeRef.start_line
              return (
                <span
                  key={lineNumber}
                  data-line={lineNumber}
                  className={cn(
                    'code-line',
                    highlighted && 'is-evidence',
                    first && 'is-first-evidence'
                  )}
                >
                  <span className="code-line__number">
                    {String(lineNumber).padStart(lineWidth, ' ')}
                  </span>
                  <span className="code-line__content">
                    {tokens.map((token, tokenIndex) => (
                      <span
                        key={tokenIndex}
                        className={cn('token', `token--${token.kind}`)}
                      >
                        {token.value}
                      </span>
                    ))}
                    {tokens.length === 0 ? ' ' : null}
                  </span>
                  {first && <span className="code-line__flag">cited</span>}
                </span>
              )
            })}
            {windowed && lastRow < tokenized.length ? (
              <span
                className="code-spacer"
                style={{ height: (tokenized.length - lastRow) * ROW_HEIGHT }}
              />
            ) : null}
          </code>
        </pre>
      </div>

      <footer className="code-foot">
        <span>
          <span className="status-dot status-dot--quiet" />
          Raw source, unmodified
        </span>
        <span className="mono">
          {activeRef.start_line}–{activeRef.end_line} of {lineCount}
        </span>
      </footer>
    </section>
  )
}
