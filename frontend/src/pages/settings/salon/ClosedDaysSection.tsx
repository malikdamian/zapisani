import {
  Badge,
  Button,
  Group,
  Loader,
  Menu,
  SegmentedControl,
  Switch,
  Table,
  Text,
  VisuallyHidden,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconCalendarPlus, IconPlus } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { ClosedDay } from '../../../api/generated/model'
import {
  useSchedulingClosedDaysHistoryList,
  useSchedulingClosedDaysHolidaysCreate,
  useSchedulingClosedDaysList,
  useSchedulingClosedDaysPartialUpdate,
} from '../../../api/generated/scheduling/scheduling'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MoreButton } from '../../../components/MoreButton'
import { archiveAction } from '../../../components/ordering/menu'
import { formatLongDay } from '../../../lib/format'
import { ClosedDayModal } from './ClosedDayModal'
import { closedDaysOf } from './hours'
import { useRefreshClosedDays } from './queries'
import { LoadFailed, Section } from './Section'

type Dialog = { kind: 'day'; day?: ClosedDay } | { kind: 'history'; day: ClosedDay }

export function ClosedDaysSection() {
  const { t } = useTranslation()
  const thisYear = dayjs().year()
  const [year, setYear] = useState(thisYear)
  const [showArchived, setShowArchived] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const closedDays = useSchedulingClosedDaysList()
  const refresh = useRefreshClosedDays()
  const shown = closedDaysOf(closedDays.data ?? [], year, showArchived)

  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const holidays = useSchedulingClosedDaysHolidaysCreate({
    mutation: {
      onSuccess: (added) => {
        notifications.show({
          color: 'green',
          message: added.length
            ? t('salon.closedDays.holidaysAdded', { count: added.length, year })
            : t('salon.closedDays.holidaysNone', { year }),
        })
        void refresh()
      },
    },
  })
  const setArchived = useSchedulingClosedDaysPartialUpdate({
    mutation: {
      onSuccess: (day) => {
        const key = day.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`salon.closedDays.${key}`, { date: formatLongDay(day.date) }),
        })
        void refresh()
      },
    },
  })
  // A new day in the year shown starts on its first day, or today in this year.
  const defaultDate =
    year === thisYear ? dayjs().format('YYYY-MM-DD') : dayjs(`${year}-01-01`).format('YYYY-MM-DD')

  return (
    <Section
      title={t('salon.closedDays.title')}
      description={t('salon.closedDays.description')}
      actions={
        <SegmentedControl
          value={String(year)}
          onChange={(value) => setYear(Number(value))}
          data={[thisYear, thisYear + 1].map((item) => String(item))}
          aria-label={t('salon.closedDays.year')}
        />
      }
    >
      <Group justify="space-between">
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={() => open({ kind: 'day' })}>
            {t('salon.closedDays.add')}
          </Button>
          <Button
            variant="outline"
            leftSection={<IconCalendarPlus size={16} />}
            loading={holidays.isPending}
            onClick={() => holidays.mutate({ data: { year } })}
          >
            {t('salon.closedDays.addHolidays', { year })}
          </Button>
        </Group>
        <Switch
          label={t('salon.closedDays.showArchived')}
          checked={showArchived}
          onChange={(event) => setShowArchived(event.currentTarget.checked)}
        />
      </Group>

      {closedDays.isError ? (
        <LoadFailed onRetry={() => void closedDays.refetch()} />
      ) : closedDays.isPending ? (
        <Loader size="sm" />
      ) : shown.length === 0 ? (
        <Text c="dimmed">{t('salon.closedDays.empty', { year })}</Text>
      ) : (
        <Table verticalSpacing="xs" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('salon.closedDays.date')}</Table.Th>
              <Table.Th>{t('salon.closedDays.name')}</Table.Th>
              <Table.Th>
                <VisuallyHidden>{t('salon.closedDays.actions')}</VisuallyHidden>
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map((day) => {
              const date = formatLongDay(day.date)
              const archive = archiveAction(t, day, (value) =>
                setArchived.mutate({ id: day.id, data: { is_archived: value } }),
              )
              return (
                <Table.Tr key={day.id} style={day.is_archived ? { opacity: 0.6 } : undefined}>
                  <Table.Td>
                    <Group gap="xs" wrap="nowrap">
                      <Text size="sm">{date}</Text>
                      {day.is_archived && (
                        <Badge color="gray" variant="light" size="sm">
                          {t('salon.closedDays.open')}
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{day.name}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Group justify="flex-end">
                      <Menu position="bottom-end" withinPortal>
                        <Menu.Target>
                          <MoreButton label={t('salon.closedDays.menu', { date })} />
                        </Menu.Target>
                        <Menu.Dropdown>
                          <Menu.Item onClick={() => open({ kind: 'day', day })}>
                            {t('salon.closedDays.edit')}
                          </Menu.Item>
                          <Menu.Item color={archive.color} onClick={archive.onClick}>
                            {archive.label}
                          </Menu.Item>
                          <Menu.Item onClick={() => open({ kind: 'history', day })}>
                            {t('salon.closedDays.history')}
                          </Menu.Item>
                        </Menu.Dropdown>
                      </Menu>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      )}

      <ClosedDayModal
        opened={dialogOpened && dialog?.kind === 'day'}
        day={dialog?.kind === 'day' ? dialog.day : undefined}
        defaultDate={defaultDate}
        onClose={dialogState.close}
      />
      <ClosedDayHistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        day={dialog?.kind === 'history' ? dialog.day : undefined}
        onClose={dialogState.close}
      />
    </Section>
  )
}

function ClosedDayHistoryDrawer({
  opened,
  day,
  onClose,
}: {
  opened: boolean
  day: ClosedDay | undefined
  onClose: () => void
}) {
  const history = useSchedulingClosedDaysHistoryList(day?.id ?? 0, {
    query: { enabled: opened && day !== undefined },
  })
  return (
    <HistoryDrawer
      opened={opened}
      onClose={onClose}
      subject={day && formatLongDay(day.date)}
      history={history}
    />
  )
}
