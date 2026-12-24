import { Alert, Button, Group, Skeleton, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useQueryClient } from '@tanstack/react-query'
import { IconQrcode, IconSignature, IconUserExclamation } from '@tabler/icons-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  useBookingsFormsCancel,
  useBookingsFormsRetrieve,
} from '../../../api/generated/bookings/bookings'
import type { Booking } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { formatDate, formatHour } from '../../../lib/format'
import { readsVisits } from '../refresh'
import { FormStateBadge } from './FormStateBadge'
import { HandOverModal } from './HandOverModal'
import { SignedFormDetails } from './SignedFormDetails'
import { isSigningDay, TOUCH } from './formState'
import { useFormCode } from './useFormCode'

/** The client may sign on another device any moment. */
const WAITING_POLL_MS = 5_000
const DIALOG_POLL_MS = 3_000

/** The consent forms in the visit panel (docs/mockups/step10/WizytaKarta.dc.html). */
export function VisitForms({ booking }: { booking: Booking }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const touch = useMediaQuery(TOUCH)
  const [handingOver, setHandingOver] = useState(false)
  const closeDialog = useCallback(() => setHandingOver(false), [])
  const code = useFormCode(booking.id)
  const forms = useBookingsFormsRetrieve(booking.id, {
    query: {
      meta: { errorHandledInline: true },
      refetchInterval: (query) =>
        handingOver && code.shown
          ? DIALOG_POLL_MS
          : query.state.data?.waiting
            ? WAITING_POLL_MS
            : false,
    },
  })
  const refresh = () => queryClient.invalidateQueries({ predicate: readsVisits })
  const cancel = useBookingsFormsCancel({ mutation: { onSuccess: () => void refresh() } })

  // The tile and the panel read the state separately; whichever is older is read again.
  const state = forms.data?.state
  useEffect(() => {
    if (state !== undefined && state !== booking.form_state) {
      void queryClient.invalidateQueries({ predicate: readsVisits })
    }
  }, [state, booking.form_state, queryClient])

  if (forms.isError) {
    return (
      <Text size="sm" c="red">
        {t('visitForms.loadFailed')}
      </Text>
    )
  }
  if (!forms.data) return <Skeleton h={64} />

  const { needed, signed, waiting, may_hand_over: mayHandOver, code_works: codeWorks } = forms.data
  const { missing_salon_data: missingData } = forms.data
  const names = needed.map((form) => form.name).join(', ')
  const previous = needed.map((form) => form.previous_on).find(Boolean)
  const today = isSigningDay(booking)

  return (
    <Stack gap="xs" pt={8} style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}>
      <Group justify="space-between" gap="xs">
        <Text fw={600} size="sm">
          {t('visitForms.title')}
        </Text>
        {state && <FormStateBadge state={state} />}
      </Group>
      {state === 'needs_guardian' && (
        <Alert color="orange" variant="light" icon={<IconUserExclamation size={16} />}>
          <Text size="sm">{t('visitForms.needsGuardian')}</Text>
        </Alert>
      )}
      {waiting && (
        <>
          <Text size="sm">
            {t(`visitForms.waiting.${waiting.opened_at ? 'opened' : waiting.mode}`, {
              from: formatHour(waiting.opened_at ?? waiting.created_at),
              until: formatHour(waiting.expires_at),
            })}
          </Text>
          {mayHandOver && (
            <Stack gap="xs">
              {waiting.mode === 'code' && (
                <Button
                  variant="default"
                  leftSection={<IconQrcode size={16} />}
                  onClick={() => {
                    setHandingOver(true)
                    code.request()
                  }}
                >
                  {t('visitForms.handOver.newCode')}
                </Button>
              )}
              <Button
                variant="default"
                loading={cancel.isPending}
                onClick={() => cancel.mutate({ id: booking.id })}
              >
                {t('visitForms.cancel')}
              </Button>
            </Stack>
          )}
        </>
      )}
      {!waiting && needed.length > 0 && (
        <>
          <Text size="sm">
            {names}.{' '}
            {previous
              ? t('visitForms.previous', { day: formatDate(previous) })
              : !today && t('visitForms.onTheDay')}
          </Text>
          {mayHandOver && today && (
            <Button
              leftSection={<IconSignature size={16} />}
              variant="light"
              onClick={() => {
                setHandingOver(true)
                // On a computer the client has no use for this device, so the code is there at once.
                if (!touch && codeWorks && missingData.length === 0) code.request()
              }}
            >
              {t('visitForms.sign')}
            </Button>
          )}
        </>
      )}
      {signed.map((row) => (
        <Stack key={row.id} gap={4}>
          <Text size="sm">
            {t('visitForms.signedAt', { name: row.name, time: formatHour(row.signed_at) })}
          </Text>
          {row.sealed_until && (
            <Text size="sm" c="dimmed">
              {t('visitForms.sealed', { day: formatDate(row.sealed_until) })}
            </Text>
          )}
          {me.permissions.includes('treatment_records') && !row.sealed_until && (
            <SignedFormDetails row={row} onChanged={() => void refresh()} />
          )}
        </Stack>
      ))}
      <HandOverModal
        booking={booking}
        forms={forms.data}
        code={code}
        opened={handingOver}
        onClose={closeDialog}
      />
    </Stack>
  )
}
