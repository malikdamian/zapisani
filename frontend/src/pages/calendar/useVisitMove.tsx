import { Button, Group, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import { bookingsCheckCreate, bookingsPartialUpdate } from '../../api/generated/bookings/bookings'
import type { Booking, ItemInputRequest } from '../../api/generated/model'
import { formatDateTime } from '../../lib/format'
import { clientName } from '../clients/clients'
import { MoveDialog } from './MoveDialog'
import { asksScope, type Move, movedItems, originalItems } from './move'

const UNDO_MS = 10_000

/** Saving a dragged visit (CAL-10): a plain move saves at once with "Cofnij"; warnings or a
 * visit with several services open a dialog first. */
export function useVisitMove() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [pending, setPending] = useState<Move | null>(null)

  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
    })

  const failed = (problem: unknown) => {
    void refresh()
    if (problem instanceof ApiError && problem.status === 409) {
      notifications.show({ color: 'red', message: t('move.changedElsewhere') })
      return
    }
    const messages = apiErrorMessages(problem)
    notifications.show({
      color: 'red',
      message: t('move.cannotMove', {
        reason: messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'),
      }),
    })
  }

  const save = async (before: Booking, items: ItemInputRequest[], accept: boolean) => {
    try {
      const saved = await bookingsPartialUpdate(before.id, {
        version: before.version,
        items,
        accept_warnings: accept,
      })
      await refresh()
      const id = `moved-${saved.id}-${saved.version}`
      const start = [...saved.items].sort((a, b) => a.starts_at.localeCompare(b.starts_at))[0]
      notifications.show({
        id,
        autoClose: UNDO_MS,
        message: (
          <Group justify="space-between" wrap="nowrap" gap="sm">
            <Text size="sm">
              {t('move.moved', {
                client: clientName(saved.client_info),
                when: start ? formatDateTime(start.starts_at) : '',
              })}
            </Text>
            <Button
              size="compact-sm"
              variant="subtle"
              onClick={() => {
                notifications.hide(id)
                void undo(saved, before)
              }}
            >
              {t('move.undo')}
            </Button>
          </Group>
        ),
      })
    } catch (problem) {
      failed(problem)
    }
  }

  const undo = async (saved: Booking, before: Booking) => {
    try {
      await bookingsPartialUpdate(saved.id, {
        version: saved.version,
        items: originalItems(before),
        // The visit was saved over these warnings before; saving it back accepts them again.
        accept_warnings: before.overridden_rules.length > 0,
      })
      await refresh()
      notifications.show({ message: t('move.undone') })
    } catch (problem) {
      failed(problem)
    }
  }

  const begin = async (move: Move) => {
    if (asksScope(move)) {
      setPending(move)
      return
    }
    const items = movedItems(move, 'item')
    try {
      const plan = await bookingsCheckCreate({ items, booking: move.booking.id })
      if (plan.item_conflicts.length > 0) {
        notifications.show({
          color: 'red',
          message: t('move.cannotMove', { reason: plan.item_conflicts[0].message }),
        })
        return
      }
      if (plan.warnings.length > 0) {
        setPending(move)
        return
      }
      await save(move.booking, items, false)
    } catch (problem) {
      failed(problem)
    }
  }

  const dialog = pending && (
    <MoveDialog
      key={`${pending.item.id}-${pending.start.getTime()}-${pending.person}`}
      move={pending}
      onClose={() => setPending(null)}
      onSave={async (items, accept) => {
        setPending(null)
        await save(pending.booking, items, accept)
      }}
    />
  )
  return { begin, dialog }
}
