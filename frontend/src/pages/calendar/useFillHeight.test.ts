import { describe, expect, it } from 'vitest'

import { fillHeight } from './useFillHeight'

describe('fillHeight', () => {
  it('fills the window down to the padding of the page', () => {
    expect(fillHeight(768, 172.5, 20)).toBe(575)
    expect(fillHeight(900, 172, 20)).toBe(708)
  })

  it('stays usable in a very low window', () => {
    expect(fillHeight(400, 172, 20)).toBe(360)
  })
})
