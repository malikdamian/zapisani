import { Alert, Button, Group, NumberInput, Paper, Stack } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { Package, PaymentMethodEnum } from '../../api/generated/model'
import { useSalesCreate } from '../../api/generated/sales/sales'
import { useCurrentUser } from '../../auth/useMe'
import { formatPrice } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { PaymentMethodChips } from './PaymentMethodChips'
import { useRefreshPackages } from './queries'

type Props = { karnet: Pick<Package, 'id' | 'client' | 'owed'>; onDone: () => void }

/** "Przyjmij ratę": money for a karnet without a visit. */
export function InstalmentForm({ karnet, onDone }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const refresh = useRefreshPackages()
  const create = useSalesCreate({ mutation: { meta: { errorHandledInline: true } } })
  const owed = toCents(karnet.owed)
  const [cents, setCents] = useState<number | null>(owed)
  const [method, setMethod] = useState<PaymentMethodEnum>('card')
  const [error, setError] = useState<string>()
  const tooMuch = cents !== null && cents > owed

  const save = () => {
    if (!cents) return
    setError(undefined)
    const amount = fromCents(cents)
    create.mutate(
      {
        data: {
          client: karnet.client,
          received_by: me.staff_member,
          items: [{ kind: 'package', package: karnet.id, list_price: amount }],
          payments: [{ method, amount }],
        },
      },
      {
        onSuccess: () => {
          notifications.show({
            color: 'green',
            message: t('packages.instalment.saved', { amount: formatPrice(amount) }),
          })
          void refresh()
          onDone()
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Paper withBorder p="sm">
      <Stack gap="sm">
        <NumberInput
          label={t('packages.instalment.amount')}
          description={t('packages.owed', { amount: formatPrice(karnet.owed) })}
          value={cents === null ? '' : cents / 100}
          onChange={(value) => setCents(centsOf(value))}
          min={0}
          decimalScale={2}
          decimalSeparator=","
          rightSection="zł"
          hideControls
          data-autofocus
          error={tooMuch && t('packages.instalment.tooMuch', { amount: formatPrice(karnet.owed) })}
        />
        <PaymentMethodChips value={method} onChange={setMethod} />
        {error && <Alert color="red">{error}</Alert>}
        <Group gap="xs">
          <Button onClick={save} disabled={!cents || tooMuch} loading={create.isPending}>
            {t('packages.instalment.button')}
          </Button>
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
        </Group>
      </Stack>
    </Paper>
  )
}
