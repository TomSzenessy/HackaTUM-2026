import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
// Read the stylesheet from disk: Vitest's CSS pipeline empties `?raw` CSS imports.
const css: string = readFileSync(new URL('../styles.css', import.meta.url), 'utf8')
import { contrastRatio } from './contrast'

function token(name: string): string {
  const match = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`).exec(css)
  if (!match) throw new Error(`Token --${name} not found`)
  return match[1]
}

function rule(selector: string, property: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const blocks = [...css.matchAll(new RegExp(`${escaped}\\s*\\{([^}]*)\\}`, 'g'))]
  for (const block of blocks.reverse()) {
    const match = new RegExp(`${property}:\\s*([^;]+);`).exec(block[1])
    if (match) return match[1].trim()
  }
  throw new Error(`${selector} { ${property} } not found`)
}

const AA = 4.5

describe('text tokens on paper surfaces (WCAG AA 4.5:1)', () => {
  const surfaces = ['paper', 'paper-raised', 'paper-soft', 'paper-deep']
  const texts = ['ink', 'ink-soft', 'muted', 'muted-2', 'faint', 'accent-deep', 'moss', 'blue', 'amber']

  for (const text of texts) {
    for (const surface of surfaces) {
      it(`--${text} on --${surface}`, () => {
        expect(contrastRatio(token(text), token(surface))).toBeGreaterThanOrEqual(AA)
      })
    }
  }

  it('--accent-deep on accent washes', () => {
    expect(contrastRatio(token('accent-deep'), token('accent-wash'))).toBeGreaterThanOrEqual(AA)
    expect(contrastRatio(token('accent-deep'), token('accent-soft'))).toBeGreaterThanOrEqual(AA)
  })
})

describe('code viewer on --code-bg', () => {
  const background = token('code-bg')
  for (const kind of [
    'comment',
    'string',
    'regex',
    'keyword',
    'annotation',
    'number',
    'type',
    'function',
    'punctuation',
  ]) {
    it(`.token--${kind}`, () => {
      expect(contrastRatio(rule(`.token--${kind}`, 'color'), background)).toBeGreaterThanOrEqual(AA)
    })
  }

  it('line numbers', () => {
    // 0.2 alpha numbers are decorative-only in the original; the evidence rows
    // and the default rows both have to stay readable.
    expect(contrastRatio(rule('.code-line__number', 'color'), background)).toBeGreaterThanOrEqual(AA)
    expect(
      contrastRatio(rule('.code-line.is-evidence .code-line__number', 'color'), background)
    ).toBeGreaterThanOrEqual(AA)
  })
})
