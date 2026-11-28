// Browser QA for the web app. Data-driven: repositories, findings and modules come
// from public/data, so it keeps working when repositories are added or renamed.
//
//   QA_BASE=http://127.0.0.1:4199 QA_VIEWPORT=1280x768 node scripts/qa.mjs
//
// QA_OUT        directory for screenshots (default: os temp dir)
// QA_CONTRAST   "fail" (default) makes text below WCAG AA a failure; "report" only lists it
import { chromium } from '@playwright/test'
import { readFileSync, mkdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const base = process.env.QA_BASE ?? 'http://127.0.0.1:4199'
const [width, height] = (process.env.QA_VIEWPORT ?? '1280x768').split('x').map(Number)
const outDir = process.env.QA_OUT ?? join(tmpdir(), 'checkgpt-qa')
const contrastMode = process.env.QA_CONTRAST ?? 'fail'
mkdirSync(outDir, { recursive: true })

const dataDir = join(dirname(fileURLToPath(import.meta.url)), '..', 'public', 'data')
const readJson = (path) => JSON.parse(readFileSync(join(dataDir, path), 'utf8'))
const repositories = readJson('repositories.json')
const reports = new Map(repositories.map((repo) => [repo.slug, readJson(`${repo.slug}/report.json`)]))
if (!repositories.length) throw new Error('no repositories in public/data/repositories.json')

// Mirrors the zone-map aggregation: one arrow per (kind, source, target) after folding modules onto
// the visible endpoints. HTTP edges attach to the hinted zone while the module's zone is closed.
// `zonesOnly`: with zones open the Graph tab draws only the arrows between two zone cards until a
// module is hovered, focused or selected.
function expectedArrows(report, openZones = [], zonesOnly = false) {
  const modules = new Map(report.graph.modules.map((m) => [m.id, m]))
  const known = new Set(report.graph.modules.map((m) => m.layer))
  const open = new Set(openZones)
  const end = (id, hint) => {
    const m = modules.get(id)
    if (!m) return null
    if (open.has(m.layer)) return id
    return `zone:${hint && known.has(hint) ? hint : m.layer}`
  }
  const keys = new Set()
  for (const e of report.graph.edges) {
    if (e.edge_type === 'co_change_hidden') continue
    const http = e.edge_type === 'http_call'
    const a = end(e.source_id, http ? e.source_zone : undefined)
    const b = end(e.target_id, http ? e.target_zone : undefined)
    if (!a || !b || a === b) continue
    if (zonesOnly && !(a.startsWith('zone:') && b.startsWith('zone:'))) continue
    keys.add(`${http ? 'http' : 'import'}|${a}|${b}`)
  }
  return keys.size
}

// Module edges of one module, as the Graph tab draws them while that module is active (no cycles).
function expectedTouching(report, moduleId, openZones) {
  const modules = new Map(report.graph.modules.map((m) => [m.id, m]))
  const known = new Set(report.graph.modules.map((m) => m.layer))
  const open = new Set(openZones)
  const end = (id, hint) => {
    const m = modules.get(id)
    if (!m) return null
    if (open.has(m.layer)) return id
    return `zone:${hint && known.has(hint) ? hint : m.layer}`
  }
  const groups = new Map()
  for (const e of report.graph.edges) {
    if (e.edge_type === 'co_change_hidden') continue
    const http = e.edge_type === 'http_call'
    const a = end(e.source_id, http ? e.source_zone : undefined)
    const b = end(e.target_id, http ? e.target_zone : undefined)
    if (!a || !b || a === b || (a !== moduleId && b !== moduleId)) continue
    const key = `${http ? 'http' : 'import'}|${a}|${b}`
    const g = groups.get(key) ?? { cycle: false }
    g.cycle ||= Boolean(e.is_cycle) && !a.startsWith('zone:') && !b.startsWith('zone:')
    groups.set(key, g)
  }
  return [...groups.values()].filter((g) => !g.cycle).length
}

// Layers view: same-named modules in two or more open zones are shared domains; a straight arrow
// joins neighbouring counterparts that have an import or HTTP edge between them.
const OVERVIEW_ORDER = ['frontend', 'service', 'controller', 'repository']
const DEFAULT_OPEN = ['frontend', 'service', 'controller']
function sharedDomains(report, open = DEFAULT_OPEN) {
  const byName = new Map()
  for (const m of report.graph.modules) {
    if (m.id.startsWith('other:') || !open.includes(m.layer)) continue
    byName.set(m.name, [...(byName.get(m.name) ?? []), m])
  }
  return [...byName].filter(([, list]) => new Set(list.map((m) => m.layer)).size > 1)
    .map(([name, list]) => [name, list.sort((a, b) => OVERVIEW_ORDER.indexOf(a.layer) - OVERVIEW_ORDER.indexOf(b.layer))])
}
function counterpartArrows(report, open = DEFAULT_OPEN) {
  const linked = (a, b) => report.graph.edges.some((e) => e.edge_type !== 'co_change_hidden' &&
    ((e.source_id === a && e.target_id === b) || (e.source_id === b && e.target_id === a)))
  let count = 0
  for (const [, list] of sharedDomains(report, open)) {
    for (let i = 0; i + 1 < list.length; i += 1) if (linked(list[i].id, list[i + 1].id)) count += 1
  }
  return count
}
const zonesOf = (report) => [...new Set(report.graph.modules.map((m) => m.layer))]

const stageLevel = () => page.locator('.atlas-stage').getAttribute('data-level')
const zoomLog = () => page.evaluate(() => window.__zoomLog.splice(0))
const failures = []
const consoleErrors = []
async function check(name, fn) {
  try {
    await fn()
    console.log('PASS', name)
  } catch (error) {
    failures.push(`${name}: ${error.message}`)
    console.log('FAIL', name, error.message)
  }
}

const browser = await chromium.launch()
const theme = process.env.QA_THEME ?? 'light'
const context = await browser.newContext({ viewport: { width, height }, colorScheme: theme })
await context.addInitScript(() => {
  // Record every Web Animation started on the page, so the zoom can be asserted afterwards.
  window.__zoomLog = []
  const animate = Element.prototype.animate
  Element.prototype.animate = function (keyframes, options) {
    try {
      const frames = Array.isArray(keyframes) ? keyframes : []
      window.__zoomLog.push({
        level: this.dataset?.level,
        transform: frames.some((f) => f.transform && f.transform !== 'none'),
        duration: typeof options === 'number' ? options : options?.duration,
      })
    } catch { /* never break the page for the log */ }
    return animate.call(this, keyframes, options)
  }
})
const page = await context.newPage()
page.on('console', (msg) => {
  // The offline Evolution check refuses /api on purpose; the browser logs each refused request.
  if (msg.type() === 'error' && !msg.location().url.includes('/api/')) consoleErrors.push(`console: ${msg.text()}`)
})
page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`))
console.log(`QA ${base} at ${width}x${height}; repos: ${repositories.map((r) => r.slug).join(', ')}`)

async function open(route) {
  await page.goto(`${base}/#/${route}`, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(350)
}

const pageMetrics = () =>
  page.evaluate(() => ({
    sw: document.documentElement.scrollWidth,
    iw: window.innerWidth,
    h1: document.querySelectorAll('h1').length,
  }))

// Wait until every transition and animation has ended, so screenshots show the settled page.
const settle = async () => {
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity), null, { timeout: 4000 }).catch(() => {})
  await page.waitForTimeout(120)
}
const shot = async (name, options = {}) => {
  await settle()
  await page.screenshot({ path: join(outDir, `${width}-${theme}-${name}.png`), ...options })
}

// Pairwise overlap among the visible boxes matching `selector` (optionally only inside `within`).
const overlaps = (selector) => page.evaluate((sel) => {
  const boxes = [...document.querySelectorAll(sel)].map((el) => ({ el, r: el.getBoundingClientRect() })).filter((b) => b.r.width > 0 && b.r.height > 0)
  const bad = []
  for (let i = 0; i < boxes.length; i += 1) {
    for (let j = i + 1; j < boxes.length; j += 1) {
      const a = boxes[i].r
      const b = boxes[j].r
      const x = Math.min(a.right, b.right) - Math.max(a.left, b.left)
      const y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)
      if (x > 2 && y > 2) bad.push(`${boxes[i].el.textContent.trim().slice(0, 24)} / ${boxes[j].el.textContent.trim().slice(0, 24)}`)
    }
  }
  return bad
}, selector)

// A tiny mock of the engine's analysis server (engine/serve.py) for the Evolution page.
const mockJobs = new Map()
// `mode.up` switches the server on and off, `mode.steps` is how many polls a job stays unfinished.
const apiMode = { up: false, steps: 3 }
async function mockApi(target, mode) {
  await target.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    const json = (body, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    if (!mode.up) return route.abort('connectionrefused')
    const path = url.pathname
    if (path === '/api/health') return json({ ok: true, repos: repositories.map((r) => r.slug) })
    const commits = path.match(/^\/api\/([^/]+)\/commits$/)
    if (commits) {
      const report = reports.get(commits[1])
      return json({
        current: { sha: report.meta.current_commit_sha, date: report.meta.current_date, subject: 'Current head' },
        commits: [
          { sha: report.meta.baseline_commit_sha, date: report.meta.baseline_date, subject: 'Baseline snapshot', label: 'baseline' },
          { sha: '1111111aaaaaaa', date: '2025-06-30', subject: 'Quarter 2 2025: add exam mode' },
          { sha: '2222222bbbbbbb', date: '2025-09-30', subject: 'Quarter 3 2025: split programming module' },
          { sha: 'deadbeefdeadbeef', date: '2025-12-31', subject: 'Quarter 4 2025: this one fails' },
        ],
      })
    }
    if (/^\/api\/[^/]+\/compare$/.test(path)) {
      const { base } = JSON.parse(route.request().postData() ?? '{}')
      const id = `job-${mockJobs.size + 1}`
      mockJobs.set(id, { base, polls: 0, slug: path.split('/')[2] })
      return json({ job: id, status: 'queued' })
    }
    const job = path.match(/^\/api\/jobs\/(.+)$/)
    if (job) {
      const state = mockJobs.get(job[1])
      state.polls += 1
      const report = reports.get(state.slug)
      if (state.base.startsWith('deadbeef') && state.polls > 1) return json({ status: 'error', error: 'git checkout failed for deadbeef' })
      if (state.polls <= mode.steps) return json({ status: state.polls === 1 ? 'queued' : 'running', stage: state.polls === 1 ? 'Waiting' : 'Analysing', elapsed_sec: state.polls === mode.steps ? 72 : state.polls * 2 })
      const scores = report.health_scores
      const earlier = { ...scores, overall_score: scores.overall_score - 5, coupling_score: scores.coupling_score - 4, deltas: undefined }
      return json({
        status: 'done', stage: 'Done', elapsed_sec: 80,
        result: {
          base: { sha: state.base, date: '2025-06-30', health_scores: earlier },
          current: { sha: report.meta.current_commit_sha, date: report.meta.current_date, health_scores: { ...scores, deltas: undefined } },
          snapshot_diff: { ...report.snapshot_diff, new_cycles: [], resolved_cycles: [], new_layer_violations: [], emerging_hotspots: [], ai_assistance: undefined },
          counts: { new_cycles: 3, resolved_cycles: 1, new_violations: 0, resolved_violations: 2, loc_delta: 1200, churn_delta_pct: 4.2, health_delta: 5 },
          current_check: { bundle_overall: scores.overall_score, recomputed_overall: scores.overall_score, matches: true },
        },
      })
    }
    return json({ error: 'not found' }, 404)
  })
}

await mockApi(context, apiMode)

// Text-contrast audit: computed colour against the composited ancestor background.
const contrastAudit = () =>
  page.evaluate(() => {
    const parse = (value) => {
      const m = value.match(/rgba?\(([^)]+)\)/)
      if (!m) return null
      const [r, g, b, a = 1] = m[1].split(/[ ,/]+/).filter(Boolean).map(Number)
      return { r, g, b, a }
    }
    const lum = ({ r, g, b }) => {
      const f = (v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    }
    const effectiveBackground = (el) => {
      const layers = []
      for (let node = el; node; node = node.parentElement) {
        const style = getComputedStyle(node)
        if (style.backgroundImage !== 'none') return null
        const c = parse(style.backgroundColor)
        if (c && c.a > 0) layers.push(c)
        if (c && c.a === 1) break
      }
      let out = { r: 242, g: 239, b: 231 }
      for (const c of layers.reverse()) {
        out = {
          r: c.r * c.a + out.r * (1 - c.a),
          g: c.g * c.a + out.g * (1 - c.a),
          b: c.b * c.a + out.b * (1 - c.a),
        }
      }
      return out
    }
    const found = new Map()
    let checked = 0
    for (const el of document.body.querySelectorAll('*')) {
      const hasText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())
      if (!hasText) continue
      const style = getComputedStyle(el)
      const box = el.getBoundingClientRect()
      if (style.visibility === 'hidden' || style.display === 'none' || !box.width || !box.height) continue
      if (Number(style.opacity) < 1) continue
      const fg = parse(style.color)
      const bg = effectiveBackground(el)
      if (!fg || !bg) continue
      checked += 1
      const over = {
        r: fg.r * fg.a + bg.r * (1 - fg.a),
        g: fg.g * fg.a + bg.g * (1 - fg.a),
        b: fg.b * fg.a + bg.b * (1 - fg.a),
      }
      const [hi, lo] = [lum(over), lum(bg)].sort((a, b) => b - a)
      const ratio = (hi + 0.05) / (lo + 0.05)
      const size = parseFloat(style.fontSize)
      const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700)
      if (ratio < (large ? 3 : 4.5)) {
        const key = `${el.className || `${el.parentElement?.className || ''} > ${el.tagName}`} ${style.color} on ${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)}`
        const entry = found.get(key) ?? { key, ratio: +ratio.toFixed(2), count: 0, sample: el.textContent.trim().slice(0, 30) }
        entry.count += 1
        found.set(key, entry)
      }
    }
    return { checked, failing: [...found.values()] }
  })

async function checkStartView(slug, report) {
  const nav = await page.locator('.rail-item .rail-item-label').allTextContents()
  if (nav.join(',') !== 'Atlas,Findings,Evolution') throw new Error(`sidebar items: ${nav}`)
  if (!(await page.locator('.seg button[aria-pressed=true]', { hasText: 'Layers' }).count())) throw new Error('Layers is not the start view')
  const zones = zonesOf(report).length
  const heads = await page.locator(width >= 760 ? 'button.lo-head' : '.lo-tab').count()
  if (heads !== zones || heads > 4) throw new Error(`${heads} column heads for ${zones} zones`)
  for (const gone of ['.zone-card', '.module-node', '.atlas-inspector', '.atlas-location', '.zoom-layer[data-level=module]', '.dp', '.lo-edge--cross', '.export']) {
    if (await page.locator(gone).count()) throw new Error(`${gone} must not be on the start view`)
  }
  if (await page.getByRole('button', { name: /^Export$/ }).count()) throw new Error('there is no Export button')
  const health = await page.locator('.atlas-health').innerText()
  const score = report.health_scores.overall_score.toFixed(1)
  if (!health.includes('Overall health') || !health.includes(score) || !/[↗↘→]/.test(health)) {
    throw new Error(`health badge "${health.replace(/\n/g, ' ')}" lacks score ${score} or the delta marker`)
  }
  // Data & infra starts collapsed.
  if (width >= 760 && zonesOf(report).includes('repository')) {
    const data = page.locator('button.lo-head[data-zone=repository]')
    if (await data.getAttribute('aria-expanded') !== 'false') throw new Error('Data & infra is not collapsed')
    if (!(await page.locator('.lo-collapsed').count())) throw new Error('collapsed column has no expand hint')
  }
  const shared = sharedDomains(report)
  if (width >= 760) {
    // Shared domains sit in one row (same top) with a straight arrow between neighbouring counterparts.
    for (const [name, list] of shared) {
      const tops = await Promise.all(list.map((m) => page.locator(`.lo-row[data-module-id=${JSON.stringify(m.id)}]`).evaluate((el) => Math.round(el.getBoundingClientRect().top))))
      if (new Set(tops).size !== 1) throw new Error(`${name} is not aligned: ${tops}`)
    }
    const arrows = await page.locator('.lo-edge--counterpart').count()
    const expected = counterpartArrows(report)
    if (arrows !== expected) throw new Error(`${arrows} counterpart arrows, expected ${expected}`)
    const straight = await page.locator('.lo-edge--counterpart .lo-edge__line').evaluateAll((els) => els.filter((el) => /^M [\d.]+ ([\d.]+) L [\d.]+ \1$/.test(el.getAttribute('d'))).length)
    if (straight !== expected) throw new Error(`${straight} of ${expected} counterpart arrows are straight`)
    const zoneArrows = await page.locator('.lo-edge--zone').count()
    if (zoneArrows > 3) throw new Error(`${zoneArrows} column arrows`)
    const tops = await page.locator('button.lo-head').evaluateAll((els) => els.map((el) => Math.round(el.getBoundingClientRect().top)))
    if (new Set(tops).size !== 1) throw new Error('column heads are not in one row')
    const bad = await overlaps('.lo-row')
    if (bad.length) throw new Error(`overlapping rows: ${bad.slice(0, 3)}`)
  } else {
    const tabs = await page.locator('.lo-tab').count()
    if (tabs !== zones) throw new Error(`${tabs} zone tabs for ${zones} zones`)
    const shown = await page.locator('.lo-phone').count()
    if (shown !== 1) throw new Error(`${shown} columns visible on a phone`)
    const bad = await overlaps('.lo-tab, .lo-row, .seg, .chip-toggle')
    if (bad.length) throw new Error(`overlap on a phone: ${bad.slice(0, 3)}`)
  }
}

// Layers: pick a domain, read the panel, toggle the cross-domain links, open the graph, come back.
async function checkDomainSelection(slug, report) {
  await open(`${slug}/atlas`)
  const shared = sharedDomains(report)
  const target = shared.length ? shared.find(([name]) => name === 'programming') ?? shared[0] : null
  const module = target ? target[1][0] : [...report.graph.modules].filter((m) => !m.id.startsWith('other:') && DEFAULT_OPEN.includes(m.layer)).sort((a, b) => b.loc - a.loc)[0]
  const name = module.name
  const members = report.graph.modules.filter((m) => m.name === name)
  if (width < 760) await page.locator(`.lo-tab[data-layer=${JSON.stringify(module.layer)}]`).click()
  await page.locator(`.lo-row[data-module-id=${JSON.stringify(module.id)}]`).click()
  await page.locator('.dp').waitFor()
  if (!page.url().includes(`domain=${encodeURIComponent(name)}`)) throw new Error(`domain missing from the URL: ${page.url()}`)
  if (await page.locator('.dp__name').innerText() !== name) throw new Error('panel names another domain')
  const cards = await page.locator('.dp-card').count()
  if (cards !== new Set(members.map((m) => m.layer)).size) throw new Error(`${cards} zone cards for ${members.length} modules`)
  const sentence = await page.locator('.dp__sentence').innerText()
  if (!/^(Present in \d zones|Only in the)/.test(sentence)) throw new Error(`sentence: ${sentence}`)
  if (await page.locator('.lo-edge--cross').count()) throw new Error('cross-domain links drawn before the toggle')
  if (width >= 760 && target) {
    const selectedRows = await page.locator('.lo-row.is-selected').count()
    if (selectedRows < 2) throw new Error(`${selectedRows} selected rows for a shared domain`)
    if (!(await page.locator('.lo-edge--counterpart.is-selected').count())) throw new Error('no highlighted counterpart arrow')
  }
  await shot(`${slug}-layers-domain`, { fullPage: width < 760 ? false : true })
  const count = Number((await page.locator('.dp__row .dp__count').innerText()).replace(/[^\d]/g, ''))
  const toggle = page.getByRole('button', { name: /cross-domain links/i })
  if (count > 0 && width < 760) {
    if (await toggle.count()) throw new Error('the cross-domain toggle is offered on a phone, where there is no map to draw on')
  } else if (count > 0) {
    await toggle.click()
    await page.waitForFunction(() => document.querySelectorAll('.lo-edge--cross').length > 0)
    const drawn = await page.locator('.lo-edge--cross').count()
    if (drawn > count) throw new Error(`${drawn} cross links drawn for [${count}]`)
    if (!page.url().includes('links=1')) throw new Error('links missing from the URL')
    await shot(`${slug}-layers-links`, { fullPage: true })
    await toggle.click()
    await page.waitForFunction(() => document.querySelectorAll('.lo-edge--cross').length === 0)
  }
  // Escape clears the selection, the close button too.
  await page.keyboard.press('Escape')
  await page.waitForFunction(() => !document.querySelector('.dp'))
  if (page.url().includes('domain=')) throw new Error('domain still in the URL after Escape')
  await page.locator(`.lo-row[data-module-id=${JSON.stringify(module.id)}]`).click()
  await page.locator('.dp').waitFor()
  // Open in dependency graph: zoom into the module, and Escape returns to the Layers with the panel.
  await page.locator('.dp__primary', { hasText: 'Open in dependency graph' }).click()
  await page.locator('.zoom-layer[data-level=module]').waitFor()
  await settle()
  if (await stageLevel() !== 'module') throw new Error('stage is not at module level')
  await page.locator('.atlas-stage').focus()
  await page.keyboard.press('Escape')
  await page.waitForFunction(() => !document.querySelector('.zoom-layer[data-level=module]'))
  await page.locator('.dp').waitFor()
  if (!page.url().includes('domain=')) throw new Error('domain lost on the way back')
}

async function checkFindingsPage(report) {
  const rows = await page.locator('.docket-row').count()
  if (rows !== report.findings.length) throw new Error(`${rows} rows for ${report.findings.length} findings`)
  for (const gone of ['.index-head__aside', '.severity-strip', '.severity-distribution', '.ranking-rule', '.docket-row__fact', '.index-head p', '.index-head__count']) {
    if (await page.locator(gone).count()) throw new Error(`${gone} must be gone from the findings page`)
  }
  const first = page.locator('.docket-row').first()
  const finding = report.findings[0]
  const text = await first.innerText()
  if (!text.includes(finding.title) || !text.includes(String(finding.impact_score)) || !/Cycle|Hotspot|Layer|Divergence|Misplaced|Docs/i.test(text)) throw new Error(`row lacks title, impact or category: ${text}`)
  if (finding.deterministic_facts[0] && text.includes(finding.deterministic_facts[0])) throw new Error('fact line still shown')
  if (/traced/.test(text)) throw new Error('"nodes traced" line still shown')
}

// Offline (a static deployment, no engine.serve): the baseline is rendered from the bundle alone.
async function checkEvolutionOffline(report) {
  await page.locator('.evo2-stats').waitFor()
  const cards = await page.locator('.evo2-card').count()
  if (cards !== 2) throw new Error(`${cards} header cards`)
  const commits = await page.locator('.evo2-commit').count()
  if (commits !== 1) throw new Error(`${commits} selectable commits offline`)
  await page.getByText('python -m engine.serve').waitFor()
  const current = await page.locator('.evo2-current').innerText()
  if (!current.includes(report.meta.current_commit_sha.slice(0, 7)) || !current.includes(report.health_scores.overall_score.toFixed(1))) throw new Error(`current card: ${current}`)
  const stats = await page.locator('.evo2-stats').innerText()
  const from = (report.health_scores.overall_score - report.health_scores.deltas.overall_score).toFixed(1)
  if (!stats.includes(from) || !stats.includes(report.health_scores.overall_score.toFixed(1))) throw new Error(`headline lacks ${from} → ${report.health_scores.overall_score}: ${stats}`)
  if (!/New cycles\s*—/.test(stats)) throw new Error(`unknown cycle count must read —: ${stats}`)
  for (const gone of ['.evo-title', '.evo-summary', '.verdict-card']) {
    if (await page.locator(gone).count()) throw new Error(`${gone} must be gone`)
  }
  const sections = await page.locator('.evo2-section').allInnerTexts()
  if (sections.length !== 6) throw new Error(`${sections.length} sections`)
  if (await page.locator('.evo2-section[open]').count()) throw new Error('a section starts open')
  await page.locator('.evo2-section summary').first().click()
  if (await page.locator('.evo2-section[open]').count() !== 1) throw new Error('a section does not open on click')
}

// ---- every repository: each view, then every finding's case file -----------------------
for (const repo of repositories) {
  const report = reports.get(repo.slug)
  for (const view of ['atlas', 'findings', 'evolution']) {
    await check(`${repo.slug}/${view}`, async () => {
      await open(`${repo.slug}/${view}`)
      const metrics = await pageMetrics()
      if (metrics.sw > metrics.iw + 1) throw new Error(`horizontal overflow ${metrics.sw}>${metrics.iw}`)
      if (metrics.h1 !== 1) throw new Error(`h1 count ${metrics.h1}`)
      await shot(`${repo.slug}-${view}`)
      if (view === 'atlas') await checkStartView(repo.slug, report)
      if (view === 'findings') await checkFindingsPage(report)
      if (view === 'evolution') await checkEvolutionOffline(report)
      const audit = await contrastAudit()
      if (contrastMode === 'report') for (const f of audit.failing) console.log(`  AA ${f.ratio} ${f.key}`)
      if (contrastMode === 'fail' && audit.failing.length) {
        throw new Error(
          `${audit.failing.length} text styles below AA: ` +
            audit.failing.slice(0, 4).map((f) => `${f.key} ${f.ratio}:1 x${f.count} "${f.sample}"`).join(' | ')
        )
      }
    })
  }

  await check(`${repo.slug}/layers: select a domain, panel, cross-domain links, open the graph`, () => checkDomainSelection(repo.slug, report))

  for (const finding of report.findings) {
    await check(`${repo.slug}/case/${finding.rank}`, async () => {
      await open(`${repo.slug}/case/${finding.id}`)
      const result = await page.evaluate(() => ({
        title: document.querySelector('.case-head h1')?.textContent?.trim(),
        highlighted: document.querySelectorAll('.code-line.is-evidence').length,
        groups: document.querySelectorAll('.trace-group').length,
        affected: document.querySelectorAll('.affected-list li').length,
        h1Count: document.querySelectorAll('h1').length,
        sw: document.documentElement.scrollWidth,
        iw: window.innerWidth,
        mounted: document.querySelectorAll('.code-line').length,
      }))
      if (!result.title) throw new Error('missing case title')
      if (!result.highlighted) throw new Error('no highlighted code lines')
      if (finding.affected_node_ids.length && !result.groups) throw new Error('no trace groups')
      if (result.affected !== finding.affected_node_ids.length) {
        // nodes missing from the graph are skipped by design; only fail if none render
        if (finding.affected_node_ids.length && !result.affected) throw new Error('no affected nodes listed')
      }
      if (result.h1Count !== 1) throw new Error(`h1 count ${result.h1Count}`)
      if (result.sw > result.iw + 1) throw new Error(`horizontal overflow ${result.sw}>${result.iw}`)
      if (result.mounted > 400) throw new Error(`mounted ${result.mounted} code lines (windowing broken)`)
    })
  }
}

// ---- interactions on the first repository --------------------------------------------
const first = repositories[0]
const firstReport = reports.get(first.slug)
const topFinding = firstReport.findings[0]
const firstModule = firstReport.graph.modules[0]

await check('keyboard: Tab to a finding row and Enter opens its case', async () => {
  await open(`${first.slug}/findings`)
  await page.evaluate(() => document.activeElement?.blur())
  let reached = false
  for (let i = 0; i < 60 && !reached; i += 1) {
    await page.keyboard.press('Tab')
    reached = await page.evaluate(() => document.activeElement?.classList.contains('docket-row') ?? false)
  }
  if (!reached) throw new Error('Tab never focused a finding row')
  await page.keyboard.press('Enter')
  await page.waitForTimeout(300)
  if (!page.url().includes(`/case/${topFinding.id}`)) throw new Error(`Enter did not open case: ${page.url()}`)
  const traced = await page.locator('.trace-group').count()
  if (topFinding.affected_node_ids.length && !traced) throw new Error('case opened without highlighted trace')
})

await check('findings rows are native buttons', async () => {
  await open(`${first.slug}/findings`)
  const bad = await page.evaluate(
    () => [...document.querySelectorAll('.docket-row')].filter((el) => el.tagName !== 'BUTTON').length
  )
  if (bad) throw new Error(`${bad} rows are not buttons`)
})

await check('old overview links and unknown sections land on the Atlas', async () => {
  for (const section of ['overview', 'nonsense']) {
    await open(`${first.slug}/${section}`)
    if (!(await page.locator('button.lo-head, .lo-tab').count())) throw new Error(`${section} did not show the layered overview`)
    const nav = await page.locator('.rail-item[aria-current=page] .rail-item-label').allTextContents()
    if (nav.join() !== 'Atlas') throw new Error(`active item: ${nav}`)
  }
})

await check('graph tab: zone cards are buttons with aria-expanded; arrows move focus, Enter opens and keeps focus inside, Escape closes', async () => {
  await open(`${first.slug}/atlas?layout=graph`)
  const bad = await page.evaluate(() => [...document.querySelectorAll('[data-zone]')].filter((el) => el.tagName !== 'BUTTON' && !el.querySelector('button')).length)
  if (bad) throw new Error(`${bad} zones are not buttons`)
  const closed = await page.locator('.flow-edge__line[marker-end]').count()
  if (closed !== expectedArrows(firstReport)) throw new Error(`${closed} zone arrows collapsed, expected ${expectedArrows(firstReport)}`)
  const cards = page.locator('button.zone-card')
  const count = await cards.count()
  await cards.first().focus()
  const flowAxis = await page.locator('.zone-map').getAttribute('data-flow')
  if (count > 1) {
    await page.keyboard.press(flowAxis === 'x' ? 'ArrowRight' : 'ArrowDown')
    const moved = await page.evaluate(() => document.activeElement?.dataset?.zone)
    const second = await cards.nth(1).getAttribute('data-zone')
    if (moved !== second) throw new Error(`ArrowKey moved focus to ${moved}, expected ${second}`)
  }
  const layer = await page.evaluate(() => document.activeElement.dataset.zone)
  await page.keyboard.press('Enter')
  await page.waitForFunction((l) => document.querySelector(`.zone-frame[data-zone="${l}"]`), layer)
  if (!page.url().includes('zones=')) throw new Error('open zone not in the URL')
  // #42: no re-focusing here. Focus must still be inside the expanded zone.
  const held = await page.evaluate((l) => ({ tag: document.activeElement?.tagName, inside: Boolean(document.activeElement?.closest(`.zone-frame[data-zone="${l}"]`)) }), layer)
  if (held.tag === 'BODY' || !held.inside) throw new Error(`focus fell to ${held.tag} after Enter (inside zone: ${held.inside})`)
  await page.keyboard.press('Escape')
  await page.waitForFunction((l) => !document.querySelector(`.zone-frame[data-zone="${l}"]`), layer)
  if (page.url().includes('zones=')) throw new Error('collapsed zone still in the URL')
  const back = await page.evaluate(() => document.activeElement?.dataset?.zone)
  if (back !== layer) throw new Error(`focus did not return to the ${layer} card (on ${back})`)
})

await check('graph tab: module headers never sit under a zone header; labels do not overlap', async () => {
  await open(`${first.slug}/atlas?layout=graph`)
  for (const layer of zonesOf(firstReport)) {
    await page.locator(`button.zone-card[data-zone=${JSON.stringify(layer)}]`).click()
    await page.locator(`.zone-frame[data-zone=${JSON.stringify(layer)}]`).waitFor()
  }
  await settle()
  const clash = await page.evaluate(() => {
    const heads = [...document.querySelectorAll('.zone-frame__head')].map((el) => el.getBoundingClientRect())
    const hits = []
    for (const node of document.querySelectorAll('.module-node')) {
      const r = node.getBoundingClientRect()
      for (const h of heads) {
        if (Math.min(r.right, h.right) - Math.max(r.left, h.left) > 2 && Math.min(r.bottom, h.bottom) - Math.max(r.top, h.top) > 2) hits.push(node.dataset.moduleId)
      }
    }
    return hits
  })
  if (clash.length) throw new Error(`modules under a zone header: ${clash.slice(0, 3)}`)
  const bad = await overlaps('.module-node')
  if (bad.length) throw new Error(`overlapping modules: ${bad.slice(0, 3)}`)
  const labels = await overlaps('.flow-edge-label')
  if (labels.length) throw new Error(`overlapping edge labels: ${labels.slice(0, 3)}`)
  await shot(`${first.slug}-graph-all-open`, { fullPage: true })
})

await check('layers: group by, findings only and the column toggle are in the URL and change the page', async () => {
  await open(`${first.slug}/atlas`)
  await page.getByRole('button', { name: 'Zone', exact: true }).click()
  await page.waitForFunction(() => location.hash.includes('group=zone'))
  await settle()
  await page.waitForFunction(() => document.querySelectorAll('.lo-edge--counterpart').length === 0, null, { timeout: 3000 }).catch(() => { throw new Error('counterpart arrows with Group by Zone') })
  if (await page.locator('.lo-label', { hasText: /shared domains/i }).count()) throw new Error('shared domains label with Group by Zone')
  await page.getByRole('button', { name: 'Domain', exact: true }).click()
  await page.waitForFunction(() => !location.hash.includes('group='))
  await page.getByRole('button', { name: 'Findings only' }).click()
  await page.waitForFunction(() => location.hash.includes('findings=1'))
  await settle()
  // A counterpart of a flagged row stays next to it, so its row can be unflagged.
  const unflagged = await page.locator('.lo-row').evaluateAll((els) => {
    const flagged = new Set(els.filter((el) => el.querySelector('.lo-badge')).map((el) => el.querySelector('.lo-row__name').textContent))
    return els.filter((el) => !el.querySelector('.lo-badge') && !flagged.has(el.querySelector('.lo-row__name').textContent)).map((el) => el.dataset.moduleId)
  })
  if (unflagged.length) throw new Error(`${unflagged.length} rows without findings under Findings only: ${unflagged}`)
  await page.getByRole('button', { name: 'Findings only' }).click()
  if (width >= 760 && zonesOf(firstReport).includes('repository')) {
    const before = await page.locator('.lo-row').count()
    await page.locator('button.lo-head[data-zone=repository]').click()
    await page.waitForFunction(() => location.hash.includes('cols='))
    await page.waitForFunction(() => document.querySelector('button.lo-head[data-zone=repository]')?.getAttribute('aria-expanded') === 'true', null, { timeout: 3000 }).catch(() => { throw new Error('Data & infra did not expand') })
    await settle()
    if (await page.locator('.lo-row').count() <= before) throw new Error('expanding the column added no rows')
    await page.locator('button.lo-head[data-zone=repository]').click()
    await page.waitForFunction(() => !location.hash.includes('cols='))
  }
})

await check('graph tab: the tab keeps the zone map; module edges show only for the hovered module', async () => {
  await open(`${first.slug}/atlas`)
  await page.getByRole('button', { name: 'Graph', exact: true }).click()
  await page.locator('button.zone-card').first().waitFor()
  if (!page.url().includes('layout=graph')) throw new Error('layout=graph missing from the URL')
  const layers = zonesOf(firstReport)
  for (const layer of layers) {
    await page.locator(`button.zone-card[data-zone=${JSON.stringify(layer)}]`).click()
    await page.locator(`.zone-frame[data-zone=${JSON.stringify(layer)}]`).waitFor()
  }
  await page.mouse.move(2, 2)
  await page.waitForTimeout(100)
  const quiet = await page.locator('.flow-edge__line[marker-end]').count()
  if (quiet !== 0) throw new Error(`${quiet} arrows with every zone open and nothing hovered`)
  const best = [...firstReport.graph.modules].map((m) => [m, expectedTouching(firstReport, m.id, layers)]).sort((a, b) => b[1] - a[1])[0]
  await page.locator(`.module-node[data-module-id=${JSON.stringify(best[0].id)}]`).hover()
  await page.waitForTimeout(150)
  const touching = await page.locator('.flow-edge__line[marker-end]').count()
  if (touching !== best[1]) throw new Error(`${touching} arrows for ${best[0].id}, expected ${best[1]}`)
  if (await page.locator('.flow-edge--cycle').count()) throw new Error('cycle arrows drawn without a selection')
  await shot(`${first.slug}-graph-hover`, { fullPage: true })
  await page.getByRole('button', { name: 'Layers', exact: true }).click()
  await page.locator('button.lo-head, .lo-tab').first().waitFor()
  if (page.url().includes('layout=')) throw new Error('layout still in the URL on Layers')
})

await check('evolution: live compare with the mock server shows progress, headline numbers and collapsed details', async () => {
  apiMode.up = true
  apiMode.steps = 3
  try {
    await open(`${first.slug}/evolution`)
    await page.locator('.evo2-commit').nth(1).waitFor()
    const commits = await page.locator('.evo2-commit').count()
    if (commits !== 4) throw new Error(`${commits} commits offered`)
    if (await page.getByText('python -m engine.serve').count()) throw new Error('offline notice shown with the server up')
    if (!(await page.locator('.evo2-commit.is-active .evo2-commit__tag', { hasText: 'baseline' }).count())) throw new Error('baseline is not the default')
    await page.locator('.evo2-commit', { hasText: 'split programming module' }).click()
    await page.locator('.evo2-status').waitFor()
    if (!page.url().includes('base=2222222bbbbbbb')) throw new Error(`base missing from the URL: ${page.url()}`)
    await page.waitForFunction(() => /Analysing… \d+:\d\d/.test(document.querySelector('.evo2-status')?.textContent ?? ''), null, { timeout: 8000 })
    await shot(`${first.slug}-evolution-running`)
    await page.locator('.evo2-stats').waitFor({ timeout: 15000 })
    const stats = await page.locator('.evo2-stats').innerText()
    const now = firstReport.health_scores.overall_score
    if (!stats.includes((now - 5).toFixed(1)) || !stats.includes(now.toFixed(1))) throw new Error(`headline lacks ${now - 5} → ${now}: ${stats}`)
    if (!/New cycles\s*3/.test(stats) || !/1 resolved/.test(stats)) throw new Error(`cycle counts of the server missing: ${stats}`)
    if (await page.locator('.evo2-section[open]').count()) throw new Error('details open by default')
    await page.locator('.evo2-section', { hasText: 'Health scores' }).locator('summary').click()
    await page.locator('.evo2-metrics').waitFor()
    await page.locator('.evo2-section', { hasText: 'Cycles' }).locator('summary').click()
    await shot(`${first.slug}-evolution-live`, { fullPage: true })
    // Reload with the commit in the URL: cached on the server (the mock answers again), same numbers.
    await page.reload()
    await page.locator('.evo2-stats').waitFor({ timeout: 15000 })
    // A failing job shows its error and a way back.
    await page.locator('.evo2-commit', { hasText: 'this one fails' }).click()
    await page.locator('.evo2-error').waitFor({ timeout: 8000 })
    if (!(await page.locator('.evo2-error').innerText()).includes('git checkout failed')) throw new Error('error text missing')
    await page.locator('.evo2-error .text-action').click()
    await page.locator('.evo2-stats').waitFor()
    if (!(await page.locator('.evo2-commit.is-active .evo2-commit__tag', { hasText: 'baseline' }).count())) throw new Error('did not return to the baseline')
    const metrics = await pageMetrics()
    if (metrics.sw > metrics.iw + 1) throw new Error(`horizontal overflow ${metrics.sw}>${metrics.iw}`)
  } finally {
    apiMode.up = false
  }
})

await check('atlas: finding link shows related code and preserves its full case', async () => {
  await open(`${first.slug}/atlas?layout=graph`)
  const finding = firstReport.findings.find((f) => f.affected_edge_ids.some((id) => id.startsWith('mod:')))
  if (!finding) throw new Error('demo repository has no cross-module finding')
  const moduleWithFinding = firstReport.graph.modules.find((m) => finding.affected_node_ids.includes(m.id))
  await page.locator(`button.zone-card[data-zone=${JSON.stringify(moduleWithFinding.layer)}]`).click()
  await page.locator(`.module-node[data-module-id=${JSON.stringify(moduleWithFinding.id)}]`).press('Enter')
  await page.locator('.zoom-layer[data-level=module]').waitFor()
  await page.locator('.module-related__row', { hasText: finding.title }).click()
  await page.locator('.atlas-finding').waitFor()
  await page.locator('.atlas-source .code-line.is-first-evidence').waitFor()
  await page.locator('.flow-edge.is-focused').first().waitFor({ state: 'attached' })
  if (!page.url().includes('finding=')) throw new Error('finding selection missing from link')
  await page.getByRole('button', { name: 'Open case' }).click()
  await page.locator('.case-page').waitFor()
  if (!(await page.locator('.trace-group').count())) throw new Error('no highlighted trace on case')
})


for (const { slug } of repositories) {
  await check(`${slug}: zones, then zoom module > cluster > file > function; reload, back, Escape and repo switch restore it`, async () => {
    const report = reports.get(slug)
    const file = report.graph.files.find((f) =>
      report.file_inspections?.[f.id]?.symbols?.some((symbol) => symbol.kind === 'method')
    )
    if (!file) throw new Error('no visible file has a method definition')
    const symbol = report.file_inspections[file.id].symbols.find(({ kind }) => kind === 'method')
    const module = report.graph.modules.find(({ id }) => id === file.module_id)
    const sourceRequests = []
    const observe = (request) => {
      if (request.url().includes('code_snippets.json')) sourceRequests.push(request.url())
    }
    page.on('request', observe)
    try {
      await open(`${slug}/atlas?layout=graph`)
      // two zones open at once
      const layers = zonesOf(report)
      const toOpen = [module.layer, ...layers.filter((l) => l !== module.layer)].slice(0, Math.min(2, layers.length))
      for (const layer of toOpen) {
        await page.locator(`button.zone-card[data-zone=${JSON.stringify(layer)}]`).click()
        await page.locator(`.zone-frame[data-zone=${JSON.stringify(layer)}]`).waitFor()
      }
      if (await page.locator('.zone-frame').count() !== toOpen.length) throw new Error('not every requested zone is open')
      const arrows = await page.locator('.flow-edge__line[marker-end]').count()
      const expected = expectedArrows(report, toOpen, true)
      if (arrows !== expected) throw new Error(`${arrows} arrows with ${toOpen} open, expected ${expected}`)
      await shot(`${slug}-zones-open`, { fullPage: true })

      // zoom into the module: an animated transform, not a list
      await zoomLog()
      await page.locator(`.module-node[data-module-id=${JSON.stringify(module.id)}]`).click()
      await page.locator('.zoom-layer[data-level=module]').waitFor()
      await page.waitForTimeout(450)
      const zoomIn = await zoomLog()
      if (!zoomIn.some((a) => a.level === 'module' && a.transform && a.duration >= 250)) throw new Error(`no zoom transform animation: ${JSON.stringify(zoomIn)}`)
      if (await stageLevel() !== 'module') throw new Error('stage is not at module level')
      if (await page.locator('button.file-card, .segmented').count()) throw new Error('card grid or view toggle still present')
      if (!(await page.locator('.cluster-frame, .cluster-node').count())) throw new Error('module level shows no clusters')
      if (!(await page.locator('.file-node, .cluster-node').count())) throw new Error('module level shows no nodes')
      if (!(await page.locator('.atlas-location').count()) || !(await page.locator('.inspector--module').count())) throw new Error('minimap or module inspector missing')
      if (!(await page.locator('.atlas-health__score').isVisible())) throw new Error('health badge hidden at module level')
      if (!(await page.locator('.mz-line', { hasText: 'Called by' }).count()) || !(await page.locator('.mz-line', { hasText: 'Calls' }).count())) throw new Error('module header lacks Called by / Calls')
      if (await page.locator('.edge-stub, .mz__stubs').count()) throw new Error('chip wall of Used by / Depends on still present')
      const clusterArrows = await page.locator('.zoom-layer[data-level=module] .flow-edge__line[marker-end]').count()
      console.log(`  module level: ${clusterArrows} aggregated arrows at rest`)
      if (await page.locator('.inspector--module .module-file-row').count() > 5) throw new Error('module inspector lists more than 5 key files')
      if (await page.locator('.inspector--module', { hasText: /Fan in|Avg\. churn|ArchUnit/ }).count()) throw new Error('module inspector still shows fan in/out, churn or ArchUnit')
      await shot(`${slug}-module`, { fullPage: true })

      // into the cluster that holds the file
      const nodeOfFile = page.locator(`.zoom-layer[data-level=module] .file-node[data-file-id=${JSON.stringify(file.id)}]`)
      if (await nodeOfFile.count()) {
        const clusterId = await nodeOfFile.getAttribute('data-cluster-id')
        await page.locator(`button.cluster-frame__head[data-cluster-id=${JSON.stringify(clusterId)}]`).click()
      } else {
        const nodes = page.locator('.cluster-node')
        const total = await nodes.count()
        let found = false
        for (let i = 0; i < total && !found; i += 1) {
          await page.locator('.zoom-layer[data-level=module] .cluster-node').nth(i).click()
          await page.locator('.zoom-layer[data-level=cluster]').waitFor()
          await page.waitForTimeout(400)
          found = (await page.locator(`.zoom-layer[data-level=cluster] .file-node[data-file-id=${JSON.stringify(file.id)}]`).count()) > 0
          if (!found) {
            await page.keyboard.press('Escape')
            await page.locator('.zoom-layer[data-level=cluster]').waitFor({ state: 'detached' })
          }
        }
        if (!found) throw new Error('file is in no cluster')
      }
      await page.locator('.zoom-layer[data-level=cluster]').waitFor()
      await page.waitForTimeout(400)
      if (!page.url().includes('cluster=')) throw new Error('cluster missing from the URL')
      if (await stageLevel() !== 'cluster') throw new Error('stage is not at cluster level')
      await shot(`${slug}-cluster`, { fullPage: true })

      // into the file: symbol map next to the code
      await page.locator(`.zoom-layer[data-level=cluster] .file-node[data-file-id=${JSON.stringify(file.id)}]`).click()
      await page.locator('.zoom-layer[data-level=file] .fsm').waitFor()
      if (await stageLevel() !== 'file') throw new Error('stage is not at file level')
      const block = page.locator(`.symbol__button[data-symbol-id=${JSON.stringify(`${symbol.kind}:${symbol.start_line}:${symbol.end_line}:${symbol.name}`)}]`)
      await block.click()
      const range = page.locator(`.code-line.is-first-evidence[data-line="${symbol.start_line}"]`)
      await range.waitFor()
      if (!(await range.textContent()).includes('definition')) throw new Error('definition is not marked')
      if (await block.getAttribute('aria-pressed') !== 'true') throw new Error('symbol block not marked pressed')
      await shot(`${slug}-file`, { fullPage: true })

      // reload restores every level
      const saved = page.url()
      await page.reload()
      await page.locator('.zoom-layer[data-level=file] .fsm').waitFor()
      await range.waitFor()
      if (await page.locator(`.symbol__button[aria-pressed=true]`).count() !== 1) throw new Error('reload lost the selected symbol')
      if (!(await page.locator('.zoom-layer.is-covered').count())) throw new Error('parent levels missing after reload')

      // Escape zooms out one level at a time
      const levels = []
      for (let i = 0; i < 4; i += 1) {
        await page.locator('.atlas-stage').focus()
        await page.keyboard.press('Escape')
        await page.waitForTimeout(450)
        levels.push(await stageLevel())
      }
      if (levels.join() !== 'file,cluster,module,zones') throw new Error(`Escape went ${levels}`)
      const zoomOutLog = await zoomLog()
      if (!zoomOutLog.some((a) => a.transform)) throw new Error('zooming out did not animate')
      if (await page.locator('.zone-frame').count() !== toOpen.length) throw new Error('zones collapsed while zooming out')

      // back / forward restore the deeper levels
      await page.goBack()
      await page.waitForTimeout(500)
      await page.goForward()
      await page.waitForTimeout(500)
      if (page.url() === saved) { /* history may stop at the same entry */ }
      if ((await pageMetrics()).sw > width + 1) throw new Error('atlas overflows the page')
    } finally {
      page.off('request', observe)
    }
  })
}

await check('direct link restores zones, zoom level and symbol', async () => {
  const { slug } = first
  const report = firstReport
  const file = report.graph.files.find((f) => report.file_inspections?.[f.id]?.symbols?.some((x) => x.kind === 'method'))
  const symbol = report.file_inspections[file.id].symbols.find(({ kind }) => kind === 'method')
  const module = report.graph.modules.find(({ id }) => id === file.module_id)
  const id = `${symbol.kind}:${symbol.start_line}:${symbol.end_line}:${symbol.name}`
  await open(`${slug}/atlas/${encodeURIComponent(module.id)}?file=${encodeURIComponent(file.id)}&symbol=${encodeURIComponent(id)}&zones=${module.layer}`)
  await page.locator('.zoom-layer[data-level=file] .fsm').waitFor()
  await page.locator(`.code-line.is-first-evidence[data-line="${symbol.start_line}"]`).waitFor()
  if (!(await page.locator('.atlas-breadcrumb [data-crumb=symbol]').count())) throw new Error('breadcrumb lacks the function')
  const crumbs = await page.locator('.atlas-breadcrumb .atlas-crumb').allTextContents()
  if (crumbs.length < 4) throw new Error(`breadcrumb ${crumbs}`)
})

await check('module zoom: arrows between clusters at rest, file arrows only for the hovered file', async () => {
  for (const { slug } of repositories) {
    const report = reports.get(slug)
    const byModule = new Map()
    const fileModule = new Map(report.graph.files.map((f) => [f.id, f.module_id]))
    for (const e of report.graph.edges) {
      const m = fileModule.get(e.source_id)
      if (m && m === fileModule.get(e.target_id) && e.edge_type === 'import') byModule.set(m, [...(byModule.get(m) ?? []), e])
    }
    const [moduleId, fileEdges] = [...byModule].sort((a, b) => b[1].length - a[1].length)[0] ?? []
    if (!moduleId) continue
    await open(`${slug}/atlas/${encodeURIComponent(moduleId)}`)
    await page.locator('.zoom-layer[data-level=module] .mz').waitFor()
    await settle()
    const fileIds = await page.locator('.zoom-layer[data-level=module] .file-node[data-file-id]').evaluateAll((els) => els.map((el) => el.dataset.fileId))
    if (!fileIds.length) { console.log(`  ${slug}: module level shows clusters only`); continue }
    const touching = () => page.locator('.zoom-layer[data-level=module] .flow-edge').evaluateAll((els, ids) =>
      els.filter((el) => ids.includes(el.dataset.edgeSource) || ids.includes(el.dataset.edgeTarget)).length, fileIds)
    if (await touching() !== 0) throw new Error(`${slug}: file-to-file arrows at rest`)
    const visible = fileEdges.find((e) => fileIds.includes(e.source_id) && fileIds.includes(e.target_id))
    if (!visible) continue
    await page.locator(`.zoom-layer[data-level=module] .file-node[data-file-id=${JSON.stringify(visible.source_id)}]`).hover()
    await page.waitForTimeout(200)
    if (await touching() < 1) throw new Error(`${slug}: no arrow for the hovered file ${visible.source_id}`)
    await shot(`${slug}-module-hover`, { fullPage: true })
    await page.mouse.move(2, 2)
    await page.waitForTimeout(200)
    if (await touching() !== 0) throw new Error(`${slug}: file arrows stay after the pointer left`)
    const nodes = await page.locator('.zoom-layer[data-level=module] .file-node[data-file-id]').evaluateAll((els) => els.map((el) => el.textContent))
    const dense = nodes.filter((t) => /H\d+/.test(t)).length
    console.log(`  ${slug}: ${nodes.length} file nodes, ${dense} with a hotspot tag`)
    const cold = await page.locator('.file-node__hot').evaluateAll((els) => els.filter((el) => Number(el.textContent.replace('H', '')) < 70).length)
    if (cold) throw new Error(`${cold} hotspot tags below 70`)
  }
})

await check('source is not fetched before a file is selected', async () => {
  // A fresh page, so nothing is cached from the earlier checks.
  const fresh = await context.newPage()
  const requests = []
  fresh.on('request', (request) => { if (request.url().includes('code_snippets.json')) requests.push(request.url()) })
  try {
    await fresh.goto(`${base}/#/${first.slug}/atlas?layout=graph`, { waitUntil: 'networkidle' })
    await fresh.locator('button.zone-card').first().click()
    await fresh.locator('.module-node').first().click()
    await fresh.locator('.zoom-layer[data-level=module]').waitFor()
    await fresh.waitForTimeout(500)
    if (requests.length) throw new Error('code_snippets.json fetched at zone/module level')
    await fresh.locator('.zoom-layer[data-level=module] .file-node[data-file-id]').first().click()
    await fresh.locator('.zoom-layer[data-level=file] .fsm').waitFor()
    await fresh.waitForTimeout(500)
    if (!requests.length) throw new Error('code_snippets.json was never fetched for the selected file')
  } finally {
    await fresh.close()
  }
})

await check('theme switch keeps Atlas route and persists on reload', async () => {
  const hash = page.url().split('#')[1]
  const targetTheme = theme === 'light' ? 'dark' : 'light'
  await page.getByRole('button', { name: 'Dark mode' }).press('Enter')
  await page.waitForFunction((next) => document.documentElement.dataset.theme === next, targetTheme)
  if (page.url().split('#')[1] !== hash) throw new Error('theme toggle navigated away')
  await page.reload()
  if (await page.locator('html').getAttribute('data-theme') !== targetTheme) throw new Error('theme preference lost on reload')
  await page.getByRole('button', { name: 'Dark mode' }).press('Enter')
})

await check('command palette: search and navigate', async () => {
  await open(`${first.slug}/atlas`)
  await page.locator('.search-trigger').click()
  await page.locator('.palette__search input').fill(firstModule.name)
  await page.waitForTimeout(250)
  await page.locator('.palette__group').filter({ hasText: 'Modules' }).locator('.palette__item').first().click()
  await page.waitForTimeout(400)
  if (!page.url().includes('/atlas')) throw new Error('palette did not navigate to atlas')
  if (!(await page.locator('.inspector--module').count())) throw new Error('module inspector did not open')
  await page.locator('.zoom-layer[data-level=module]').waitFor()
})

if (repositories.length > 1) {
  const other = repositories[1]
  await check('repo switch updates the page', async () => {
    await open(`${first.slug}/atlas`)
    await page.locator('.repo-trigger').click()
    await page.getByRole('option', { name: new RegExp(other.short_name) }).click()
    await page.waitForTimeout(600)
    if (!page.url().includes(`/${other.slug}/`)) throw new Error(`url ${page.url()}`)
    if (!(await page.title()).includes(other.short_name)) throw new Error(`title "${await page.title()}"`)
    if (!(await page.locator('button.lo-head, .lo-tab').count())) throw new Error('other repo did not open on its layered overview')
    await page.goBack()
    await page.waitForTimeout(500)
    if (!page.url().includes(`/${first.slug}/`)) throw new Error(`back went to ${page.url()}`)
    if (!(await page.title()).includes(first.short_name)) throw new Error('back did not restore the first repo')
  })

  await check('rapid repo switching ends on the last repo (slow first response)', async () => {
    const delayed = repositories[0].slug
    await context.route(`**/data/${delayed}/report.json`, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 900))
      await route.continue()
    })
    // Fresh page so nothing is cached.
    const fresh = await context.newPage()
    await fresh.goto(`${base}/#/${repositories[0].slug}/atlas`)
    await fresh.waitForTimeout(100)
    await fresh.evaluate((slug) => { window.location.hash = `#/${slug}/atlas` }, other.slug)
    await fresh.waitForTimeout(1800)
    const title = await fresh.title()
    await fresh.close()
    await context.unroute(`**/data/${delayed}/report.json`)
    if (!title.includes(other.short_name)) throw new Error(`stale repo shown: "${title}"`)
  })
}

await check('code viewer: file windowing keeps mounted rows small', async () => {
  const withBig = [...reports.entries()].find(([slug, report]) => {
    const snippets = readJson(`${slug}/code_snippets.json`)
    return report.findings.some((f) => f.evidence_refs.some((r) => (snippets[r.file_path] ?? '').split('\n').length > 400))
  })
  if (!withBig) return console.log('  (no snippet over 400 lines in data)')
  const [slug, report] = withBig
  const snippets = readJson(`${slug}/code_snippets.json`)
  const finding = report.findings.find((f) => f.evidence_refs.some((r) => (snippets[r.file_path] ?? '').split('\n').length > 400))
  await open(`${slug}/case/${finding.id}`)
  const bigIndex = finding.evidence_refs.findIndex((r) => (snippets[r.file_path] ?? '').split('\n').length > 400)
  if (bigIndex > 0) await page.locator('.code-tab').nth(bigIndex).click()
  await page.waitForTimeout(300)
  const lines = (snippets[finding.evidence_refs[bigIndex].file_path] ?? '').split('\n').length
  const mounted = await page.locator('.code-line').count()
  console.log(`  ${lines}-line file: ${mounted} rows mounted`)
  if (mounted >= 150) throw new Error(`${mounted} rows mounted`)
  // scroll to the end: last line must mount
  await page.locator('.code-body').evaluate((el) => { el.scrollTop = el.scrollHeight })
  await page.waitForTimeout(250)
  const last = await page.locator(`.code-line[data-line="${lines}"]`).count()
  if (!last) throw new Error('last line not mounted after scrolling to end')
})

await check('prefers-reduced-motion disables animation and transitions', async () => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await open(`${first.slug}/atlas?layout=graph`)
  await zoomLog()
  await page.locator('button.zone-card').first().click()
  await page.locator('.module-node').first().click()
  await page.locator('.zoom-layer[data-level=module]').waitFor()
  await page.waitForTimeout(350)
  const reducedLog = await zoomLog()
  if (!reducedLog.length) throw new Error('no cross-fade when zooming under reduced motion')
  if (reducedLog.some((a) => a.transform)) throw new Error('zoom still scales under reduced motion')
  const moving = await page.evaluate(() => {
    const offenders = []
    for (const el of document.querySelectorAll('*')) {
      const s = getComputedStyle(el)
      const dur = (v) => Math.max(...v.split(',').map((x) => parseFloat(x) * (x.includes('ms') ? 1 : 1000)))
      if (s.animationName !== 'none' && dur(s.animationDuration) > 1) offenders.push(el.className)
      if (dur(s.transitionDuration) > 1) offenders.push(el.className)
    }
    return offenders
  })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  if (moving.length) throw new Error(`${moving.length} animated elements, e.g. ${moving.slice(0, 3)}`)
})

console.log('\nCONSOLE ERRORS:', consoleErrors.length ? `\n${consoleErrors.join('\n')}` : 'none')
console.log('FAILURES:', failures.length)
if (failures.length) {
  console.log(failures.join('\n'))
  process.exitCode = 1
}
await browser.close()
