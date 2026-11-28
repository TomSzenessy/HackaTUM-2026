import { chromium } from '@playwright/test'
const browser = await chromium.launch()
const base = 'http://127.0.0.1:4100'
const consoleErrors = []
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(`console: ${msg.text()}`) })
page.on('pageerror', (err) => consoleErrors.push(`pageerror: ${err.message}`))

const repos = [
  { slug: 'artemis', case: 'art-cycle-exam-assessment' },
  { slug: 'kafka', case: 'kafka-cycle-metadata-raft' },
  { slug: 'calcom', case: 'cal-hotspot-new-booking' },
]
const failures = []
async function check(name, fn) {
  try { await fn(); console.log('PASS', name) }
  catch (e) { failures.push(`${name}: ${e.message}`); console.log('FAIL', name, e.message) }
}

for (const repo of repos) {
  for (const view of ['overview', 'atlas', 'findings', 'evolution']) {
    await check(`${repo.slug}/${view}`, async () => {
      await page.goto(`${base}/#/${repo.slug}/${view}`, { waitUntil: 'networkidle' })
      await page.evaluate(() => document.fonts.ready)
      await page.waitForTimeout(450)
      const metrics = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth, h1: document.querySelectorAll('h1').length }))
      if (metrics.sw > metrics.iw + 1) throw new Error(`horizontal overflow ${metrics.sw}>${metrics.iw}`)
      if (metrics.h1 !== 1) throw new Error(`h1 count ${metrics.h1}`)
      await page.screenshot({ path: `/tmp/qa-${repo.slug}-${view}.png` })
    })
  }

  // every finding case
  const report = await page.evaluate(async (slug) => {
    const res = await fetch(`/data/${slug}/report.json`)
    return res.json()
  }, repo.slug)
  for (const finding of report.findings) {
    await check(`${repo.slug}/case/${finding.rank}`, async () => {
      await page.goto(`${base}/#/${repo.slug}/case/${finding.id}`, { waitUntil: 'networkidle' })
      await page.evaluate(() => document.fonts.ready)
      await page.waitForTimeout(250)
      const result = await page.evaluate(() => ({
        title: document.querySelector('.case-head__copy h1')?.textContent?.trim(),
        highlighted: document.querySelectorAll('.code-line.is-evidence').length,
        groups: document.querySelectorAll('.trace-group').length,
        h1Count: document.querySelectorAll('h1').length,
        sw: document.documentElement.scrollWidth,
        iw: window.innerWidth,
      }))
      if (!result.title) throw new Error('missing case title')
      if (!result.highlighted) throw new Error('no highlighted code lines')
      if (!result.groups) throw new Error('no trace groups')
      if (result.h1Count !== 1) throw new Error(`h1 count ${result.h1Count}`)
      if (result.sw > result.iw + 1) throw new Error(`horizontal overflow ${result.sw}>${result.iw}`)
    })
  }
}

// interactions
await check('repo switch', async () => {
  await page.goto(`${base}/#/artemis/overview`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(300)
  await page.locator('.repo-trigger').click()
  await page.getByRole('option', { name: /Kafka/ }).click()
  await page.waitForTimeout(500)
  const heading = await page.locator('.overview-title').innerText()
  if (!heading.includes('Scale holds')) throw new Error(`wrong repo heading: ${heading}`)
})

await check('command palette search + navigate', async () => {
  await page.goto(`${base}/#/artemis/overview`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(300)
  await page.locator('.search-trigger').click()
  await page.locator('.palette__search input').fill('assessment')
  await page.waitForTimeout(250)
  const moduleGroup = page.locator('.palette__group').filter({ hasText: 'Modules' })
  const firstModule = moduleGroup.locator('.palette__item').first()
  await firstModule.click()
  await page.waitForTimeout(400)
  if (!page.url().includes('/atlas')) throw new Error('palette did not navigate to atlas')
  if (!(await page.locator('.inspector--module').count())) throw new Error('palette module did not open inspector')
})

await check('atlas module select + files + file select', async () => {
  await page.goto(`${base}/#/artemis/atlas`, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(300)
  await page.locator('.arch-node', { hasText: 'assessment' }).click()
  await page.waitForTimeout(250)
  if (!(await page.locator('.inspector--module').count())) throw new Error('module inspector did not open')
  await page.getByRole('button', { name: 'Files', exact: true }).click()
  await page.waitForTimeout(350)
  if (!(await page.locator('.file-card').count())) throw new Error('file cards missing')
  if (!(await page.locator('.inspector--file').count())) throw new Error('file inspector not auto-selected')
  await page.locator('.file-card').nth(1).click()
  await page.waitForTimeout(250)
  const heading = await page.locator('.inspector--file h2').innerText()
  if (!heading) throw new Error('file inspector heading missing')
})

await check('map hover readout', async () => {
  await page.goto(`${base}/#/artemis/overview`, { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(300)
  await page.locator('.arch-node', { hasText: 'assessment' }).hover()
  await page.waitForTimeout(250)
  const readout = await page.locator('.arch-readout__text').innerText()
  if (!readout.includes('assessment')) throw new Error(`readout did not update: ${readout}`)
})

// mobile page overflow across key screens
const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } })
for (const route of ['overview', 'atlas', 'findings', 'evolution']) {
  await check(`mobile/${route}`, async () => {
    await mobile.goto(`${base}/#/artemis/${route}`, { waitUntil: 'networkidle' })
    await mobile.evaluate(() => document.fonts.ready)
    await mobile.waitForTimeout(350)
    const m = await mobile.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }))
    if (m.sw > m.iw + 1) throw new Error(`horizontal overflow ${m.sw}>${m.iw}`)
  })
}

console.log('\nERRORS:', consoleErrors.length ? consoleErrors.join('\n') : 'none')
console.log('FAILURES:', failures.length)
if (failures.length) { console.log(failures.join('\n')); process.exitCode = 1 }
await browser.close()
