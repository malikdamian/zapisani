import { Button, Group, Paper, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import { useClientsPartialUpdate, useClientsRetrieve } from '../../api/generated/clients/clients'
import type { Booking } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { neverAskedForPromotions } from '../clients/clients'
import { useRefreshClients } from '../clients/queries'

/** "Zapytaj o zgodę na promocje" (CMP-5): asked in person during a visit and only once, because an
 * SMS that asks for the consent would be marketing too. */
export function PromotionConsent({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const refresh = useRefreshClients()
  const enabled =
    me.permissions.includes('manage_clients') &&
    Boolean(booking.client_info.phone) &&
    ['scheduled', 'confirmed', 'completed'].includes(booking.status)
  const client = useClientsRetrieve(booking.client_info.id, {
    // Only a hint: the panel works without it.
    query: { enabled, meta: { errorHandledInline: true } },
  })
  const update = useClientsPartialUpdate()
  if (!enabled || !client.data || !neverAskedForPromotions(client.data)) return null

  const save = (granted: boolean) =>
    update.mutate(
      {
        id: booking.client_info.id,
        data: {
          consents: [{ channel: 'sms', purpose: 'marketing', granted, source: 'reception' }],
        },
      },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('clients.card.consentSaved') })
          void refresh()
        },
      },
    )
  const answer = (granted: boolean) => (
    <Button
      size="compact-sm"
      variant="default"
      loading={update.isPending && update.variables.data?.consents?.[0].granted === granted}
      disabled={update.isPending}
      onClick={() => save(granted)}
    >
      {t(granted ? 'visitPanel.promotions.agrees' : 'visitPanel.promotions.refuses')}
    </Button>
  )

  return (
    <Paper bg="gray.0" p="xs" radius="md">
      <Text size="sm">{t('visitPanel.promotions.ask')}</Text>
      <Group gap="xs" mt={6}>
        {answer(true)}
        {answer(false)}
      </Group>
    </Paper>
  )
}
