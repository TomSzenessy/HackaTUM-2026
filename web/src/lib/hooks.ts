import { useLayoutEffect, useRef, useState } from 'react'

export interface Size {
  width: number
  height: number
}

export function useElementSize<T extends HTMLElement>(): [React.RefObject<T | null>, Size] {
  const ref = useRef<T>(null)
  const [size, setSize] = useState<Size>({ width: 0, height: 0 })

  useLayoutEffect(() => {
    const node = ref.current
    if (!node) return

    const update = () => {
      const rect = node.getBoundingClientRect()
      setSize((previous) => {
        if (previous.width === rect.width && previous.height === rect.height) return previous
        return { width: rect.width, height: rect.height }
      })
    }

    update()
    const observer = new ResizeObserver(update)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])

  return [ref, size]
}

export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia(query).matches : false
  )

  useLayoutEffect(() => {
    const media = window.matchMedia(query)
    const update = () => setMatches(media.matches)
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [query])

  return matches
}

export function useKeydown(
  handler: (event: KeyboardEvent) => void,
  deps: React.DependencyList = []
): void {
  const saved = useRef(handler)
  saved.current = handler
  useLayoutEffect(() => {
    const listener = (event: KeyboardEvent) => saved.current(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}
