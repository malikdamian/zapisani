import { useCallback, useState } from 'react'

// Below this the grid would show only two or three hours: a very low window scrolls instead.
const MIN_HEIGHT = 360

/** The room from an element's top down to the bottom padding of the page. */
export function fillHeight(windowHeight: number, top: number, bottomPadding: number): number {
  return Math.max(MIN_HEIGHT, Math.floor(windowHeight - top - bottomPadding))
}

/**
 * A height that ends an element at the bottom of the window, so the page does not scroll (UX-1).
 * It is measured, because the rows above may wrap on a narrow window.
 */
export function useFillHeight() {
  const [height, setHeight] = useState<number>()
  const ref = useCallback((element: HTMLElement | null) => {
    if (!element) return
    const page = element.closest('main')
    const measure = () => {
      const padding = page ? parseFloat(getComputedStyle(page).paddingBottom) : 0
      const top = element.getBoundingClientRect().top + window.scrollY
      setHeight(fillHeight(window.innerHeight, top, padding || 0))
    }
    measure()
    // The parent changes size when a row above it wraps or the menu is hidden.
    const observer = new ResizeObserver(measure)
    if (element.parentElement) observer.observe(element.parentElement)
    window.addEventListener('resize', measure)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [])
  return { ref, height }
}
