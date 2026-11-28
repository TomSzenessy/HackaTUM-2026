import { describe, expect, it } from 'vitest'
import {
  basename,
  clamp,
  cn,
  compactNumber,
  dirname,
  formatDate,
  formatDelta,
  formatSigned,
  healthTone,
  pluralize,
  shortSha,
} from './format'

describe('format', () => {
  it('compacts numbers', () => {
    expect(compactNumber(950)).toBe('950')
    expect(compactNumber(1_500)).toBe('1.5k')
    expect(compactNumber(250_000)).toBe('250k')
    expect(compactNumber(2_400_000)).toBe('2.4m')
  })

  it('signs deltas and keeps zero neutral', () => {
    expect(formatSigned(2.34)).toBe('+2.3')
    expect(formatSigned(-2.34)).toBe('−2.3')
    expect(formatSigned(0)).toBe('0.0')
    expect(formatDelta(0)).toBe('→ 0.0')
    expect(formatDelta(1)).toBe('↗ +1.0')
    expect(formatDelta(-1)).toBe('↘ −1.0')
  })

  it('formats dates in UTC and tolerates bad input', () => {
    expect(formatDate('2026-11-28')).toBe('28 Nov 2026')
    expect(formatDate('')).toBe('no baseline')
  })

  it('splits paths', () => {
    expect(basename('a/b/C.java')).toBe('C.java')
    expect(dirname('a/b/C.java')).toBe('a/b')
  })

  it('small helpers', () => {
    expect(shortSha('0123456789')).toBe('0123456')
    expect(shortSha('')).toBe('—')
    expect(pluralize(1, 'node')).toBe('1 node')
    expect(pluralize(2, 'node')).toBe('2 nodes')
    expect(clamp(5, 0, 3)).toBe(3)
    expect(cn('a', false, null, 'b')).toBe('a b')
    expect(healthTone(90)).toBe('good')
    expect(healthTone(70)).toBe('watch')
    expect(healthTone(10)).toBe('risk')
  })
})
