import type { DayLayoutFunction } from 'react-big-calendar'

import { type BlockEvent, isBlockEvent } from './blocks'
import { type CalendarEvent, isStruckThrough } from './calendar'

export type CalendarItem = CalendarEvent | BlockEvent

type Span = { start: number; end: number; cancelled: boolean }
/** Percent of the column's width. */
type Place = { left: number; width: number }

/** The strip a cancelled visit keeps when another one is booked in its place. */
export const STRIP = 7

const overlap = (a: Span, b: Span) => a.start < b.end && b.start < a.end

/** Where the events of one column go. Overlapping ones share the width, but a cancelled visit
 * gives way to a booked one: it stays as a strip on the right, so it can still be opened.
 * A tile is never shorter than ``shortest``, so a shorter visit takes that much room. */
export function placeEvents(real: readonly Span[], shortest = 0): Place[] {
  const spans = real.map((span) => ({ ...span, end: Math.max(span.end, span.start + shortest) }))
  const places: Place[] = spans.map(() => ({ left: 0, width: 100 }))
  const order = spans.map((_, index) => index)
  const behind = order.filter(
    (index) =>
      real[index].cancelled &&
      real.some((other) => !other.cancelled && overlap(real[index], other)),
  )
  for (const index of behind) places[index] = { left: 100 - STRIP, width: STRIP }

  const rest = order
    .filter((index) => !behind.includes(index))
    .sort((a, b) => spans[a].start - spans[b].start || spans[b].end - spans[a].end)
  let group: number[] = []
  let groupEnd = -Infinity
  const placeGroup = () => {
    const columns: number[][] = []
    for (const index of group) {
      const free = columns.find((column) =>
        column.every((other) => !overlap(spans[index], spans[other])),
      )
      if (free) free.push(index)
      else columns.push([index])
    }
    const room = behind.some((index) => group.some((other) => overlap(spans[index], spans[other])))
      ? 100 - STRIP
      : 100
    const size = room / columns.length
    columns.forEach((column, position) => {
      for (const index of column) {
        // Up to the next column that is busy at that time.
        const next = columns.findIndex(
          (other, at) =>
            at > position && other.some((entry) => overlap(spans[index], spans[entry])),
        )
        const end = next === -1 ? columns.length : next
        places[index] = { left: position * size, width: (end - position) * size }
      }
    })
  }
  for (const index of rest) {
    if (spans[index].start >= groupEnd && group.length > 0) {
      placeGroup()
      group = []
    }
    group.push(index)
    groupEnd = group.length === 1 ? spans[index].end : Math.max(groupEnd, spans[index].end)
  }
  if (group.length > 0) placeGroup()
  return places
}

const GAP = 3

// The library draws a tile at least 20 px high, about the room of 20 minutes.
const SHORTEST_MS = 20 * 60_000

/** react-big-calendar's layout of a column, with `placeEvents` for the widths. */
export const dayLayout: DayLayoutFunction<CalendarItem> = ({ events, slotMetrics, accessors }) => {
  const spans = events.map((event) => ({
    start: (accessors.start(event) as Date).getTime(),
    end: (accessors.end(event) as Date).getTime(),
    cancelled: !isBlockEvent(event) && isStruckThrough(event.booking.status),
  }))
  const places = placeEvents(spans, SHORTEST_MS)
  return events.map((event, index) => {
    const { top, height } = slotMetrics.getRange(accessors.start(event), accessors.end(event)) as {
      top: number
      height: number
    }
    const { left, width } = places[index]
    const gap = left > 0 ? GAP : 0
    const style = {
      top,
      height: `calc(${height}% - 2px)`,
      width: `calc(${width}% - ${gap}px)`,
      // The library's own name for the distance from the left edge.
      xOffset: `calc(${left}% + ${gap}px)`,
    }
    return { event, style }
  })
}
