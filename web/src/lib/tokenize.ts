export type TokenKind =
  | 'comment'
  | 'string'
  | 'regex'
  | 'keyword'
  | 'annotation'
  | 'number'
  | 'type'
  | 'function'
  | 'plain'
  | 'punctuation'

export interface Token {
  value: string
  kind: TokenKind
}

const keywordSet = new Set(
  `abstract as assert async await break case catch class const constructor continue declare def default delete do else enum export extends final finally for from function goto if implements import in instanceof interface is lambda let match namespace new of package private protected public readonly record return sealed static struct super switch synchronized this throw throws trait try type typeof val var void volatile while with yield true false null undefined override`.split(
    /\s+/
  )
)

/** Keywords after which a `/` starts a regular expression rather than a division. */
const regexAfterKeyword = new Set(
  'return typeof case in of delete void throw new else do yield await instanceof'.split(' ')
)

const numberPattern =
  /(?:0[xX][0-9a-fA-F_]+[lLn]?|0[bB][01_]+[lLn]?|(?:\d[\d_]*)?\.?\d[\d_]*(?:[eE][+-]?\d+)?[lLfFdDn]?)/y
const identPattern = /[A-Za-z_$][\w$]*/y
const spacePattern = /[ \t\r]+/y

function matchAt(pattern: RegExp, code: string, index: number): string | null {
  pattern.lastIndex = index
  const match = pattern.exec(code)
  return match ? match[0] : null
}

function isIdentStart(ch: string): boolean {
  return /[A-Za-z_$]/.test(ch)
}

/** Length of a regex literal starting at `start` (which holds `/`), or 0 when it is not one. */
function regexLength(code: string, start: number): number {
  let i = start + 1
  let inClass = false
  while (i < code.length) {
    const ch = code[i]
    if (ch === '\n') return 0
    if (ch === '\\') {
      i += 2
      continue
    }
    if (ch === '[') inClass = true
    else if (ch === ']') inClass = false
    else if (ch === '/' && !inClass) {
      i += 1
      while (i < code.length && /[a-z]/.test(code[i])) i += 1
      return i - start
    }
    i += 1
  }
  return 0
}

/**
 * Stateful scanner over the whole file, so block comments, template strings and
 * text blocks that span lines keep their colour. Returns one token array per line.
 */
export function tokenizeFile(code: string): Token[][] {
  const lines: Token[][] = [[]]
  let lastKind: TokenKind = 'punctuation'
  let lastValue = ''

  const push = (value: string, kind: TokenKind) => {
    const parts = value.split('\n')
    parts.forEach((part, index) => {
      if (index > 0) lines.push([])
      if (part) lines[lines.length - 1].push({ value: part, kind })
    })
    if (kind !== 'plain' || value.trim()) {
      lastKind = kind
      lastValue = value
    }
  }

  const regexAllowed = () => {
    if (lastKind === 'keyword') return regexAfterKeyword.has(lastValue)
    if (lastKind === 'punctuation') return !/[)\]}]$/.test(lastValue)
    return false
  }

  let i = 0
  while (i < code.length) {
    const ch = code[i]

    if (ch === '\n') {
      lines.push([])
      i += 1
      continue
    }

    if (/[ \t\r]/.test(ch)) {
      const space = matchAt(spacePattern, code, i)!
      push(space, 'plain')
      i += space.length
      continue
    }

    if (code.startsWith('//', i) || (i === 0 && code.startsWith('#!'))) {
      const end = code.indexOf('\n', i)
      const stop = end === -1 ? code.length : end
      push(code.slice(i, stop), 'comment')
      i = stop
      continue
    }

    if (code.startsWith('/*', i)) {
      const end = code.indexOf('*/', i + 2)
      const stop = end === -1 ? code.length : end + 2
      push(code.slice(i, stop), 'comment')
      i = stop
      continue
    }

    if (code.startsWith('"""', i)) {
      const end = code.indexOf('"""', i + 3)
      const stop = end === -1 ? code.length : end + 3
      push(code.slice(i, stop), 'string')
      i = stop
      continue
    }

    if (ch === '`') {
      let j = i + 1
      while (j < code.length && code[j] !== '`') j += code[j] === '\\' ? 2 : 1
      const stop = Math.min(j + 1, code.length)
      push(code.slice(i, stop), 'string')
      i = stop
      continue
    }

    if (ch === '"' || ch === "'") {
      let j = i + 1
      while (j < code.length && code[j] !== ch && code[j] !== '\n') j += code[j] === '\\' ? 2 : 1
      const stop = code[j] === ch ? j + 1 : Math.min(j, code.length)
      push(code.slice(i, stop), 'string')
      i = stop
      continue
    }

    if (ch === '/' && regexAllowed()) {
      const length = regexLength(code, i)
      if (length > 0) {
        push(code.slice(i, i + length), 'regex')
        i += length
        continue
      }
    }

    if (ch === '@' && isIdentStart(code[i + 1] ?? '')) {
      const name = matchAt(identPattern, code, i + 1)!
      push(`@${name}`, 'annotation')
      i += name.length + 1
      continue
    }

    if (/\d/.test(ch) || (ch === '.' && /\d/.test(code[i + 1] ?? ''))) {
      const match = matchAt(numberPattern, code, i)
      if (match) {
        push(match, 'number')
        i += match.length
        continue
      }
    }

    if (isIdentStart(ch)) {
      const name = matchAt(identPattern, code, i)!
      const after = code.slice(i + name.length, i + name.length + 40)
      let kind: TokenKind = 'plain'
      if (keywordSet.has(name)) kind = 'keyword'
      else if (/^[A-Z]/.test(name)) kind = 'type'
      else if (/^\s*\(/.test(after)) kind = 'function'
      push(name, kind)
      i += name.length
      continue
    }

    push(ch, 'punctuation')
    i += 1
  }

  return lines
}
