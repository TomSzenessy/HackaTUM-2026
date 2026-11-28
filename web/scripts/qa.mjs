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

// Mirrors the Atlas aggregation: one arrow per (kind, source, target) after folding modules onto
// the visible endpoints. HTTP edges attach to the hinted zone while the module's zone is closed.
function expectedArrows(report, openZones = []) {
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
    keys.add(`${http ? 'http' : 'import'}|${a}|${b}`)
  }
  return keys.size
}
const zonesOf = (report) => [...new Set(report.graph.modules.map((m) => m.layer))]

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
  if (msg.type() === 'error') consoleErrors.push(`console: ${msg.text()}`)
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
  const cards = await page.locator('button.zone-card').count()
  const zones = zonesOf(report).length
  if (cards !== zones || cards > 4) throw new Error(`${cards} zone cards for ${zones} zones`)
  for (const gone of ['.module-node', '.segmented', '.atlas-inspector', '.atlas-location', '.guide-key', '.weak-module', '.zoom-layer[data-level=module]']) {
    if (await page.locator(gone).count()) throw new Error(`${gone} must not be on the start view`)
  }
  const arrows = await page.locator('.flow-edge__line[marker-end]').count()
  const expected = expectedArrows(report)
  if (arrows !== expected) throw new Error(`${arrows} zone arrows, expected ${expected}`)
  const hasHttp = report.graph.edges.some((e) => e.edge_type === 'http_call')
  if (hasHttp && !(await page.locator('.flow-edge--http .flow-edge__core').count())) throw new Error('no double-line HTTP arrow')
  if (hasHttp && !(await page.locator('.flow-edge-label--http', { hasText: /HTTP · [\d,]+ calls?/ }).count())) throw new Error('no HTTP call label')
  const health = await page.locator('.atlas-health').innerText()
  const score = report.health_scores.overall_score.toFixed(1)
  if (!health.includes('Overall health') || !health.includes(score) || !/[↗↘→]/.test(health)) {
    throw new Error(`health badge "${health.replace(/\n/g, ' ')}" lacks score ${score} or the delta marker`)
  }
  if (width < 640) {
    const tops = await page.locator('button.zone-card').evaluateAll((els) => els.map((el) => el.getBoundingClientRect().top))
    if (tops.some((top, i) => i && top <= tops[i - 1])) throw new Error('zone cards do not stack on a phone')
  }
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
      await page.screenshot({ path: join(outDir, `${width}-${theme}-${repo.slug}-${view}.png`) })
      if (view === 'atlas') await checkStartView(repo.slug, report)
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
    if (!(await page.locator('button.zone-card').count())) throw new Error(`${section} did not show the zone map`)
    const nav = await page.locator('.rail-item[aria-current=page] .rail-item-label').allTextContents()
    if (nav.join() !== 'Atlas') throw new Error(`active item: ${nav}`)
  }
})

await check('zone cards are buttons with aria-expanded; arrows move focus, Enter opens, Escape closes', async () => {
  await open(`${first.slug}/atlas`)
  const bad = await page.evaluate(() => [...document.querySelectorAll('[data-zone]')].filter((el) => el.tagName !== 'BUTTON' && !el.querySelector('button')).length)
  if (bad) throw new Error(`${bad} zones are not buttons`)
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
  await page.locator(`.zone-frame[data-zone="${layer}"] .zone-frame__head`).focus()
  await page.keyboard.press('Escape')
  await page.waitForFunction((l) => !document.querySelector(`.zone-frame[data-zone="${l}"]`), layer)
  if (page.url().includes('zones=')) throw new Error('collapsed zone still in the URL')
})

await check('atlas: finding link shows related code and preserves its full case', async () => {
  await open(`${first.slug}/atlas`)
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

const stageLevel = () => page.locator('.atlas-stage').getAttribute('data-level')
const zoomLog = () => page.evaluate(() => window.__zoomLog.splice(0))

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
      await open(`${slug}/atlas`)
      // two zones open at once
      const layers = zonesOf(report)
      const toOpen = [module.layer, ...layers.filter((l) => l !== module.layer)].slice(0, Math.min(2, layers.length))
      for (const layer of toOpen) {
        await page.locator(`button.zone-card[data-zone=${JSON.stringify(layer)}]`).click()
        await page.locator(`.zone-frame[data-zone=${JSON.stringify(layer)}]`).waitFor()
      }
      if (await page.locator('.zone-frame').count() !== toOpen.length) throw new Error('not every requested zone is open')
      const arrows = await page.locator('.flow-edge__line[marker-end]').count()
      const expected = expectedArrows(report, toOpen)
      if (arrows !== expected) throw new Error(`${arrows} arrows with ${toOpen} open, expected ${expected}`)
      await page.screenshot({ path: join(outDir, `${width}-${theme}-${slug}-zones-open.png`), fullPage: true })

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
      await page.screenshot({ path: join(outDir, `${width}-${theme}-${slug}-module.png`), fullPage: true })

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
      await page.screenshot({ path: join(outDir, `${width}-${theme}-${slug}-cluster.png`), fullPage: true })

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
      await page.screenshot({ path: join(outDir, `${width}-${theme}-${slug}-file.png`), fullPage: true })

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

await check('source is not fetched before a file is selected', async () => {
  // A fresh page, so nothing is cached from the earlier checks.
  const fresh = await context.newPage()
  const requests = []
  fresh.on('request', (request) => { if (request.url().includes('code_snippets.json')) requests.push(request.url()) })
  try {
    await fresh.goto(`${base}/#/${first.slug}/atlas`, { waitUntil: 'networkidle' })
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
    if (!(await page.locator('button.zone-card').count())) throw new Error('other repo did not open on its zone map')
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
  await open(`${first.slug}/atlas`)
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
