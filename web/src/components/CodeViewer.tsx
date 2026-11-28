import { useEffect, useMemo, useRef, useState } from 'react'
import type { CodeSnippets, EvidenceRef } from '../types'
import { basename, cn, dirname } from '../lib/format'
import { CheckIcon, CopyIcon, FileIcon } from './Icons'

interface CodeViewerProps {
  refs: EvidenceRef[]
  snippets: CodeSnippets
  activeIndex: number
  onSelect: (index: number) => void
}

type TokenKind =
  | 'comment'
  | 'string'
  | 'keyword'
  | 'annotation'
  | 'number'
  | 'type'
  | 'function'
  | 'plain'
  | 'punctuation'

interface Token {
  value: string
  kind: TokenKind
}

const keywordSet = new Set(
  `abstract assert async await break case catch class const constructor continue def default delete do else enum export extends final finally for from function goto if implements import in instanceof interface lambda let match new package private protected public readonly return sealed static struct super switch synchronized this throw throws trait try type typeof val var void volatile while with yield true false null undefined override`.split(
    /\s+/
  )
)

function tokenize(line: string, startsInBlockComment: boolean): {
  tokens: Token[]
  endsInBlockComment: boolean
} {
  const trimmed = line.trimStart()
  if (startsInBlockComment) {
    const closes = line.includes('*/')
    return {
      tokens: [{ value: line, kind: 'comment' }],
      endsInBlockComment: !closes,
    }
  }

  if (
    trimmed.startsWith('//') ||
    trimmed.startsWith('*') ||
    trimmed.startsWith('/*') ||
    trimmed.startsWith('#!')
  ) {
    const opens = trimmed.startsWith('/*') && !trimmed.includes('*/')
    return {
      tokens: [{ value: line, kind: 'comment' }],
      endsInBlockComment: opens,
    }
  }

  const tokens: Token[] = []
  let rest = line
  let endsInBlockComment = false
  let loopGuard = 0

  while (rest.length > 0 && loopGuard++ < 500) {
    const blockStart = rest.indexOf('/*')
    const lineComment = rest.indexOf('//')
    const stringStart = findFirstStringStart(rest)
    const markers = [blockStart, lineComment, stringStart]
      .filter((value) => value >= 0)
      .sort((a, b) => a - b)
    const firstMarker = markers[0] ?? -1

    if (firstMarker === -1) {
      tokens.push(...tokenizeCode(rest))
      break
    }

    if (firstMarker > 0) {
      tokens.push(...tokenizeCode(rest.slice(0, firstMarker)))
      rest = rest.slice(firstMarker)
      continue
    }

    if (lineComment === 0) {
      tokens.push({ value: rest, kind: 'comment' })
      rest = ''
      break
    }

    if (blockStart === 0) {
      const end = rest.indexOf('*/', 2)
      if (end === -1) {
        tokens.push({ value: rest, kind: 'comment' })
        endsInBlockComment = true
        rest = ''
      } else {
        tokens.push({ value: rest.slice(0, end + 2), kind: 'comment' })
        rest = rest.slice(end + 2)
      }
      continue
    }

    const quote = rest[stringStart]
    let index = stringStart + 1
    while (index < rest.length) {
      if (rest[index] === '\\') {
        index += 2
        continue
      }
      if (rest[index] === quote) {
        index += 1
        break
      }
      index += 1
    }
    tokens.push({ value: rest.slice(0, index), kind: 'string' })
    rest = rest.slice(index)
  }

  return { tokens, endsInBlockComment }
}

function findFirstStringStart(value: string): number {
  const indexes = [`'`, `"`, '`']
    .map((quote) => value.indexOf(quote))
    .filter((index) => index >= 0)
  return indexes.length ? Math.min(...indexes) : -1
}

function tokenizeCode(code: string): Token[] {
  const tokens: Token[] = []
  const pattern =
    /(@[A-Za-z_$][\w$]*)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(\b\d+(?:\.\d+)?[lLfFdD]?\b)|([A-Za-z_$][\w$]*)|(\s+)|([^\sA-Za-z0-9_$]+)/g
  const matches = code.matchAll(pattern)
  for (const match of matches) {
    const value = match[0]
    if (match[1]) {
      tokens.push({ value, kind: 'annotation' })
    } else if (match[2]) {
      tokens.push({ value, kind: 'string' })
    } else if (match[3]) {
      tokens.push({ value, kind: 'number' })
    } else if (match[4]) {
      const after = code.slice((match.index ?? 0) + value.length)
      if (keywordSet.has(value)) {
        tokens.push({ value, kind: 'keyword' })
      } else if (/^[A-Z]/.test(value)) {
        tokens.push({ value, kind: 'type' })
      } else if (/^\s*\(/.test(after)) {
        tokens.push({ value, kind: 'function' })
      } else {
        tokens.push({ value, kind: 'plain' })
      }
    } else if (match[5]) {
      tokens.push({ value, kind: 'plain' })
    } else {
      tokens.push({ value, kind: 'punctuation' })
    }
  }
  return tokens
}

export function CodeViewer({ refs, snippets, activeIndex, onSelect }: CodeViewerProps) {
  const activeRef = refs[Math.min(activeIndex, refs.length - 1)]
  const code = snippets[activeRef?.file_path] ?? ''
  const [copied, setCopied] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  const tokenized = useMemo(() => {
    const lines = code.split('\n')
    let inComment = false
    return lines.map((line) => {
      const result = tokenize(line, inComment)
      inComment = result.endsInBlockComment
      return result.tokens
    })
  }, [code])

  const lineCount = tokenized.length
  const lineWidth = String(lineCount).length

  useEffect(() => {
    const container = scrollRef.current
    if (!container || !activeRef) return
    const target = container.querySelector<HTMLElement>(
      `[data-line="${activeRef.start_line}"]`
    )
    if (!target) return
    const containerRect = container.getBoundingClientRect()
    const targetRect = target.getBoundingClientRect()
    const relativeTop =
      targetRect.top - containerRect.top + container.scrollTop
    container.scrollTo({
      top: Math.max(0, relativeTop - 26),
      behavior: 'instant' as ScrollBehavior,
    })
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

      <div className="code-body" ref={scrollRef}>
        <pre className="code-pre">
          <code>
            {tokenized.map((tokens, index) => {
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
