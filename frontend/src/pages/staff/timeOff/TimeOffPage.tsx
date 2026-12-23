import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  ColorSwatch,
  Group,
  Loader,
  Menu,
  Paper,
  Select,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconChevronLeft, IconChevronRight, IconPlus, IconX } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import type {
  SchedulingTimeOffListStatus,
  StaffMember,
  TimeOff,
} from '../../../api/generated/model'
import {
  useSchedulingSettingsRetrieve,
  useSchedulingTimeOffApproveCreate,
  useSchedulingTimeOffCancelCreate,
  useSchedulingTimeOffHistoryList,
  useSchedulingTimeOffList,
  useSchedulingTimeOffRejectCreate,
} from '../../../api/generated/scheduling/scheduling'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MoreButton } from '../../../components/MoreButton'
import { formatDate, formatDayRange, formatMonth, formatPersonName } from '../../../lib/format'
import { addMonths, chosenPerson, fullName } from '../schedule/schedule'
import { useRefreshTimeOff } from './queries'
import { canCancel, dayCount, plansEveryone, requestablePeople, STATUSES } from './timeOff'
import { TimeOffModal } from './TimeOffModal'

const STATUS_COLORS: Record<TimeOff['status'], string> = {
  requested: 'yellow',
  approved: 'green',
  rejected: 'red',
  cancelled: 'gray',
}

/** Pracownicy i grafik > Urlopy: requests waiting for approval and the time off of a month. */
export function TimeOffPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const planner = plansEveryone(me)
  const today = dayjs().format('YYYY-MM-DD')
  const [month, setMonth] = useState(() => dayjs().format('YYYY-MM'))
  const [params] = useSearchParams()
  const [person, setPerson] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [formKey, setFormKey] = useState(0)
  const [requestOpened, requestState] = useDisclosure()
  // Kept while the drawer closes, so its content does not vanish mid-animation.
  const [historyOf, setHistoryOf] = useState<TimeOff>()
  const [historyOpened, historyState] = useDisclosure()

  const people = useStaffMembersList()
  const settings = useSchedulingSettingsRetrieve()
  const pending = useSchedulingTimeOffList({ status: 'requested' }, { query: { enabled: planner } })
  const list = useSchedulingTimeOffList({
    month,
    ...(person ? { staff_member: Number(person) } : {}),
    ...(status ? { status: status as SchedulingTimeOffListStatus } : {}),
  })
  const byId = new Map((people.data ?? []).map((item) => [item.id, item]))
  const requestable = requestablePeople(me, people.data ?? [])
  const needsApproval = (settings.data?.time_off_requires_approval ?? true) && !planner

  const refresh = useRefreshTimeOff()
  const done = (key: 'approved' | 'rejected' | 'cancelled') => (row: TimeOff) => {
    const name = byId.get(row.staff_member)
    notifications.show({
      color: 'green',
      message: t(`staff.timeOff.${key}`, { name: name ? fullName(name) : '' }),
    })
    void refresh()
  }
  const approve = useSchedulingTimeOffApproveCreate({ mutation: { onSuccess: done('approved') } })
  const reject = useSchedulingTimeOffRejectCreate({ mutation: { onSuccess: done('rejected') } })
  const cancel = useSchedulingTimeOffCancelCreate({ mutation: { onSuccess: done('cancelled') } })
  const deciding = approve.isPending || reject.isPending

  const openRequest = () => {
    setFormKey((key) => key + 1)
    requestState.open()
  }
  const card = (row: TimeOff, actions?: ReactNode) => (
    <TimeOffCard
      key={row.id}
      row={row}
      person={byId.get(row.staff_member)}
      actions={actions}
      onCancel={canCancel(me, row, today) ? () => cancel.mutate({ id: row.id }) : undefined}
      onHistory={() => {
        setHistoryOf(row)
        historyState.open()
      }}
    />
  )

  return (
    <Stack>
      {requestable.length > 0 ? (
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={openRequest}>
            {t('staff.timeOff.request')}
          </Button>
        </Group>
      ) : (
        !planner &&
        me.staff_member == null && (
          <Text size="sm" c="dimmed">
            {t('staff.timeOff.noPerson')}
          </Text>
        )
      )}

      {planner && (
        <Stack gap="xs">
          <Group gap="xs">
            <Title order={4}>{t('staff.timeOff.pending')}</Title>
            {pending.data && pending.data.length > 0 && (
              <Badge color="yellow" variant="light">
                {pending.data.length}
              </Badge>
            )}
          </Group>
          <Rows
            query={pending}
            empty={t('staff.timeOff.pendingEmpty')}
            render={(row) =>
              card(
                row,
                <Group gap="xs">
                  <Button
                    size="xs"
                    color="green"
                    leftSection={<IconCheck size={16} />}
                    disabled={deciding}
                    onClick={() => approve.mutate({ id: row.id })}
                  >
                    {t('staff.timeOff.approve')}
                  </Button>
                  <Button
                    size="xs"
                    variant="light"
                    color="red"
                    leftSection={<IconX size={16} />}
                    disabled={deciding}
                    onClick={() => reject.mutate({ id: row.id })}
                  >
                    {t('staff.timeOff.reject')}
                  </Button>
                </Group>,
              )
            }
          />
        </Stack>
      )}

      <Stack gap="xs">
        <Title order={4}>{planner ? t('staff.timeOff.month') : t('staff.timeOff.mine')}</Title>
        <Group gap="xs">
          <Group gap={4} wrap="nowrap">
            <ActionIcon
              variant="default"
              aria-label={t('staff.timeOff.previousMonth')}
              onClick={() => setMonth(addMonths(month, -1))}
            >
              <IconChevronLeft size={16} />
            </ActionIcon>
            <Text fw={600} miw={140} ta="center" tt="capitalize">
              {formatMonth(month)}
            </Text>
            <ActionIcon
              variant="default"
              aria-label={t('staff.timeOff.nextMonth')}
              onClick={() => setMonth(addMonths(month, 1))}
            >
              <IconChevronRight size={16} />
            </ActionIcon>
          </Group>
          {planner && (
            <Select
              aria-label={t('staff.timeOff.person')}
              placeholder={t('staff.timeOff.allPeople')}
              data={(people.data ?? []).map((item) => ({
                value: String(item.id),
                label: fullName(item),
              }))}
              value={person}
              onChange={setPerson}
              clearable
              searchable
              w={200}
            />
          )}
          <Select
            aria-label={t('staff.timeOff.statusFilter')}
            placeholder={t('staff.timeOff.anyStatus')}
            data={STATUSES.map((item) => ({
              value: item,
              label: t(`staff.timeOff.statuses.${item}`),
            }))}
            value={status}
            onChange={setStatus}
            clearable
            w={180}
          />
        </Group>
        <Rows
          query={list}
          empty={planner ? t('staff.timeOff.empty') : t('staff.timeOff.mineEmpty')}
          render={(row) => card(row)}
        />
      </Stack>

      <TimeOffModal
        opened={requestOpened}
        formKey={formKey}
        people={requestable}
        person={chosenPerson(params)}
        needsApproval={needsApproval}
        onClose={requestState.close}
      />
      <TimeOffHistoryDrawer
        opened={historyOpened}
        row={historyOf}
        person={historyOf && byId.get(historyOf.staff_member)}
        onClose={historyState.close}
      />
    </Stack>
  )
}

type RowsProps = {
  query: { data?: TimeOff[]; isPending: boolean; isError: boolean; refetch: () => unknown }
  empty: string
  render: (row: TimeOff) => ReactNode
}

function Rows({ query, empty, render }: RowsProps) {
  const { t } = useTranslation()
  if (query.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('staff.timeOff.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void query.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (query.isPending) return <Loader size="sm" />
  if (!query.data?.length) return <Text c="dimmed">{empty}</Text>
  return <Stack gap="xs">{query.data.map(render)}</Stack>
}

type CardProps = {
  row: TimeOff
  person: StaffMember | undefined
  actions?: ReactNode
  onCancel?: () => void
  onHistory?: () => void
}

function TimeOffCard({ row, person, actions, onCancel, onHistory }: CardProps) {
  const { t } = useTranslation()
  const name = person ? fullName(person) : ''
  const days = formatDayRange(row.first_day, row.last_day)

  return (
    <Paper withBorder p="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={4}>
          <Group gap="xs">
            <ColorSwatch color={person?.color ?? 'transparent'} size={12} />
            <Text fw={500}>{name}</Text>
            <Badge color={STATUS_COLORS[row.status]} variant="light" size="sm">
              {t(`staff.timeOff.statuses.${row.status}`)}
            </Badge>
          </Group>
          <Text size="sm">
            {days} · {t('staff.timeOff.dayCount', { count: dayCount(row.first_day, row.last_day) })}{' '}
            · {t(`staff.timeOff.kinds.${row.kind}`)}
          </Text>
          {row.note && (
            <Text size="sm" c="dimmed" style={{ whiteSpace: 'pre-wrap' }}>
              {row.note}
            </Text>
          )}
          <Text size="xs" c="dimmed">
            {row.requested_by &&
              t('staff.timeOff.requestedBy', {
                name: formatPersonName(row.requested_by),
                date: formatDate(row.created_at),
              })}
            {row.status !== 'requested' &&
              row.decided_by &&
              ` · ${t(`staff.timeOff.decidedBy.${row.status}`, { name: formatPersonName(row.decided_by) })}`}
          </Text>
          {actions}
        </Stack>
        {(onCancel || onHistory) && (
          <Menu position="bottom-end" withinPortal>
            <Menu.Target>
              <MoreButton label={t('staff.timeOff.menu', { name, days })} />
            </Menu.Target>
            <Menu.Dropdown>
              {onCancel && (
                <Menu.Item color="red" onClick={onCancel}>
                  {t('staff.timeOff.cancel')}
                </Menu.Item>
              )}
              {onHistory && <Menu.Item onClick={onHistory}>{t('staff.timeOff.history')}</Menu.Item>}
            </Menu.Dropdown>
          </Menu>
        )}
      </Group>
    </Paper>
  )
}

function TimeOffHistoryDrawer({
  opened,
  row,
  person,
  onClose,
}: {
  opened: boolean
  row: TimeOff | undefined
  person: StaffMember | undefined
  onClose: () => void
}) {
  const history = useSchedulingTimeOffHistoryList(row?.id ?? 0, {
    query: { enabled: opened && row !== undefined },
  })
  const subject = row && [person && fullName(person), formatDayRange(row.first_day, row.last_day)]
  return (
    <HistoryDrawer
      opened={opened}
      onClose={onClose}
      subject={subject ? subject.filter(Boolean).join(', ') : undefined}
      history={history}
    />
  )
}
