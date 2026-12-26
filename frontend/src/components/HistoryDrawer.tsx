import { Alert, Button, Center, Drawer, Group, Loader, Stack, Text, Timeline } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { HistoryChange, HistoryEntry } from '../api/generated/model'
import { formatDateTime, formatPersonName } from '../lib/format'
import { IconArrowRight } from '@tabler/icons-react'

type Props = {
  opened: boolean
  onClose: () => void
  /** What the history is about, e.g. a person's name. */
  subject?: string
  history: HistoryQuery
}

/** The result of a generated `...HistoryList` query hook. */
type HistoryQuery = {
  data?: HistoryEntry[]
  isPending: boolean
  isError: boolean
  refetch: () => unknown
}

/** "Historia zmian" of one record: who changed what and when, newest first. */
export function HistoryDrawer({ opened, onClose, subject, history }: Props) {
  const { t } = useTranslation()

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      title={
        <div>
          <Text inherit>{t('history.title')}</Text>
          {subject && (
            <Text size="sm" c="dimmed">
              {subject}
            </Text>
          )}
        </div>
      }
    >
      <HistoryTimeline history={history} />
    </Drawer>
  )
}

/** The changes of one record, newest first: the drawer body, or a tab of a page. */
export function HistoryTimeline({ history }: { history: HistoryQuery }) {
  const { t } = useTranslation()

  return history.isError ? (
    <Alert color="red">
      <Group justify="space-between">
        {t('history.loadFailed')}
        <Button variant="white" color="red" size="xs" onClick={() => void history.refetch()}>
          {t('common.retry')}
        </Button>
      </Group>
    </Alert>
  ) : history.isPending ? (
    <Center p="xl">
      <Loader />
    </Center>
  ) : !history.data?.length ? (
    <Text c="dimmed">{t('history.empty')}</Text>
  ) : (
    <Timeline bulletSize={12} lineWidth={2} active={-1}>
      {history.data.map((entry) => (
        <Timeline.Item key={entry.id} title={t(`history.action.${entry.action}`)}>
          <Text size="xs" c="dimmed">
            {formatDateTime(entry.date)} ·{' '}
            {entry.user
              ? formatPersonName(entry.user)
              : t(entry.by_client ? 'history.client' : 'history.system')}
          </Text>
          <Stack gap={4} mt="xs">
            {entry.changes.map((change) => (
              <ChangeLine key={change.field} change={change} />
            ))}
          </Stack>
        </Timeline.Item>
      ))}
    </Timeline>
  )
}

function ChangeLine({ change }: { change: HistoryChange }) {
  return (
    <Text size="sm">
      <Text span fw={500}>
        {change.label}:
      </Text>{' '}
      {change.old !== null && (
        <>
          <Text span c="dimmed" td="line-through">
            {change.old}
          </Text>
          <IconArrowRight size={14} style={{ margin: '0 4px', verticalAlign: 'middle' }} />
        </>
      )}
      {change.new ?? '—'}
    </Text>
  )
}
