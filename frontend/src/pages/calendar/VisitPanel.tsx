import {
  Alert,
  Anchor,
  Badge,
  Button,
  CloseButton,
  Group,
  Radio,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconHistory } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  useBookingsHistoryList,
  useBookingsStatusCreate,
} from '../../api/generated/bookings/bookings'
import type { Booking, BookingStatusEnum, CancelReasonEnum } from '../../api/generated/model'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useStationsUnitsList } from '../../api/generated/stations/stations'
import { useCurrentUser } from '../../auth/useMe'
import { HistoryDrawer } from '../../components/HistoryDrawer'
import { formatPhone, formatPrice } from '../../lib/format'
import { clientName } from '../clients/clients'
import { staffName, statusColor } from './calendar'
import {
  ACTION_STATUS,
  CANCEL_REASONS,
  cancelStatus,
  type VisitAction,
  visitActions,
  visitWhen,
} from './visitActions'

type Props = {
  booking: Booking
  onClose: () => void
  onEdit: (booking: Booking) => void
}

/** The visit panel (CAL-4): details, status changes and history (mockup "Kalendarz"). */
export function VisitPanel({ booking, onClose, onEdit }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const staff = useStaffMembersList()
  const services = useServicesList()
  const units = useStationsUnitsList()
  const [cancelling, setCancelling] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [reason, setReason] = useState<CancelReasonEnum | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string>()
  const [historyOpened, historyState] = useDisclosure()
  const history = useBookingsHistoryList(booking.id, { query: { enabled: historyOpened } })
  const status = useBookingsStatusCreate({ mutation: { meta: { errorHandledInline: true } } })
  const client = booking.client_info
  const item = booking.items[0]
  const actions = visitActions(booking, me)

  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/bookings/'),
    })
  const change = (next: BookingStatusEnum, cancelReason: CancelReasonEnum | '' = '') => {
    setError(undefined)
    status.mutate(
      {
        id: booking.id,
        data: {
          version: booking.version,
          status: next,
          cancel_reason: cancelReason,
          cancel_note: cancelReason ? note : '',
        },
      },
      {
        onSuccess: () => {
          setCancelling(false)
          setDeleting(false)
          setReason(null)
          setNote('')
          notifications.show({
            color: 'green',
            message: t('visitPanel.changed', { status: t(`visitStatus.${next}`) }),
          })
          void refresh()
          if (next === 'deleted') onClose()
        },
        onError: (problem) => {
          if (problem instanceof ApiError && problem.status === 409) {
            setError(t('visitPanel.changedMeanwhile'))
            void refresh()
            return
          }
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
          void refresh()
        },
      },
    )
  }
  const run = (action: VisitAction) => {
    if (action === 'edit') onEdit(booking)
    else if (action === 'cancel') setCancelling(true)
    else if (action === 'delete') setDeleting(true)
    else change(ACTION_STATUS[action])
  }

  const person = staff.data?.find((entry) => entry.id === item?.staff_member)
  const service = services.data?.find((entry) => entry.id === item?.service)
  const station = units.data?.find((entry) => entry.id === item?.resource)
  const statusLabel = booking.cancel_reason
    ? t(`visitPanel.cancelled.${booking.cancel_reason}`)
    : t(`visitStatus.${booking.status}`)

  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={2}>
          <Text size="sm" c="dimmed">
            {visitWhen(booking)}
          </Text>
          <Anchor component={Link} to={`/clients/${client.id}`} fw={700} size="lg">
            {clientName(client)}
          </Anchor>
          {client.phone && (
            <Anchor href={`tel:${client.phone}`} size="sm">
              {formatPhone(client.phone)}
            </Anchor>
          )}
        </Stack>
        <CloseButton aria-label={t('common.close')} onClick={onClose} />
      </Group>

      {client.alert && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
          <Text size="sm">
            <strong>{t('visit.alert')}</strong> {client.alert}
          </Text>
        </Alert>
      )}

      <SimpleGrid cols={2} spacing="xs" verticalSpacing={6}>
        <Detail label={t('visit.service')}>{service?.name ?? '–'}</Detail>
        <Detail label={t('visit.person')}>{person ? staffName(person) : '–'}</Detail>
        <Detail label={t('visit.station')}>{station?.name ?? '–'}</Detail>
        <Detail label={t('visitPanel.price')}>
          {item ? formatPrice(item.price, item.price_max) : '–'}
        </Detail>
        <Detail label={t('visitPanel.status')}>
          <Badge color={statusColor(booking.status)} variant="light">
            {statusLabel}
          </Badge>
        </Detail>
      </SimpleGrid>
      {booking.note && <Detail label={t('visitPanel.note')}>{booking.note}</Detail>}
      {booking.cancel_note && (
        <Detail label={t('visitPanel.cancelNote')}>{booking.cancel_note}</Detail>
      )}

      {actions.length > 0 && !cancelling && !deleting && (
        <Group gap="xs">
          {actions.map((action) => (
            <Button
              key={action}
              size="xs"
              variant={action === 'cancel' || action === 'delete' ? 'outline' : 'default'}
              color={action === 'cancel' || action === 'delete' ? 'red' : undefined}
              loading={status.isPending && status.variables?.data.status === statusOf(action)}
              onClick={() => run(action)}
            >
              {t(`visitPanel.actions.${action}`)}
            </Button>
          ))}
        </Group>
      )}

      {cancelling && (
        <Stack
          gap="xs"
          p="sm"
          style={{ border: '1px solid var(--mantine-color-red-3)', borderRadius: 8 }}
        >
          <Text size="sm" fw={600} c="red.8">
            {t('visitPanel.cancelTitle')}
          </Text>
          <Radio.Group value={reason} onChange={(value) => setReason(value as CancelReasonEnum)}>
            <Stack gap={6}>
              {CANCEL_REASONS.map((value) => (
                <Radio key={value} value={value} label={t(`visitPanel.reasons.${value}`)} />
              ))}
            </Stack>
          </Radio.Group>
          <TextInput
            aria-label={t('visitPanel.cancelNote')}
            placeholder={t('visitPanel.cancelNotePlaceholder')}
            value={note}
            onChange={(event) => setNote(event.currentTarget.value)}
          />
          <Group gap="xs">
            <Button
              size="xs"
              color="red"
              disabled={!reason}
              loading={status.isPending}
              onClick={() => reason && change(cancelStatus(reason), reason)}
            >
              {t('visitPanel.cancelConfirm')}
            </Button>
            <Button size="xs" variant="default" onClick={() => setCancelling(false)}>
              {t('common.cancel')}
            </Button>
          </Group>
        </Stack>
      )}

      {deleting && (
        <Alert color="red" variant="light">
          <Stack gap="xs">
            <Text size="sm">{t('visitPanel.deleteQuestion')}</Text>
            <Group gap="xs">
              <Button
                size="xs"
                color="red"
                loading={status.isPending}
                onClick={() => change('deleted')}
              >
                {t('visitPanel.actions.delete')}
              </Button>
              <Button size="xs" variant="default" onClick={() => setDeleting(false)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Alert>
      )}

      {error && <Alert color="red">{error}</Alert>}

      <Button
        variant="subtle"
        size="xs"
        leftSection={<IconHistory size={16} />}
        onClick={historyState.open}
        style={{ alignSelf: 'flex-start' }}
      >
        {t('history.title')}
      </Button>
      <HistoryDrawer
        opened={historyOpened}
        onClose={historyState.close}
        subject={clientName(client)}
        history={history}
      />
    </Stack>
  )
}

function statusOf(action: VisitAction): BookingStatusEnum | undefined {
  return action === 'cancel' || action === 'edit' ? undefined : ACTION_STATUS[action]
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm" component="div">
        {children}
      </Text>
    </div>
  )
}
