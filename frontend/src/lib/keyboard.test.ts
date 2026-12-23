import { describe, expect, it } from 'vitest'

import { keyboardHeight } from './keyboard'

describe('keyboardHeight', () => {
  it('is what the keyboard covers', () => {
    expect(keyboardHeight(844, { height: 508, scale: 1 })).toBe(336)
  })

  it('is 0 without a keyboard, with browser bars or when the page is zoomed in', () => {
    expect(keyboardHeight(844, { height: 844, scale: 1 })).toBe(0)
    expect(keyboardHeight(844, { height: 760, scale: 1 })).toBe(0)
    expect(keyboardHeight(844, { height: 422, scale: 2 })).toBe(0)
  })
})
