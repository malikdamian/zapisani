import { type PointerEvent, useEffect, useEffectEvent, useRef, useState } from 'react'

import { type Area, areaCells, type Cell, cellKey, withCells } from './schedule'

// The grid scrolls sideways while the pointer is this close to its edge.
const EDGE = 32
const SCROLL_STEP = 10

type Drag = Area & { add: boolean }
type Point = { x: number; y: number }

type Options = {
  /** The rows and columns in the order they are shown. */
  people: readonly number[]
  dates: readonly string[]
  canSelect: (cell: Cell) => boolean
  /** The width of the names, which cover the left side of the scrolled days. */
  stickyWidth: number
}

/** Selecting days of the grid with clicks, Shift and dragging. A finger scrolls the grid, so on a
 * touch screen a tap selects one day. */
export function useGridSelection({ people, dates, canSelect, stickyWidth }: Options) {
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const [drag, setDrag] = useState<Drag | null>(null)
  const table = useRef<HTMLTableElement>(null)
  const pointer = useRef<Point>({ x: 0, y: 0 })
  const lastClicked = useRef<Cell | null>(null)
  // The mouse selects when it is released; the click that follows must not do it again.
  const ignoreClick = useRef(false)

  const cellsOf = (area: Area) => areaCells(area, people, dates, canSelect)
  const shown = drag ? withCells(selected, cellsOf(drag), drag.add) : selected
  const isDragging = drag !== null

  const toggle = (keys: string[], value: boolean) =>
    setSelected((current) => withCells(current, keys, value))
  const clear = () => {
    setDrag(null)
    setSelected(new Set())
  }

  const onPointerDown = (event: PointerEvent, cell: Cell) => {
    if (event.pointerType === 'touch' || event.button !== 0) return
    ignoreClick.current = true
    pointer.current = { x: event.clientX, y: event.clientY }
    const from = event.shiftKey ? lastClicked.current : null
    if (from) {
      setDrag({ from, to: cell, add: true })
    } else {
      lastClicked.current = cell
      setDrag({ from: cell, to: cell, add: !selected.has(cellKey(cell.person, cell.date)) })
    }
  }
  /** From the keyboard, a screen reader or a tap. */
  const onClick = (cell: Cell, withShift: boolean) => {
    if (ignoreClick.current) return
    const from = withShift ? lastClicked.current : null
    if (from) {
      toggle(cellsOf({ from, to: cell }), true)
    } else {
      const key = cellKey(cell.person, cell.date)
      lastClicked.current = cell
      toggle([key], !selected.has(key))
    }
  }

  /** Moves the end of the drag to the cell under the pointer; next to the grid, the last one. */
  const follow = useEffectEvent(() => {
    const view = scrollView(table.current)
    if (!view || !drag) return
    const { left, right } = view.getBoundingClientRect()
    const x = Math.min(Math.max(pointer.current.x, left + stickyWidth + 2), right - 2)
    const under = document.elementFromPoint(x, pointer.current.y)
    const { person, date } = under?.closest<HTMLElement>('[data-date]')?.dataset ?? {}
    if (!person || !date) return
    if (Number(person) !== drag.to.person || date !== drag.to.date) {
      setDrag({ ...drag, to: { person: Number(person), date } })
    }
  })
  const scrollAtEdge = useEffectEvent(() => {
    const view = scrollView(table.current)
    if (!view) return
    const { left, right } = view.getBoundingClientRect()
    const { x } = pointer.current
    const before = view.scrollLeft
    if (x > right - EDGE) view.scrollLeft += SCROLL_STEP
    else if (x < left + stickyWidth + EDGE) view.scrollLeft -= SCROLL_STEP
    if (view.scrollLeft !== before) follow()
  })
  const finish = useEffectEvent(() => {
    if (drag) toggle(cellsOf(drag), drag.add)
    setDrag(null)
  })
  const onEscape = useEffectEvent((event: KeyboardEvent) => {
    // Esc in an open dialog only closes the dialog.
    if (event.key === 'Escape' && !document.querySelector('[aria-modal="true"]')) clear()
  })

  useEffect(() => {
    if (!isDragging) return
    const allowClicks = () => {
      // After the click that the browser sends right after the release.
      setTimeout(() => {
        ignoreClick.current = false
      })
    }
    const move = (event: globalThis.PointerEvent) => {
      pointer.current = { x: event.clientX, y: event.clientY }
      // The button was released where the page could not see it.
      if (event.buttons === 0) finish()
      else follow()
    }
    const cancel = () => setDrag(null)
    let frame = requestAnimationFrame(function step() {
      scrollAtEdge()
      frame = requestAnimationFrame(step)
    })
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', cancel)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', cancel)
      allowClicks()
    }
  }, [isDragging])

  const hasSelection = selected.size > 0 || isDragging
  useEffect(() => {
    if (!hasSelection) return
    const listener = (event: KeyboardEvent) => onEscape(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [hasSelection])

  return {
    table,
    /** With the days of the drag that is going on. */
    shown,
    /** Without them: the bar with the hours appears after the release. */
    selected,
    isDragging,
    toggle,
    clear,
    onPointerDown,
    onClick,
  }
}

/** The element that scrolls the table sideways. */
function scrollView(table: HTMLElement | null): HTMLElement | null {
  let element = table?.parentElement ?? null
  while (element && !/auto|scroll/.test(getComputedStyle(element).overflowX)) {
    element = element.parentElement
  }
  return element
}
