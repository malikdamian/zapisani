type Viewport = Pick<VisualViewport, 'height' | 'scale'>

/** How much of the page the on-screen keyboard covers, in px; zooming in is not a keyboard. */
export function keyboardHeight(pageHeight: number, viewport: Viewport): number {
  const covered = pageHeight - viewport.height * viewport.scale
  // Browser bars that slide in and out take less.
  return covered > 120 ? Math.round(covered) : 0
}

/** Keeps `--keyboard-height` up to date. iPhones lay the keyboard over the page instead of making
 * the page shorter, so CSS alone cannot tell; elsewhere it stays 0 (see the viewport meta tag). */
export function watchKeyboard(): void {
  const viewport = window.visualViewport
  if (!viewport) return
  const root = document.documentElement
  viewport.addEventListener('resize', () => {
    root.style.setProperty('--keyboard-height', `${keyboardHeight(root.clientHeight, viewport)}px`)
  })
}
