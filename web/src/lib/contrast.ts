/** WCAG 2.x contrast helpers, used by the design-token test. */

export function parseColor(value: string): [number, number, number, number] {
  const hex = value.trim().replace(/^#/, '')
  if (/^[0-9a-f]{6}$/i.test(hex)) {
    return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16)).concat(1) as [
      number,
      number,
      number,
      number,
    ]
  }
  const rgba = /^rgba?\(([^)]+)\)$/.exec(value.trim())
  if (rgba) {
    const [r, g, b, a = '1'] = rgba[1].split(',').map((part) => part.trim())
    return [Number(r), Number(g), Number(b), Number(a)]
  }
  throw new Error(`Unsupported color: ${value}`)
}

/** Composite a (possibly translucent) foreground over an opaque background. */
export function over(foreground: string, background: string): [number, number, number] {
  const [fr, fg, fb, alpha] = parseColor(foreground)
  const [br, bg, bb] = parseColor(background)
  return [fr * alpha + br * (1 - alpha), fg * alpha + bg * (1 - alpha), fb * alpha + bb * (1 - alpha)]
}

function luminance([r, g, b]: [number, number, number]): number {
  const channel = (value: number) => {
    const c = value / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

export function contrastRatio(foreground: string, background: string): number {
  const a = luminance(over(foreground, background))
  const b = luminance(parseColor(background).slice(0, 3) as [number, number, number])
  const [hi, lo] = a > b ? [a, b] : [b, a]
  return (hi + 0.05) / (lo + 0.05)
}
