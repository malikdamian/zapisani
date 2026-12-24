import { Button, Group, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import type { DueClient } from '../../../api/generated/model'
import {
  useReturnDecisionsCreate,
  useReturnDecisionsUndoCreate,
} from '../../../api/generated/return-decisions/return-decisions'
import { formatDayInText } from '../../../lib/format'
import { clientName } from '../clients'

const UNDO_MS = 8000

/** "Pomiń" and "Przypomnij za tydzień", both with "Cofnij" in the message. */
export function useHideClient() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: ({ queryKey }) => String(queryKey[0]).startsWith('/api/returns/'),
    })
  const undo = useReturnDecisionsUndoCreate({ mutation: { onSuccess: () => void refresh() } })
  const create = useReturnDecisionsCreate()

  const hide = ({ client }: DueClient, postpone: boolean) =>
    create.mutate(
      { data: { client: client.id, postpone } },
      {
        onSuccess: (decision) => {
          void refresh()
          const id = `hidden-${decision.id}`
          const name = clientName(client)
          notifications.show({
            id,
            autoClose: UNDO_MS,
            message: (
              <Group justify="space-between" wrap="nowrap" gap="sm">
                <Text size="sm">
                  {decision.hidden_until
                    ? t('clients.due.postponed', {
                        name,
                        date: formatDayInText(decision.hidden_until),
                      })
                    : t('clients.due.skipped', { name })}
                </Text>
                <Button
                  size="compact-sm"
                  variant="subtle"
                  style={{ flex: 'none' }}
                  onClick={() => {
                    notifications.hide(id)
                    undo.mutate({ id: decision.id })
                  }}
                >
                  {t('move.undo')}
                </Button>
              </Group>
            ),
          })
        },
      },
    )
  return { hide, isPending: create.isPending }
}
