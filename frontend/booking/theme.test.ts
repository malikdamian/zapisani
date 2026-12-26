import { expect, it } from 'vitest'

import { shadesOf } from './theme'

it("keeps the salon's colour as the main shade between lighter and darker ones", () => {
  const shades = shadesOf('#96475a')
  expect(shades).toHaveLength(10)
  expect(shades[7]).toBe('#96475a')
  expect(shades[0]).toBe('#f2e9eb')
  expect(shades[9]).toBe('#69323f')
})
