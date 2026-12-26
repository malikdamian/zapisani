import { describe, expect, it } from 'vitest'

import { PALETTE, readableWithDarkText, readableWithWhiteText } from './colors'

describe('readableWithWhiteText', () => {
  it.each([
    ['#96475A', true],
    ['#0F5F59', true],
    ['#FFC9C9', false],
    ['#FFFFFF', false],
    ['', true],
  ])('%s → %s', (color, readable) => {
    expect(readableWithWhiteText(color)).toBe(readable)
  })
})

describe('readableWithDarkText', () => {
  it('accepts every colour of the palette', () => {
    expect(PALETTE.filter((color) => !readableWithDarkText(color))).toEqual([])
  })

  it.each([
    ['#1C7ED6', false],
    ['#000000', false],
    ['#FFFFFF', true],
    ['#ffd8a8', true],
  ])('%s → %s', (color, readable) => {
    expect(readableWithDarkText(color)).toBe(readable)
  })
})
