import { expect, it } from 'vitest'

import { isPin } from './pin'

it('takes 4 to 6 digits as a PIN', () => {
  expect(['2580', '25803', '258036'].every(isPin)).toBe(true)
  expect(['', '258', '2580369', '25a0', ' 2580'].some(isPin)).toBe(false)
})
