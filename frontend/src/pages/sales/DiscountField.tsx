import { NumberInput, UnstyledButton } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import {
  centsOf,
  type CheckoutLine,
  type ClientDiscount,
  lineDiscount,
  switchDiscountUnit,
} from './checkout'

type Props = {
  label: string | undefined
  line: CheckoutLine
  discount: ClientDiscount
  onChange: (changes: Partial<CheckoutLine>) => void
}

/** A line's discount in złoty or percent. The unit is a button; typing "%" changes it too. */
export function DiscountField({ label, line, discount, onChange }: Props) {
  const { t } = useTranslation()
  const percent = line.discountPct !== null
  const value = percent ? line.discountPct : lineDiscount(line, discount) / 100
  const change = (typed: string | number) => {
    const cents = centsOf(typed) ?? 0
    onChange(percent ? { discountPct: cents / 100 } : { discountCents: cents })
  }
  const switchUnit = () => onChange(switchDiscountUnit(line, discount))
  return (
    <NumberInput
      label={label}
      aria-label={t('checkout.columns.discount')}
      value={value || ''}
      onChange={change}
      onKeyDown={(event) => {
        if (event.key !== '%') return
        event.preventDefault()
        if (!percent) switchUnit()
      }}
      // The field drops every sign that is not a number, so a pasted "10%" is read here.
      onPaste={(event) => {
        const typed = /^\s*(\d+(?:[.,]\d+)?)\s*%\s*$/.exec(event.clipboardData.getData('text'))
        if (!typed) return
        event.preventDefault()
        const pasted = Number(typed[1].replace(',', '.'))
        onChange({ discountCents: null, discountPct: Math.min(pasted, 100) })
      }}
      max={percent ? 100 : undefined}
      min={0}
      decimalScale={2}
      decimalSeparator=","
      thousandSeparator=" "
      allowNegative={false}
      hideControls
      size="xs"
      rightSectionWidth={28}
      rightSection={
        <UnstyledButton
          w="100%"
          h="100%"
          fz="xs"
          c="brand.7"
          fw={600}
          ta="center"
          aria-label={t(percent ? 'checkout.discountInZloty' : 'checkout.discountInPercent')}
          title={t(percent ? 'checkout.discountInZloty' : 'checkout.discountInPercent')}
          onClick={switchUnit}
        >
          {percent ? '%' : 'zł'}
        </UnstyledButton>
      }
      styles={{ input: { textAlign: 'right' } }}
    />
  )
}
