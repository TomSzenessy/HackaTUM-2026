import type { FileSymbol, GraphFile, GraphModule, Layer } from '../types'
import { layerOrder } from './format'

// ---- zones ---------------------------------------------------------------------------

export interface Zone {
  layer: Layer
  modules: GraphModule[]
  loc: number
}

/** Zones that hold at least one module, in flow order (Frontend, API, Business logic, Data). */
export function buildZones(modules: GraphModule[]): Zone[] {
  return layerOrder.flatMap((layer) => {
    const inZone = modules.filter((module) => module.layer === layer)
    return inZone.length
      ? [{ layer, modules: inZone, loc: inZone.reduce((sum, module) => sum + module.loc, 0) }]
      : []
  })
}

/** The zones to draw open: the ones in the URL plus the zone of the module being inspected. */
export function effectiveOpenZones(
  requested: Layer[] | undefined,
  module: GraphModule | undefined,
  zones: Zone[],
): Layer[] {
  const wanted = new Set(requested ?? [])
  if (module) wanted.add(module.layer)
  return zones.map((zone) => zone.layer).filter((layer) => wanted.has(layer))
}

export function toggleZone(open: Layer[], layer: Layer): Layer[] {
  const next = new Set(open)
  if (next.has(layer)) next.delete(layer)
  else next.add(layer)
  return layerOrder.filter((candidate) => next.has(candidate))
}

// ---- clusters ------------------------------------------------------------------------

export interface FileCluster {
  /** Directory relative to the shared prefix; `.` for files at the prefix itself. */
  id: string
  label: string
  files: GraphFile[]
}

const dirOf = (path: string) => path.split('/').slice(0, -1)

/**
 * Groups a module's files by sub-directory. The shared leading directories are dropped, and
 * when everything still sits in one sub-directory the grouping descends one more level, so
 * clusters are the first meaningful split (for Java the sub-packages).
 */
export function clusterFiles(files: GraphFile[]): FileCluster[] {
  if (!files.length) return []
  const dirs = files.map((file) => dirOf(file.path))
  let prefix = 0
  const shortest = Math.min(...dirs.map((dir) => dir.length))
  while (prefix < shortest && dirs.every((dir) => dir[prefix] === dirs[0][prefix])) prefix += 1

  let groups = groupAt(files, dirs, prefix)
  for (let guard = 0; guard < 6 && groups.size === 1; guard += 1) {
    const [only] = groups.keys()
    if (only === '.') break
    prefix += 1
    groups = groupAt(files, dirs, prefix)
  }
  const rootLabel = dirs[0][Math.max(0, prefix - 1)] ?? '(root)'
  return [...groups.entries()]
    .map(([id, members]) => ({
      id,
      label: id === '.' ? `${rootLabel}/` : id,
      files: members.slice().sort((a, b) => a.path.localeCompare(b.path)),
    }))
    .sort((a, b) => (a.id === '.' ? -1 : b.id === '.' ? 1 : a.id.localeCompare(b.id)))
}

function groupAt(files: GraphFile[], dirs: string[][], prefix: number): Map<string, GraphFile[]> {
  const groups = new Map<string, GraphFile[]>()
  files.forEach((file, index) => {
    const id = dirs[index][prefix] ?? '.'
    const list = groups.get(id) ?? []
    list.push(file)
    groups.set(id, list)
  })
  return groups
}

// ---- symbols -------------------------------------------------------------------------

export function symbolId(symbol: FileSymbol) {
  return `${symbol.kind}:${symbol.start_line}:${symbol.end_line}:${symbol.name}`
}

/** Unique symbols in code order (outer definitions before the ones they contain). */
export function orderedSymbols(symbols: FileSymbol[] | undefined): FileSymbol[] {
  const unique = new Map(symbols?.map((symbol) => [symbolId(symbol), symbol]))
  return [...unique.values()].sort((a, b) => a.start_line - b.start_line || b.end_line - a.end_line)
}

export interface SymbolNode {
  symbol: FileSymbol
  id: string
  /** Name without the `Class.` prefix when nested in a class. */
  label: string
  children: SymbolNode[]
}

/** Nests methods inside the class that contains their line range; the rest stays top level. */
export function symbolTree(symbols: FileSymbol[] | undefined): SymbolNode[] {
  const roots: SymbolNode[] = []
  const classes: SymbolNode[] = []
  for (const symbol of orderedSymbols(symbols)) {
    while (classes.length && classes[classes.length - 1].symbol.end_line < symbol.start_line) classes.pop()
    const parent = classes[classes.length - 1]
    const nested = parent && symbol.end_line <= parent.symbol.end_line
    const prefix = nested ? `${parent.symbol.name}.` : ''
    const node: SymbolNode = {
      symbol,
      id: symbolId(symbol),
      label: prefix && symbol.name.startsWith(prefix) ? symbol.name.slice(prefix.length) : symbol.name,
      children: [],
    }
    if (nested) parent.children.push(node)
    else roots.push(node)
    if (symbol.kind === 'class') classes.push(node)
  }
  return roots
}
