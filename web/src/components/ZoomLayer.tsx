import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from '../lib/format'

const DURATION = 300
const REDUCED_DURATION = 160

function reducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** The node in the layer underneath that this layer grows out of (matched by data-zoom-key). */
function findOrigin(stage: HTMLElement, key: string | undefined): DOMRect | null {
  if (!key) return null
  // Deeper levels come later in the DOM; the same node can also sit in a covered level below.
  const matches = [...stage.querySelectorAll<HTMLElement>('[data-zoom-key]')].filter((node) => node.dataset.zoomKey === key)
  const rect = matches[matches.length - 1]?.getBoundingClientRect()
  return rect && rect.width > 0 && rect.height > 0 ? rect : null
}

/** Keyframes that map the full layer onto the origin node (and back). */
function zoomFrames(el: HTMLElement, originKey: string | undefined, direction: 'in' | 'out'): Keyframe[] {
  const layer = el.getBoundingClientRect()
  const stage = el.parentElement
  const origin = stage && !reducedMotion() ? findOrigin(stage, originKey) : null
  const fade = direction === 'in'
    ? [{ opacity: 0 }, { opacity: 0, offset: 0.35 }, { opacity: 1 }]
    : [{ opacity: 1 }, { opacity: 0, offset: 0.65 }, { opacity: 0 }]
  if (reducedMotion()) return direction === 'in' ? [{ opacity: 0 }, { opacity: 1 }] : [{ opacity: 1 }, { opacity: 0 }]
  let from: string
  if (origin && layer.width > 0 && layer.height > 0) {
    const dx = origin.left - layer.left
    const dy = origin.top - layer.top
    from = `translate(${dx}px, ${dy}px) scale(${origin.width / layer.width}, ${origin.height / layer.height})`
  } else {
    // No node to grow from (direct link, or the node is off screen): scale up from the middle.
    const dx = layer.width * 0.04
    const dy = layer.height * 0.04
    from = `translate(${dx}px, ${dy}px) scale(0.92)`
  }
  return fade.map((frame, index) => ({
    ...frame,
    transform: (direction === 'in' ? index === fade.length - 1 : index === 0) ? 'none' : from,
  }))
}

interface ZoomLayerProps {
  show: boolean
  /** `data-zoom-key` of the node this level grows out of. */
  originKey?: string
  /** A deeper level is open on top: this one stays visible but faint. */
  covered: boolean
  level: string
  label: string
  children: ReactNode
}

/**
 * One level of the Atlas drill-down. It grows out of the clicked node (CSS transform, 300 ms)
 * and shrinks back into it when closed; under `prefers-reduced-motion` it cross-fades.
 * The previous content stays mounted while the level leaves.
 */
export function ZoomLayer({ show, originKey, covered, level, label, children }: ZoomLayerProps) {
  const ref = useRef<HTMLDivElement>(null)
  const snapshot = useRef<ReactNode>(children)
  const animation = useRef<Animation | null>(null)
  const [present, setPresent] = useState(show)
  const [leaving, setLeaving] = useState(false)
  const [entering, setEntering] = useState(false)
  const mounted = useRef(false)
  if (show) snapshot.current = children

  useLayoutEffect(() => {
    const first = !mounted.current
    mounted.current = true
    if (!show) return
    setLeaving(false)
    // A level that is already open on first render (reload, direct link) does not animate.
    if (!present && !first) setEntering(true)
    setPresent(true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [show])

  // Enter: wait one frame so the level has measured itself, then grow it out of its node.
  useLayoutEffect(() => {
    if (!entering) return
    const frame = requestAnimationFrame(() => {
      const el = ref.current
      if (el) {
        animation.current?.cancel()
        animation.current = el.animate(zoomFrames(el, originKey, 'in'), {
          duration: reducedMotion() ? REDUCED_DURATION : DURATION,
          easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
        })
      }
      setEntering(false)
    })
    return () => cancelAnimationFrame(frame)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entering])

  // Leave: play the zoom backwards, then unmount.
  useLayoutEffect(() => {
    if (show) return
    const el = ref.current
    if (!present || !el) return
    setLeaving(true)
    animation.current?.cancel()
    const out = el.animate(zoomFrames(el, originKey, 'out'), {
      duration: reducedMotion() ? REDUCED_DURATION : DURATION,
      easing: 'cubic-bezier(0.65, 0, 0.35, 1)',
      fill: 'forwards',
    })
    animation.current = out
    let alive = true
    out.finished.then(
      () => {
        if (!alive) return
        setPresent(false)
        setLeaving(false)
      },
      () => undefined,
    )
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [show])

  if (!present) return null
  return (
    <div
      ref={ref}
      className={cn('zoom-layer', covered && 'is-covered', leaving && 'is-leaving', entering && 'is-entering')}
      data-level={level}
      role="region"
      aria-label={label}
      inert={covered || leaving}
      onKeyDown={arrowNavigation}
    >
      {show ? children : snapshot.current}
    </div>
  )
}

/** Arrow keys move focus to the nearest node in that direction on the current level. */
export function arrowNavigation(event: KeyboardEvent<HTMLElement>) {
  const keys: Record<string, [number, number]> = {
    ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
  }
  const direction = keys[event.key]
  const current = event.target as HTMLElement
  if (!direction || !current.matches?.('[data-nav]')) return
  const from = center(current)
  let best: { node: HTMLElement; score: number } | null = null
  for (const node of event.currentTarget.querySelectorAll<HTMLElement>('[data-nav]')) {
    if (node === current) continue
    const rect = node.getBoundingClientRect()
    if (!rect.width) continue
    const at = center(node)
    const along = (at.x - from.x) * direction[0] + (at.y - from.y) * direction[1]
    const sideways = Math.abs((at.x - from.x) * direction[1]) + Math.abs((at.y - from.y) * direction[0])
    if (along <= 1) continue
    const score = along + sideways * 2.2
    if (!best || score < best.score) best = { node, score }
  }
  if (best) {
    event.preventDefault()
    best.node.focus()
  }
}

function center(el: HTMLElement) {
  const rect = el.getBoundingClientRect()
  return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 }
}
