import { Alert, Button, Center, Group, Loader, Modal, Stack, Text, TextInput } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconUserX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages, type ApiErrorMessages } from '../../api/client'
import {
  useClientsDataRemovalCreate,
  useClientsDataRemovalRetrieve,
} from '../../api/generated/clients/clients'
import type { Client, RemovalState } from '../../api/generated/model'
import { formatDate } from '../../lib/format'
import { todayInApp } from '../vouchers/vouchers'
import { clientName, isTypedName, nameToType } from './clients'

type Props = { opened: boolean; client: Client; onClose: () => void }

/** "Usuń dane klientki" (RODO-1): what goes and what stays, then her name typed to confirm. */
export function RemoveDataModal({ opened, client, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t('clients.removeData.title')}
      size="lg"
      fullScreen={isPhone}
    >
      <Content client={client} onClose={onClose} />
    </Modal>
  )
}

function Content({ client, onClose }: Omit<Props, 'opened'>) {
  const { t } = useTranslation()
  // Always read again: a visit may have been closed since the last time.
  const state = useClientsDataRemovalRetrieve(client.id, {
    query: { gcTime: 0, meta: { errorHandledInline: true } },
  })

  if (state.isPending) {
    return (
      <Center p="xl">
        <Loader />
      </Center>
    )
  }
  if (state.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('clients.removeData.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void state.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  const {
    planned_visits: planned,
    visits_to_check_out: toCheckOut,
    birth_date_needed: birthDateNeeded,
  } = state.data
  if (planned > 0 || toCheckOut > 0 || birthDateNeeded) {
    return (
      <Stack>
        <Alert color="orange" icon={<IconAlertTriangle size={20} />}>
          <Stack gap={4}>
            {planned > 0 && <Text>{t('clients.removeData.planned', { count: planned })}</Text>}
            {toCheckOut > 0 && (
              <Text>{t('clients.removeData.toCheckOut', { count: toCheckOut })}</Text>
            )}
            {birthDateNeeded && <Text>{t('clients.removeData.birthDateNeeded')}</Text>}
          </Stack>
        </Alert>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.close')}
          </Button>
        </Group>
      </Stack>
    )
  }
  return (
    <RemovalForm
      client={client}
      vouchers={state.data.unused_vouchers}
      packages={state.data.active_packages}
      sealed={state.data}
      onClose={onClose}
    />
  )
}

function RemovalForm({
  client,
  vouchers,
  packages,
  sealed,
  onClose,
}: {
  client: Client
  vouchers: RemovalState['unused_vouchers']
  packages: RemovalState['active_packages']
  sealed: Pick<RemovalState, 'sealed_forms' | 'sealed_until'>
  onClose: () => void
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [typed, setTyped] = useState('')
  const [requestedOn, setRequestedOn] = useState<string | null>(todayInApp)
  const [errors, setErrors] = useState<ApiErrorMessages>()
  const remove = useClientsDataRemovalCreate({ mutation: { meta: { errorHandledInline: true } } })

  const submit = () => {
    if (!requestedOn) return
    setErrors(undefined)
    remove.mutate(
      { id: client.id, data: { typed_name: typed, requested_on: requestedOn } },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('clients.removeData.done') })
          // Her name was also on visits, messages, vouchers and sales.
          void queryClient.invalidateQueries()
          onClose()
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          const known = messages.message ?? Object.values(messages.fields)[0]
          setErrors(known ? messages : { message: t('errors.generic'), fields: {} })
        },
      },
    )
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <Stack>
        <Alert color="red" icon={<IconAlertTriangle size={20} />}>
          <Text fw={600}>{t('clients.removeData.warning', { name: clientName(client) })}</Text>
        </Alert>
        <Stack gap={4}>
          <Text>{t('clients.removeData.goes')}</Text>
          <Text>{t('clients.removeData.stays')}</Text>
          <Text c="dimmed" size="sm">
            {t('clients.removeData.copyFirst')}
          </Text>
        </Stack>
        {vouchers.length > 0 && (
          <Alert color="orange">
            {t('clients.removeData.vouchers', {
              count: vouchers.length,
              codes: vouchers.join(', '),
            })}
          </Alert>
        )}
        {packages.length > 0 && (
          <Alert color="orange">
            {t('clients.removeData.packages', {
              count: packages.length,
              names: packages.join(', '),
            })}
          </Alert>
        )}
        {sealed.sealed_forms > 0 && sealed.sealed_until && (
          <Alert color="orange">
            {t('clients.removeData.sealed', {
              count: sealed.sealed_forms,
              day: formatDate(sealed.sealed_until),
            })}
          </Alert>
        )}
        <DatePickerInput
          label={t('clients.removeData.requestedOn')}
          description={t('clients.removeData.requestedOnHint')}
          valueFormat="DD.MM.YYYY"
          maxDate={todayInApp()}
          value={requestedOn}
          onChange={setRequestedOn}
          error={errors?.fields.requested_on}
          required
        />
        <TextInput
          label={t('clients.removeData.typeName', { name: nameToType(client) })}
          value={typed}
          onChange={(event) => setTyped(event.currentTarget.value)}
          error={errors?.fields.typed_name}
          autoComplete="off"
          required
        />
        {errors?.message && <Alert color="red">{errors.message}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            type="submit"
            color="red"
            leftSection={<IconUserX size={16} />}
            disabled={!requestedOn || !isTypedName(client, typed)}
            loading={remove.isPending}
          >
            {t('clients.removeData.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
