import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Modal,
  Paper,
  SimpleGrid,
  Skeleton,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import {
  useClientsTreatmentsLogList,
  useClientsTreatmentsRetrieve,
} from '../../api/generated/clients/clients'
import type { Access, Client, ClientFormRow, ClientRecordRow } from '../../api/generated/model'
import { useSignedFormsRetrieve } from '../../api/generated/signed-forms/signed-forms'
import { useTreatmentRecordsRetrieve } from '../../api/generated/treatment-records/treatment-records'
import { useCurrentUser } from '../../auth/useMe'
import { formatDate, formatDateTime } from '../../lib/format'
import { SignedFormModal } from '../calendar/forms/SignedFormModal'
import { RecordSummary } from '../calendar/treatment/RecordSummary'
import { formBadge } from './treatments'

/** "Karty i zabiegi" on the client card (TRT-8). Opening a form or a record is logged, so the
 * lists have only names and days. */
export function ClientTreatments({ client }: { client: Client }) {
  const me = useCurrentUser()
  return (
    <Stack>
      {me.permissions.includes('treatment_records') && <FormsAndRecords client={client} />}
      {me.permissions.includes('remove_client_data') && <AccessLog client={client} />}
    </Stack>
  )
}

function FormsAndRecords({ client }: { client: Client }) {
  const { t } = useTranslation()
  const found = useClientsTreatmentsRetrieve(client.id, {
    query: { meta: { errorHandledInline: true } },
  })
  const [form, setForm] = useState<ClientFormRow>()
  const [record, setRecord] = useState<ClientRecordRow>()

  if (found.isError) return <LoadFailed onRetry={() => void found.refetch()} />
  if (!found.data) return <Skeleton h={160} />
  const { forms, records } = found.data
  return (
    <SimpleGrid cols={{ base: 1, md: 2 }}>
      <Part title={t('clients.treatments.forms')} empty={forms.length === 0}>
        {forms.map((row) => {
          const badge = formBadge(row)
          return (
            <Row
              key={row.id}
              name={row.name}
              details={formatDate(row.signed_at)}
              onOpen={() => setForm(row)}
            >
              {badge && (
                <Badge color={badge.color} variant="light" tt="none">
                  {t(`clients.treatments.states.${badge.state}`, {
                    day: row.sealed_until ? formatDate(row.sealed_until) : '',
                  })}
                </Badge>
              )}
            </Row>
          )
        })}
      </Part>
      <Part title={t('clients.treatments.records')} empty={records.length === 0}>
        {records.map((row) => (
          <Row
            key={row.id}
            name={row.service}
            details={`${formatDate(row.starts_at)}, ${row.person}`}
            onOpen={() => setRecord(row)}
          />
        ))}
      </Part>
      {form && <FormOpener key={form.id} id={form.id} onClose={() => setForm(undefined)} />}
      {record && <RecordModal key={record.id} row={record} onClose={() => setRecord(undefined)} />}
    </SimpleGrid>
  )
}

function Part({ title, empty, children }: { title: string; empty: boolean; children: ReactNode }) {
  const { t } = useTranslation()
  return (
    <Paper withBorder p="lg">
      <Title order={2} size="h4" mb="xs">
        {title}
      </Title>
      {empty ? (
        <Text size="sm" c="dimmed">
          {t('clients.treatments.empty')}
        </Text>
      ) : (
        children
      )}
    </Paper>
  )
}

type RowProps = { name: string; details: string; onOpen: () => void; children?: ReactNode }

function Row({ name, details, onOpen, children }: RowProps) {
  const { t } = useTranslation()
  return (
    <Group
      justify="space-between"
      wrap="nowrap"
      py="xs"
      style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}
    >
      <Stack gap={2} miw={0}>
        <Text fw={600} size="sm">
          {name}
        </Text>
        <Group gap="xs">
          <Text size="sm" c="dimmed">
            {details}
          </Text>
          {children}
        </Group>
      </Stack>
      <Button
        variant="default"
        size="xs"
        flex="none"
        aria-label={t('clients.treatments.openNamed', { name: `${name}, ${details}` })}
        onClick={onOpen}
      >
        {t('clients.treatments.open')}
      </Button>
    </Group>
  )
}

function FormOpener({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation()
  const form = useSignedFormsRetrieve(id, { query: { meta: { errorHandledInline: true } } })
  if (form.data) return <SignedFormModal form={form.data} opened onClose={onClose} />
  return (
    <Modal opened onClose={onClose} title={t('clients.treatments.forms')}>
      {form.isError ? <LoadFailed onRetry={() => void form.refetch()} /> : <Loader />}
    </Modal>
  )
}

function RecordModal({ row, onClose }: { row: ClientRecordRow; onClose: () => void }) {
  const { t } = useTranslation()
  const record = useTreatmentRecordsRetrieve(row.id, {
    query: { meta: { errorHandledInline: true } },
  })
  return (
    <Modal opened onClose={onClose} title={row.service}>
      {record.isError && <LoadFailed onRetry={() => void record.refetch()} />}
      {record.isPending && <Loader />}
      {record.data && (
        <Stack gap="xs">
          <Text size="sm" c="dimmed">
            {formatDate(row.starts_at)}, {row.person}
          </Text>
          <RecordSummary record={record.data} />
          {record.data.next_time && (
            <Text size="sm">
              <strong>{t('treatment.nextTime')}:</strong> {record.data.next_time}
            </Text>
          )}
        </Stack>
      )}
    </Modal>
  )
}

function AccessLog({ client }: { client: Client }) {
  const { t } = useTranslation()
  const [opened, state] = useDisclosure()
  const log = useClientsTreatmentsLogList(client.id, {
    query: { enabled: opened, meta: { errorHandledInline: true } },
  })
  const what = (row: Access) =>
    [t(`clients.treatments.kinds.${row.kind}`), row.name, row.day && formatDate(row.day)]
      .filter(Boolean)
      .join(', ')

  return (
    <Paper withBorder p="lg">
      <Group justify="space-between">
        <Stack gap={2}>
          <Title order={2} size="h4">
            {t('clients.treatments.log')}
          </Title>
          <Text size="sm" c="dimmed">
            {t('clients.treatments.logHint')}
          </Text>
        </Stack>
        <Button variant="default" size="xs" aria-expanded={opened} onClick={state.toggle}>
          {t(opened ? 'clients.treatments.hideLog' : 'clients.treatments.showLog')}
        </Button>
      </Group>
      {opened && log.isError && <LoadFailed onRetry={() => void log.refetch()} />}
      {opened && log.isPending && <Skeleton h={80} mt="md" />}
      {opened && log.data?.length === 0 && (
        <Text size="sm" mt="md">
          {t('clients.treatments.logEmpty')}
        </Text>
      )}
      {opened && log.data && log.data.length > 0 && (
        <Table.ScrollContainer minWidth={480} mt="md">
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('clients.treatments.when')}</Table.Th>
                <Table.Th>{t('clients.treatments.who')}</Table.Th>
                <Table.Th>{t('clients.treatments.what')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {log.data.map((row) => (
                <Table.Tr key={row.id}>
                  <Table.Td>{formatDateTime(row.opened_at)}</Table.Td>
                  <Table.Td>{row.person}</Table.Td>
                  <Table.Td>{what(row)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Anchor
        component={Link}
        to="/settings/forms"
        size="sm"
        mt="sm"
        display="block"
        w="fit-content"
      >
        {t('clients.treatments.toRetention')}
      </Anchor>
    </Paper>
  )
}

function LoadFailed({ onRetry }: { onRetry: () => void }) {
  const { t } = useTranslation()
  return (
    <Alert color="red">
      <Group justify="space-between">
        {t('clients.treatments.loadFailed')}
        <Button variant="white" color="red" size="xs" onClick={onRetry}>
          {t('common.retry')}
        </Button>
      </Group>
    </Alert>
  )
}
