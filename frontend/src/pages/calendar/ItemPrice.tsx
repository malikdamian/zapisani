import { Group, NumberInput, Stack, Text, UnstyledButton } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPencil } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import { useBookingsPricePartialUpdate } from '../../api/generated/bookings/bookings'
import type { Booking, BookingItem, BookingItemAddOn, Service } from '../../api/generated/model'
import { formatPrice } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { chargedAddOn, chargedPrice } from './calendar'

type Props = {
  booking: Booking
  item: BookingItem
  service: Service | undefined
  /** The price of this add-on of the service instead. */
  addOn?: BookingItemAddOn
  editable: boolean
}

/** A price in the visit panel, of a service or its add-on; a click lets it be typed (FIX-3). */
export function ItemPrice({ booking, item, service, addOn, editable }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [typing, setTyping] = useState<number | string | null>(null)
  const [error, setError] = useState<string>()
  const save = useBookingsPricePartialUpdate({ mutation: { meta: { errorHandledInline: true } } })
  const name = addOn?.name ?? service?.name ?? ''
  const charged = addOn ? chargedAddOn(booking, addOn) : chargedPrice(booking, item)
  const stored = addOn ? addOn.price : item.price
  const price = charged ?? stored
  const catalog =
    service && !addOn && charged === null ? formatPrice(service.price, service.price_max) : null

  // The API leaves the price out for whoever may not see it.
  if (price === null) return null
  const shown = formatPrice(price, charged === null && !addOn ? item.price_max : null)

  const submit = () => {
    // Enter saves, and leaving the field then would save again.
    if (save.isPending) return
    const cents = typing === null ? null : centsOf(typing)
    if (cents === null || fromCents(cents) === stored) {
      setTyping(null)
      return
    }
    setError(undefined)
    save.mutate(
      {
        id: booking.id,
        data: {
          version: booking.version,
          item: item.id,
          price: fromCents(cents),
          ...(addOn && { add_on: addOn.id }),
        },
      },
      {
        onSuccess: () => {
          setTyping(null)
          notifications.show({
            color: 'green',
            message: t('visitPanel.priceChanged', {
              service: name,
              price: formatPrice(fromCents(cents)),
            }),
          })
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(
            problem instanceof ApiError && problem.status === 409
              ? t('visitPanel.changedMeanwhile')
              : (messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic')),
          )
        },
        onSettled: () =>
          queryClient.invalidateQueries({
            predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
          }),
      },
    )
  }

  return (
    <Stack gap={0} align="flex-end" style={{ flex: 'none' }}>
      {typing !== null ? (
        <NumberInput
          aria-label={t('visitPanel.changePrice', { service: name })}
          value={typing}
          onChange={setTyping}
          onBlur={submit}
          onKeyDown={(event) => {
            if (event.key === 'Enter') submit()
            if (event.key === 'Escape') setTyping(null)
          }}
          // Escape leaves only this field, not the whole visit panel.
          data-mantine-stop-propagation="true"
          disabled={save.isPending}
          size="xs"
          w={96}
          min={0}
          decimalScale={2}
          decimalSeparator=","
          hideControls
          rightSection={<Text size="xs">zł</Text>}
          styles={{ input: { textAlign: 'right' } }}
          autoFocus
        />
      ) : editable ? (
        <UnstyledButton
          data-touch
          aria-label={t('visitPanel.changePrice', { service: name })}
          onClick={() => setTyping(Number(stored))}
        >
          <Group gap={4} wrap="nowrap">
            <Text size="sm" fw={600} td="underline" style={{ textDecorationStyle: 'dotted' }}>
              {shown}
            </Text>
            <IconPencil size={14} color="var(--mantine-color-dimmed)" />
          </Group>
        </UnstyledButton>
      ) : (
        <Text size="sm" fw={600}>
          {shown}
        </Text>
      )}
      {catalog && catalog !== shown && (
        <Text size="xs" c="dimmed">
          {t('visitPanel.catalog', { price: catalog })}
        </Text>
      )}
      {error && (
        <Text size="xs" c="red">
          {error}
        </Text>
      )}
    </Stack>
  )
}
