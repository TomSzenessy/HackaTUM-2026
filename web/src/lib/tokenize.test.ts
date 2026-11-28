import { describe, expect, it } from 'vitest'
import { tokenizeFile, type Token } from './tokenize'

const flat = (code: string): Token[] => tokenizeFile(code).flat()
const kindOf = (code: string, value: string) => flat(code).find((token) => token.value === value)?.kind

describe('tokenizeFile', () => {
  it('keeps /** Javadoc */ blocks as comments across lines', () => {
    const lines = tokenizeFile('/**\n * @param Foo the foo\n */\nint x;')
    expect(lines).toHaveLength(4)
    for (const line of lines.slice(0, 3)) {
      expect(line.every((token) => token.kind === 'comment')).toBe(true)
    }
    expect(lines[3].some((token) => token.kind === 'comment')).toBe(false)
  })

  it('reads a regex literal containing // as one token, not a comment', () => {
    const tokens = flat('const re = /\\/\\/test/g; // trailing')
    const regex = tokens.find((token) => token.kind === 'regex')
    expect(regex?.value).toBe('/\\/\\/test/g')
    expect(tokens.at(-1)).toEqual({ value: '// trailing', kind: 'comment' })
  })

  it('treats / after an operand as division', () => {
    const tokens = flat('const half = total / 2 / count')
    expect(tokens.some((token) => token.kind === 'regex')).toBe(false)
  })

  it('keeps multi-line template strings and text blocks as strings', () => {
    const template = tokenizeFile('const s = `a\nb ${c}\nd`;\nnext')
    expect(template[1].every((token) => token.kind === 'string')).toBe(true)
    expect(template[2][0].kind).toBe('string')
    expect(template[3][0]).toEqual({ value: 'next', kind: 'plain' })

    const block = tokenizeFile('String t = """\n  hello // not a comment\n  """;')
    expect(block[1].every((token) => token.kind === 'string')).toBe(true)
  })

  it('recognises underscore, hex, float and suffixed numbers', () => {
    expect(kindOf('x = 1_000_000;', '1_000_000')).toBe('number')
    expect(kindOf('x = 0xFF;', '0xFF')).toBe('number')
    expect(kindOf('x = 3.14f;', '3.14f')).toBe('number')
    expect(kindOf('x = 10L;', '10L')).toBe('number')
  })

  it('marks try, catch, readonly, type and as as keywords', () => {
    for (const word of ['try', 'catch', 'finally', 'readonly', 'type', 'abstract', 'override', 'as']) {
      expect(kindOf(`${word} value`, word)).toBe('keyword')
    }
  })

  it('colours annotations, types and calls', () => {
    expect(kindOf('@Transactional\nclass Foo {}', '@Transactional')).toBe('annotation')
    expect(kindOf('Foo bar = run(1);', 'Foo')).toBe('type')
    expect(kindOf('Foo bar = run(1);', 'run')).toBe('function')
  })

  it('is lossless: joined tokens reproduce every line', () => {
    const code = 'a /* b\n c */ d // e\n`x\ny` /re/ "s" \'t\'\n'
    const lines = tokenizeFile(code)
    expect(lines.map((line) => line.map((token) => token.value).join(''))).toEqual(
      code.replace(/\r/g, '').split('\n')
    )
  })

  it('handles an empty file as a single empty line', () => {
    expect(tokenizeFile('')).toEqual([[]])
  })

  it('stays fast on a large file', () => {
    const code = 'int value = compute(a, b); // note\n'.repeat(20_000)
    const started = performance.now()
    expect(tokenizeFile(code)).toHaveLength(20_001)
    expect(performance.now() - started).toBeLessThan(2_000)
  })
})
