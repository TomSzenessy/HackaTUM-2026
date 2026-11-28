/**
 * Data for the Atlas "Layers" start view: modules grouped into domains (the same module name in
 * several zones), the straight counterpart links between them, cross-domain links of one
 * selection, and the one-line sentence of the domain panel. Everything is derived from the bundle;
 * nothing is written by hand.
 */
import type { Finding, GraphEdge, GraphFile, GraphModule, Layer } from '../types'
import { aggregateEdges, zoneEndpoint } from './edges'
import { layerLabels } from './format'

/** Column order of the layered overview: where the user meets the code first, then how it is served. */
export const overviewOrder: Layer[] = ['frontend', 'service', 'controller', 'repository']

/** Data & infra starts collapsed; every other zone starts open. */
export const defaultExpanded: Layer[] = ['frontend', 'service', 'controller']

export const zoneWord: Record<Layer, string> = {
  frontend: 'frontend',
  controller: 'API',
  service: 'business logic',
  repository: 'data & infra',
}

/** The "+N smaller" node the export folds small modules into. */
export const isLongTail = (module: GraphModule) => module.id.startsWith('other:')

// ---- findings per module ------------------------------------------------------------------

/** Findings by the module they touch (a finding touches a module through its nodes or their files). */
export function findingsByModule(
  findings: Finding[], files: GraphFile[], modules: GraphModule[],
): Map<string, Finding[]> {
  const moduleIds = new Set(modules.map((module) => module.id))
  const fileModule = new Map(files.map((file) => [file.id, file.module_id]))
  const result = new Map<string, Finding[]>()
  for (const finding of findings) {
    const owners = new Set<string>()
    for (const id of finding.affected_node_ids) {
      const owner = fileModule.get(id) ?? id
      if (moduleIds.has(owner)) owners.add(owner)
    }
    for (const owner of owners) result.set(owner, [...(result.get(owner) ?? []), finding])
  }
  return result
}

// ---- columns ---------------------------------------------------------------------------

export interface OverviewColumn {
  layer: Layer
  expanded: boolean
  moduleCount: number
  loc: number
  /** Findings that touch at least one module of this zone. */
  findings: number
  /** Modules that share their name with a module of another expanded zone, alphabetical. */
  shared: GraphModule[]
  /** Everything else (without the long tail): "<Zone> only" in domain mode, all modules in zone mode. */
  rest: GraphModule[]
  tail: GraphModule[]
}

export interface Overview {
  columns: OverviewColumn[]
  /** Shared domain names in row order. */
  sharedNames: string[]
  grouped: boolean
}

export interface OverviewOptions {
  modules: GraphModule[]
  files: GraphFile[]
  findings: Finding[]
  /** Zones drawn open; collapsed ones keep a header only. */
  expanded: Layer[]
  group: 'domain' | 'zone'
  findingsOnly: boolean
}

const byLocDesc = (a: GraphModule, b: GraphModule) => b.loc - a.loc || a.name.localeCompare(b.name)
const byName = (a: GraphModule, b: GraphModule) => a.name.localeCompare(b.name)

export function buildOverview(options: OverviewOptions): Overview {
  const { modules, files, findings, group, findingsOnly } = options
  const open = new Set(options.expanded)
  const perModule = findingsByModule(findings, files, modules)
  const flagged = (module: GraphModule) => (perModule.get(module.id)?.length ?? 0) > 0

  // A name is a shared domain when it appears in two or more open zones.
  const zonesOfName = new Map<string, Set<Layer>>()
  for (const module of modules) {
    if (isLongTail(module) || !open.has(module.layer)) continue
    const set = zonesOfName.get(module.name) ?? new Set<Layer>()
    set.add(module.layer)
    zonesOfName.set(module.name, set)
  }
  const sharedNames = group === 'domain'
    ? [...zonesOfName].filter(([, zones]) => zones.size > 1).map(([name]) => name).sort((a, b) => a.localeCompare(b))
    : []
  const shared = new Set(sharedNames)
  const visibleShared = findingsOnly
    ? new Set(sharedNames.filter((name) => modules.some((m) => m.name === name && open.has(m.layer) && flagged(m))))
    : shared

  const columns: OverviewColumn[] = overviewOrder.flatMap((layer) => {
    const inZone = modules.filter((module) => module.layer === layer)
    if (!inZone.length) return []
    const touching = findings.filter((finding) => inZone.some((module) =>
      perModule.get(module.id)?.some((f) => f.id === finding.id))).length
    const keep = (module: GraphModule) => !findingsOnly || flagged(module)
    const expanded = open.has(layer)
    const plain = inZone.filter((module) => !isLongTail(module))
    const sharedHere = plain.filter((module) => visibleShared.has(module.name)).sort(byName)
    const others = plain.filter((module) => !shared.has(module.name) && keep(module))
    const anyShared = sharedNames.length > 0
    return [{
      layer,
      expanded,
      moduleCount: inZone.length,
      loc: inZone.reduce((sum, module) => sum + module.loc, 0),
      findings: touching,
      shared: sharedHere,
      rest: others.sort(anyShared ? byName : byLocDesc),
      tail: inZone.filter((module) => isLongTail(module) && keep(module)),
    }]
  })
  return { columns, sharedNames: sharedNames.filter((name) => visibleShared.has(name)), grouped: group === 'domain' && sharedNames.length > 0 }
}

// ---- links ---------------------------------------------------------------------------------

export interface DomainLink {
  source: GraphModule
  target: GraphModule
  imports: number
  http: number
  /** Weight of the arrows pointing back from `target` to `source` (imports and HTTP). */
  back: number
}

/** Edges between the given modules (counterparts of one domain), one entry per linked pair. */
export function counterpartLinks(modules: GraphModule[], edges: GraphEdge[]): DomainLink[] {
  const byId = new Map(modules.map((module) => [module.id, module]))
  const flows = aggregateEdges(edges, (id) => (byId.has(id) ? id : null))
  const pairs = new Map<string, { a: GraphModule; b: GraphModule; ab: { imports: number; http: number }; ba: { imports: number; http: number } }>()
  for (const flow of flows) {
    const from = byId.get(flow.source)!
    const to = byId.get(flow.target)!
    const [a, b] = from.id < to.id ? [from, to] : [to, from]
    const key = `${a.id}|${b.id}`
    const pair = pairs.get(key) ?? { a, b, ab: { imports: 0, http: 0 }, ba: { imports: 0, http: 0 } }
    const side = from.id === a.id ? pair.ab : pair.ba
    if (flow.isHttp) side.http += flow.weight
    else side.imports += flow.weight
    pairs.set(key, pair)
  }
  return [...pairs.values()].map(({ a, b, ab, ba }) => {
    const weight = (side: { imports: number; http: number }) => (side.http ? side.http * 1000 : 0) + side.imports
    const forward = weight(ab) >= weight(ba)
    const [source, target, out, back] = forward ? [a, b, ab, ba] : [b, a, ba, ab]
    return { source, target, imports: out.imports, http: out.http, back: back.imports + back.http }
  }).sort((x, y) => (y.http + y.imports) - (x.http + x.imports))
}

export interface CrossLink {
  module: GraphModule
  /** Imports plus HTTP calls from the domain to `module`. */
  out: number
  /** ... from `module` to the domain. */
  in: number
  http: boolean
}

/** Links from the domain's modules to modules of other domains, one per neighbour. */
export function crossDomainLinks(
  name: string, modules: GraphModule[], edges: GraphEdge[],
): CrossLink[] {
  const mine = new Set(modules.filter((module) => module.name === name).map((module) => module.id))
  const byId = new Map(modules.map((module) => [module.id, module]))
  const flows = aggregateEdges(edges, (id) => (byId.has(id) ? id : null))
  const links = new Map<string, CrossLink>()
  for (const flow of flows) {
    const outgoing = mine.has(flow.source)
    const incoming = mine.has(flow.target)
    if (outgoing === incoming) continue
    const neighbour = byId.get(outgoing ? flow.target : flow.source)!
    if (neighbour.name === name) continue
    const link = links.get(neighbour.id) ?? { module: neighbour, out: 0, in: 0, http: false }
    if (outgoing) link.out += flow.weight
    else link.in += flow.weight
    link.http ||= flow.isHttp
    links.set(neighbour.id, link)
  }
  return [...links.values()].sort((a, b) => (b.out + b.in) - (a.out + a.in))
}

export interface ZoneFlow {
  source: Layer
  target: Layer
  imports: number
  http: number
}

/**
 * One flow per pair of zones, in the dominant direction (HTTP calls count more than imports), for
 * the thin arrows at column level. Modules count in their own zone, so an arrow ends where the
 * rows are. Only the strongest `limit` pairs are kept: the rest is noise at this level.
 */
export function zoneFlows(modules: GraphModule[], edges: GraphEdge[], limit = 3): ZoneFlow[] {
  const layers = new Map(modules.map((module) => [module.id, module.layer]))
  const flows = aggregateEdges(edges, (id) => {
    const layer = layers.get(id)
    return layer ? zoneEndpoint(layer) : null
  })
  const order = new Map(overviewOrder.map((layer, index) => [layer, index]))
  const pairs = new Map<string, { a: Layer; b: Layer; ab: [number, number]; ba: [number, number] }>()
  for (const flow of flows) {
    const from = flow.source.slice('zone:'.length) as Layer
    const to = flow.target.slice('zone:'.length) as Layer
    const [a, b] = (order.get(from) ?? 0) <= (order.get(to) ?? 0) ? [from, to] : [to, from]
    const key = `${a}|${b}`
    const pair = pairs.get(key) ?? { a, b, ab: [0, 0] as [number, number], ba: [0, 0] as [number, number] }
    const side = from === a ? pair.ab : pair.ba
    side[flow.isHttp ? 1 : 0] += flow.weight
    pairs.set(key, pair)
  }
  const total = (flow: ZoneFlow) => flow.imports + flow.http
  const all = [...pairs.values()].map(({ a, b, ab, ba }) => {
    const weight = ([imports, http]: [number, number]) => http * 1000 + imports
    const forward = weight(ab) >= weight(ba)
    const [source, target] = forward ? [a, b] : [b, a]
    // Both directions count towards the weight of the pair, the dominant one gives the arrow.
    const out = forward ? ab : ba
    const back = forward ? ba : ab
    return { source, target, imports: out[0] + back[0], http: out[1] + back[1] }
  })
  return all.sort((x, y) => total(y) - total(x)).slice(0, limit)
}

// ---- the sentence ---------------------------------------------------------------------------

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** "Present in 2 zones. Data flows from the frontend module into its business logic counterpart." */
export function domainSentence(
  members: GraphModule[], links: DomainLink[], cross: CrossLink[],
): string {
  const zones = new Set(members.map((module) => module.layer))
  if (zones.size <= 1) {
    const zone = members[0] ? zoneWord[members[0].layer] : 'repository'
    const callers = cross.filter((link) => link.in > 0).length
    const callees = cross.filter((link) => link.out > 0).length
    if (!callers && !callees) return `Only in the ${zone} zone. No links to other modules.`
    return `Only in the ${zone} zone. ${plural(callers, 'module')} depend${callers === 1 ? 's' : ''} on it; it depends on ${plural(callees, 'module')}.`
  }
  const head = `Present in ${zones.size} zones.`
  if (!links.length) return `${head} No direct link between the counterparts.`
  const [main, ...more] = links
  const how = main.http > 0 ? ' over HTTP' : ''
  const flow = `Data flows from the ${zoneWord[main.source.layer]} module into its ${zoneWord[main.target.layer]} counterpart${how}.`
  return more.length ? `${head} ${flow} ${plural(more.length, 'more link')} between other zones.` : `${head} ${flow}`
}

/** Text of a counterpart link: "214 HTTP calls · 3 imports". */
export function linkSummary(link: Pick<DomainLink, 'imports' | 'http'>): string {
  const parts: string[] = []
  if (link.http) parts.push(`${link.http.toLocaleString('en-US')} HTTP ${link.http === 1 ? 'call' : 'calls'}`)
  if (link.imports) parts.push(`${link.imports.toLocaleString('en-US')} ${link.imports === 1 ? 'import' : 'imports'}`)
  return parts.join(' · ')
}

export const zoneLabel = (layer: Layer) => layerLabels[layer].label
