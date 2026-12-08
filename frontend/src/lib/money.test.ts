import { describe, expect, it } from 'vitest'

import { amountInputValue, fromCents, parseAmount, toCents } from './money'

describe('parseAmount', () => {
  it.each([
    ['100', '100.00'],
    ['12,5', '12.50'],
    ['12.05', '12.05'],
    ['1 234,56', '1234.56'],
    ['0,01', '0.01'],
  ])('reads %s as %s', (text, amount) => {
    expect(parseAmount(text)).toBe(amount)
  })

  it.each(['', 'abc', '12,345', '-5', '1,2,3', '123456789'])('rejects %j', (text) => {
    expect(parseAmount(text)).toBeNull()
  })
})

describe('cents', () => {
  it('converts both ways without float errors', () => {
    expect(toCents('0.29')).toBe(29)
    expect(toCents('81.3')).toBe(8130)
    expect(fromCents(8130)).toBe('81.30')
    expect(fromCents(5)).toBe('0.05')
  })
})

describe('amountInputValue', () => {
  it('uses the Polish decimal comma', () => {
    expect(amountInputValue('81.30')).toBe('81,30')
    expect(amountInputValue(null)).toBe('')
  })
})
