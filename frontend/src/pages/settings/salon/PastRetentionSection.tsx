import { Alert, Anchor, Button, Group, Modal, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconTrash } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import type { PastRetention } from '../../../api/generated/model'
import {
  getTreatmentsRetentionRetrieveQueryKey,
  useTreatmentsRetentionErase,
  useTreatmentsRetentionRetrieve,
} from '../../../api/generated/treatments/treatments'
import { formatDate } from '../../../lib/format'
import { LoadFailed, Section } from './Section'

/** Forms and records past their time, and clients who took the consent back (TRT-8). */
export function PastRetentionSection() {
  const { t } = useTranslation()
  const retention = useTreatmentsRetentionRetrieve({
    query: { meta: { errorHandledInline: true } },
  })
  const [erasing, setErasing] = useState<PastRetention>()

  return (
    <Section title={t('retention.title')} description={t('retention.description')}>
      {retention.isError && <LoadFailed onRetry={() => void retention.refetch()} />}
      {retention.isPending && <Skeleton h={60} />}
      {retention.data?.due.length === 0 && <Text size="sm">{t('retention.empty')}</Text>}
      {retention.data?.due.map((row) => (
        <Row key={row.client} client={row.client} name={row.name}>
          <Text size="sm" c="dimmed">
            {[
              row.last_visit_on && t('retention.lastVisit', { day: formatDate(row.last_visit_on) }),
              row.forms > 0 && t('retention.forms', { count: row.forms }),
              row.records > 0 && t('retention.records', { count: row.records }),
              row.data_removed && t('retention.sealed'),
            ]
              .filter(Boolean)
              .join(' · ')}
          </Text>
          {row.birth_date_needed && (
            <Text size="sm" c="orange.9">
              {t('retention.birthDateNeeded')}
            </Text>
          )}
          {row.forms + row.records > 0 && (
            <Button
              variant="default"
              c="red.8"
              size="xs"
              w="fit-content"
              leftSection={<IconTrash size={16} />}
              onClick={() => setErasing(row)}
            >
              {t('retention.erase')}
            </Button>
          )}
        </Row>
      ))}
      {retention.data && retention.data.withdrawn.length > 0 && (
        <Stack gap="xs">
          <Text fw={600}>{t('retention.withdrawnTitle')}</Text>
          <Text size="sm" c="dimmed">
            {t('retention.withdrawnHint')}
          </Text>
          {retention.data.withdrawn.map((row) => (
            <Row key={row.client} client={row.client} name={row.name}>
              <Text size="sm" c="dimmed">
                {t('retention.withdrawnOn', { day: formatDate(row.withdrawn_on) })}
              </Text>
            </Row>
          ))}
        </Stack>
      )}
      <Modal
        opened={erasing !== undefined}
        onClose={() => setErasing(undefined)}
        title={t('retention.confirmTitle')}
      >
        {erasing && <EraseForm row={erasing} onClose={() => setErasing(undefined)} />}
      </Modal>
    </Section>
  )
}

type RowProps = { client: number; name: string; children: React.ReactNode }

function Row({ client, name, children }: RowProps) {
  return (
    <Stack gap={4} pt="xs" style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}>
      <Anchor component={Link} to={`/clients/${client}`} fw={600} w="fit-content">
        {name}
      </Anchor>
      {children}
    </Stack>
  )
}

function EraseForm({ row, onClose }: { row: PastRetention; onClose: () => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const erase = useTreatmentsRetentionErase({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (state) => {
        queryClient.setQueryData(getTreatmentsRetentionRetrieveQueryKey(), state)
        notifications.show({ color: 'green', message: t('retention.done') })
        onClose()
      },
    },
  })
  const { message, fields } = apiErrorMessages(erase.error)
  return (
    <Stack>
      <Text>{t('retention.confirm', { name: row.name })}</Text>
      <Text size="sm">
        {[
          row.forms > 0 && t('retention.forms', { count: row.forms }),
          row.records > 0 && t('retention.records', { count: row.records }),
        ]
          .filter(Boolean)
          .join(' · ')}
      </Text>
      {erase.isError && (
        <Alert color="red">{message ?? Object.values(fields)[0] ?? t('errors.generic')}</Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          color="red"
          leftSection={<IconTrash size={16} />}
          loading={erase.isPending}
          onClick={() => erase.mutate({ data: { client: row.client } })}
        >
          {t('retention.erase')}
        </Button>
      </Group>
    </Stack>
  )
}
