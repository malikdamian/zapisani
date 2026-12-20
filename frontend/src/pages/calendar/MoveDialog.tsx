import { Alert, Button, Checkbox, Group, Loader, Modal, Radio, Stack, Text } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { bookingsCheckCreate } from '../../api/generated/bookings/bookings'
import type { ItemInputRequest } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { formatDateTime } from '../../lib/format'
import { clientName } from '../clients/clients'
import { asksScope, type Move, type MoveScope, movedItems } from './move'

/** Moving a visit that needs a choice or has warnings (CAL-10, mockup "Kalendarz"). */
export function MoveDialog({
  move,
  onClose,
  onSave,
}: {
  move: Move
  onClose: () => void
  onSave: (items: ItemInputRequest[], accept: boolean) => Promise<void>
}) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const asks = asksScope(move)
  const [scope, setScope] = useState<MoveScope>(asks ? 'visit' : 'item')
  const [override, setOverride] = useState(false)
  const [saving, setSaving] = useState(false)
  const items = movedItems(move, scope)
  const body = JSON.stringify({ items, booking: move.booking.id })
  const check = useQuery({
    queryKey: ['/api/bookings/check/', body],
    queryFn: ({ signal }) => bookingsCheckCreate(JSON.parse(body), { signal }),
    meta: { errorHandledInline: true },
  })
  const conflicts = check.data?.item_conflicts ?? []
  const warnings = check.data?.warnings ?? []
  const mayOverride = me.permissions.includes('override_booking_rules')
  const ready =
    check.isSuccess &&
    !check.isFetching &&
    conflicts.length === 0 &&
    (warnings.length === 0 || override)

  return (
    <Modal opened onClose={onClose} title={t('move.title')}>
      <Stack>
        <Text size="sm">
          {t('move.target', {
            client: clientName(move.booking.client_info),
            when: formatDateTime(move.start),
          })}
        </Text>
        {asks && (
          <Radio.Group
            value={scope}
            onChange={(value) => {
              setScope(value as MoveScope)
              setOverride(false)
            }}
          >
            <Stack gap="xs">
              <Radio
                value="visit"
                label={t('move.wholeVisit', { count: move.booking.items.length })}
              />
              <Radio value="item" label={t('move.onlyThis')} />
            </Stack>
          </Radio.Group>
        )}
        {check.isFetching && !check.data && <Loader size="sm" />}
        {conflicts.map((problem) => (
          <Alert key={problem.message} color="red" variant="light">
            <Text size="sm">{problem.message}</Text>
          </Alert>
        ))}
        {warnings.map((warning) => (
          <Alert
            key={warning.code + warning.message}
            color="yellow"
            variant="light"
            icon={<IconAlertTriangle size={16} />}
          >
            <Text size="sm">{warning.message}</Text>
          </Alert>
        ))}
        {conflicts.length === 0 && warnings.length > 0 && mayOverride && (
          <Checkbox
            label={t('visit.override')}
            checked={override}
            onChange={(event) => setOverride(event.currentTarget.checked)}
          />
        )}
        {conflicts.length === 0 && warnings.length > 0 && !mayOverride && (
          <Text size="sm" c="dimmed">
            {t('move.noOverride')}
          </Text>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            disabled={!ready}
            loading={saving}
            onClick={async () => {
              setSaving(true)
              await onSave(items, override)
            }}
          >
            {t('move.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
