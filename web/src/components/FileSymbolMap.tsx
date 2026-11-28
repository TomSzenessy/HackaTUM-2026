import { useMemo } from 'react'
import type { GraphFile } from '../types'
import { symbolTree, type SymbolNode } from '../lib/atlas'
import type { FileSymbol } from '../types'
import { basename, cn, formatNumber } from '../lib/format'

interface FileSymbolMapProps {
  file: GraphFile
  /** `undefined` means the bundle has no symbol data for this file (older exports). */
  symbols: FileSymbol[] | undefined
  selectedSymbolId?: string
  onSelectSymbol: (symbolId: string | undefined) => void
}

const MIN_BLOCK = 24
const HEAD = 26

/** Pixels per source line, so a mid-size file fills roughly one screen. */
function pxPerLine(totalLines: number) {
  return Math.min(2.4, Math.max(0.32, 560 / Math.max(totalLines, 1)))
}

function blockHeight(node: SymbolNode, scale: number): number {
  const lines = node.symbol.end_line - node.symbol.start_line + 1
  if (!node.children.length) return Math.max(MIN_BLOCK, Math.round(lines * scale))
  const inner = node.children.reduce((sum, child) => sum + blockHeight(child, scale) + 4, 0)
  return Math.max(MIN_BLOCK + HEAD, HEAD + inner + 4)
}

/**
 * The file level of the Atlas: classes as frames, methods and functions as blocks in code
 * order whose height follows their line span. A click selects the definition, which the
 * code viewer next to the map highlights.
 */
export function FileSymbolMap({ file, symbols, selectedSymbolId, onSelectSymbol }: FileSymbolMapProps) {
  const tree = useMemo(() => symbolTree(symbols), [symbols])
  const flat = useMemo(() => {
    const out: SymbolNode[] = []
    const walk = (nodes: SymbolNode[]) => nodes.forEach((n) => { out.push(n); walk(n.children) })
    walk(tree)
    return out
  }, [tree])
  const totalLines = Math.max(1, ...flat.map((node) => node.symbol.end_line), file.loc)
  const scale = pxPerLine(totalLines)

  const render = (node: SymbolNode) => {
    const selected = node.id === selectedSymbolId
    const { symbol } = node
    const isClass = node.children.length > 0 || symbol.kind === 'class'
    return (
      <div
        key={node.id}
        className={cn('symbol', isClass ? 'symbol--class' : 'symbol--block', selected && 'is-selected')}
        style={{ minHeight: isClass ? undefined : blockHeight(node, scale), height: isClass ? blockHeight(node, scale) : undefined }}
      >
        <button
          type="button"
          className="symbol__button"
          data-symbol-id={node.id}
          data-nav
          aria-pressed={selected}
          aria-label={`${symbol.kind === 'class' ? 'Class' : 'Function'} ${node.label}, lines ${symbol.start_line} to ${symbol.end_line}. ${selected ? 'Selected.' : 'Show its code.'}`}
          onClick={() => onSelectSymbol(selected ? undefined : node.id)}
        >
          <span className="symbol__name">{node.label}</span>
          <span className="symbol__range">{symbol.kind === 'class' ? 'class · ' : ''}L{symbol.start_line}–{symbol.end_line} · {symbol.loc}</span>
        </button>
        {node.children.length > 0 && <div className="symbol__children">{node.children.map(render)}</div>}
      </div>
    )
  }

  return (
    <div className="fsm">
      <header className="mz__title">
        <span className="eyebrow">Inside file</span>
        <h2 className="mz__name" title={file.path}>{basename(file.path)}</h2>
        <span className="mz__caption">
          {formatNumber(file.loc)} LOC<span aria-hidden="true"> · </span>
          {symbols ? `${flat.length} ${flat.length === 1 ? 'definition' : 'definitions'}, in code order` : 'no symbol data'}
        </span>
      </header>
      {symbols === undefined && (
        <p className="fsm__notice" role="status">Symbol data is unavailable for this file. The code is shown beside the map.</p>
      )}
      {symbols !== undefined && flat.length === 0 && (
        <p className="fsm__notice" role="status">No functions or classes detected.</p>
      )}
      {flat.length > 0 && (
        <div className="fsm__scroll" tabIndex={-1}>
          <div className="fsm__column">{tree.map(render)}</div>
        </div>
      )}
    </div>
  )
}
