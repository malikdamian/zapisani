import { describe, expect, it } from 'vitest'

import {
  drawingLength,
  emptyDrawing,
  extendLine,
  linePath,
  pictureOf,
  startLine,
  unitsPerPixel,
} from './signature'

const drawn = extendLine(startLine(emptyDrawing, 800, { x: 100, y: 50 }), [
  { x: 400, y: 50 },
  { x: 400, y: 90 },
])

describe('signature', () => {
  it('adds lines and measures them', () => {
    const two = startLine(drawn, 800, { x: 10, y: 10 })
    expect(two.lines).toHaveLength(2)
    expect(drawingLength(two)).toBe(340)
    expect(drawingLength(emptyDrawing)).toBe(0)
  })

  it('fits a narrower field after turning the device, and keeps its size in a wider one', () => {
    expect(unitsPerPixel(drawn, 400)).toBe(2)
    expect(unitsPerPixel(drawn, 1000)).toBe(1)
    // Before the field is measured.
    expect(unitsPerPixel(drawn, 0)).toBe(1)
  })

  it('keeps the widest field it was drawn on', () => {
    expect(startLine(drawn, 400, { x: 0, y: 0 }).width).toBe(800)
    expect(startLine(drawn, 1000, { x: 0, y: 0 }).width).toBe(1000)
  })

  it('draws a touch without a move as a dot', () => {
    expect(linePath([{ x: 5, y: 6 }])).toBe('M5.0 6.0L5.1 6.0')
  })

  it('cuts the picture to the signature and limits its size', () => {
    expect(pictureOf(drawn)).toEqual({ left: 92, top: 42, scale: 2, width: 632, height: 112 })
    const wide = extendLine(startLine(emptyDrawing, 3200, { x: 8, y: 8 }), [{ x: 3192, y: 8 }])
    expect(pictureOf(wide).width).toBe(1600)
  })
})
