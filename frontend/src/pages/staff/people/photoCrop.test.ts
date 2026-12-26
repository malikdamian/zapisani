import { describe, expect, it } from 'vitest'

import { firstCrop, MAX_ZOOM, moveBy, zoomOf, zoomTo } from './photoCrop'

const portrait = { width: 600, height: 1000 }

describe('the crop of a photo', () => {
  it('starts with the largest square in the middle', () => {
    expect(firstCrop(portrait)).toEqual({ x: 0, y: 200, side: 600 })
    expect(firstCrop({ width: 1000, height: 600 })).toEqual({ x: 200, y: 0, side: 600 })
  })

  it('zooms around the middle', () => {
    const crop = zoomTo(portrait, firstCrop(portrait), 2)

    expect(crop).toEqual({ x: 150, y: 350, side: 300 })
    expect(zoomOf(portrait, crop)).toBe(2)
    expect(zoomTo(portrait, crop, 1)).toEqual(firstCrop(portrait))
  })

  it('stays between the whole photo and the largest zoom', () => {
    const crop = firstCrop(portrait)

    expect(zoomTo(portrait, crop, 0.2).side).toBe(600)
    expect(zoomTo(portrait, crop, 50).side).toBe(600 / MAX_ZOOM)
  })

  it('never leaves the photo', () => {
    const crop = firstCrop(portrait)

    expect(moveBy(portrait, crop, 50, -900)).toEqual({ x: 0, y: 0, side: 600 })
    expect(moveBy(portrait, crop, 0, 900)).toEqual({ x: 0, y: 400, side: 600 })
    // Zooming out near an edge moves the square back in.
    const corner = moveBy(portrait, zoomTo(portrait, crop, 3), 900, 900)
    expect(zoomTo(portrait, corner, 1)).toEqual({ x: 0, y: 400, side: 600 })
  })
})
