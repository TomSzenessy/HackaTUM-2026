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
const context = await browser.newContext({ viewport: { width, height } })
// every page reports console errors and uncaught exceptions; any of them fails the run (#74)
const watch = (target) => {
  target.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(`console: ${msg.text()}`)
  })
  target.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`))
  return target
}
const page = watch(await context.newPage())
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

// ---- every repository: each view, then every finding's case file -----------------------
for (const repo of repositories) {
  const report = reports.get(repo.slug)
  for (const view of ['overview', 'atlas', 'findings', 'evolution']) {
    await check(`${repo.slug}/${view}`, async () => {
      await open(`${repo.slug}/${view}`)
      const metrics = await pageMetrics()
      if (metrics.sw > metrics.iw + 1) throw new Error(`horizontal overflow ${metrics.sw}>${metrics.iw}`)
      if (metrics.h1 !== 1) throw new Error(`h1 count ${metrics.h1}`)
      await page.screenshot({ path: join(outDir, `${width}-${repo.slug}-${view}.png`) })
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

await check('toggle controls expose aria-pressed', async () => {
  await open(`${first.slug}/atlas`)
  const state = await page.evaluate(() =>
    [...document.querySelectorAll('.segmented button')].map((b) => b.getAttribute('aria-pressed'))
  )
  if (!state.length || state.some((value) => value === null)) throw new Error(`aria-pressed missing: ${state}`)
})

await check('atlas: finding link opens its case with highlighted nodes', async () => {
  await open(`${first.slug}/atlas`)
  const owner = firstReport.findings.find((f) => f.affected_node_ids.includes(firstModule.id)) ?? null
  const moduleWithFinding = owner
    ? firstModule
    : firstReport.graph.modules.find((m) => firstReport.findings.some((f) => f.affected_node_ids.includes(m.id)))
  if (!moduleWithFinding) return
  await page.locator('.arch-node', { hasText: moduleWithFinding.name }).first().click()
  await page.waitForTimeout(250)
  await page.locator('.module-related__row').first().click()
  await page.waitForTimeout(400)
  if (!page.url().includes('/case/')) throw new Error(`did not navigate to a case: ${page.url()}`)
  if (!(await page.locator('.trace-group').count())) throw new Error('no highlighted trace on case')
})

await check('command palette: search and navigate', async () => {
  await open(`${first.slug}/overview`)
  await page.locator('.search-trigger').click()
  await page.locator('.palette__search input').fill(firstModule.name)
  await page.waitForTimeout(250)
  await page.locator('.palette__group').filter({ hasText: 'Modules' }).locator('.palette__item').first().click()
  await page.waitForTimeout(400)
  if (!page.url().includes('/atlas')) throw new Error('palette did not navigate to atlas')
  if (!(await page.locator('.inspector--module').count())) throw new Error('module inspector did not open')
})

if (repositories.length > 1) {
  const other = repositories[1]
  await check('repo switch updates the page', async () => {
    await open(`${first.slug}/overview`)
    await page.locator('.repo-trigger').click()
    await page.getByRole('option', { name: new RegExp(other.short_name) }).click()
    await page.waitForTimeout(600)
    if (!page.url().includes(`/${other.slug}/`)) throw new Error(`url ${page.url()}`)
    if (!(await page.title()).includes(other.short_name)) throw new Error(`title "${await page.title()}"`)
  })

  await check('rapid repo switching ends on the last repo (slow first response)', async () => {
    const delayed = repositories[0].slug
    await context.route(`**/data/${delayed}/report.json`, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 900))
      await route.continue()
    })
    // Fresh page so nothing is cached.
    const fresh = watch(await context.newPage())
    await fresh.goto(`${base}/#/${repositories[0].slug}/overview`)
    await fresh.waitForTimeout(100)
    await fresh.evaluate((slug) => { window.location.hash = `#/${slug}/overview` }, other.slug)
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
  await open(`${first.slug}/overview`)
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
if (failures.length) console.log(failures.join('\n'))
if (failures.length || consoleErrors.length) process.exitCode = 1
await browser.close()
