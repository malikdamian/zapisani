import { describe, expect, it } from 'vitest'

import { isCalculatedRate, netFromGross, vatAmount } from './vat'

describe('netFromGross', () => {
  it.each([
    ['100.00', '23', '81.30'],
    ['100.00', '8', '92.59'],
    ['246.00', '23', '200.00'],
    ['0.01', '23', '0.01'],
    ['999999.99', '8', '925925.92'],
  ] as const)('%s at %s%% has %s net', (gross, rate, net) => {
    expect(netFromGross(gross, rate)).toBe(net)
  })

  it('leaves other rates to the user', () => {
    expect(netFromGross('100.00', 'other')).toBeNull()
    expect(netFromGross('100.00', '')).toBeNull()
    expect(isCalculatedRate('23')).toBe(true)
    expect(isCalculatedRate('other')).toBe(false)
  })
})

describe('vatAmount', () => {
  it('is the gross minus the net amount', () => {
    expect(vatAmount('100.00', '81.30')).toBe('18.70')
  })
})
