import { Alert, Button, Group, Modal, Stack, Text } from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  useClientsHealthConsentRetrieve,
  useClientsHealthConsentWithdraw,
} from '../../api/generated/clients/clients'
import type { Client } from '../../api/generated/model'
import { formatDate } from '../../lib/format'
import { todayInApp } from '../vouchers/vouchers'
import { useRefreshClients } from './queries'

/** The consent to store health information, which she gives with every signed form. */
export function HealthConsent({ client, canManage }: { client: Client; canManage: boolean }) {
  const { t } = useTranslation()
  const [opened, state] = useDisclosure()
  const consent = useClientsHealthConsentRetrieve(client.id, {
    query: { meta: { errorHandledInline: true } },
  })
  if (!consent.data?.signed_on) return null
  const { signed_on: signedOn, withdrawn_on: withdrawnOn, recorded_by: recordedBy } = consent.data

  return (
    <Group
      justify="space-between"
      mt="sm"
      pt="sm"
      style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}
    >
      <Stack gap={0}>
        <Text size="sm" fw={600}>
          {t('clients.healthConsent.title')}
        </Text>
        <Text size="sm" c={withdrawnOn ? 'red.8' : 'dimmed'}>
          {withdrawnOn
            ? t('clients.healthConsent.withdrawn', {
                day: formatDate(withdrawnOn),
                person: recordedBy,
              })
            : t('clients.healthConsent.given', { day: formatDate(signedOn) })}
        </Text>
      </Stack>
      {canManage && !withdrawnOn && (
        <Button variant="default" size="xs" onClick={state.open}>
          {t('clients.healthConsent.withdraw')}
        </Button>
      )}
      <Modal opened={opened} onClose={state.close} title={t('clients.healthConsent.modalTitle')}>
        <WithdrawForm client={client} signedOn={signedOn} onClose={state.close} />
      </Modal>
    </Group>
  )
}

type FormProps = { client: Client; signedOn: string; onClose: () => void }

function WithdrawForm({ client, signedOn, onClose }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const [day, setDay] = useState<string | null>(todayInApp)
  const withdraw = useClientsHealthConsentWithdraw({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('clients.healthConsent.saved') })
        void refresh()
        onClose()
      },
    },
  })
  const { message, fields } = apiErrorMessages(withdraw.error)

  return (
    <Stack>
      <Text size="sm">{t('clients.healthConsent.explain')}</Text>
      <DatePickerInput
        label={t('clients.healthConsent.day')}
        valueFormat="DD.MM.YYYY"
        minDate={signedOn}
        maxDate={todayInApp()}
        value={day}
        onChange={setDay}
        error={fields.withdrawn_on}
        required
      />
      {withdraw.isError && !fields.withdrawn_on && (
        <Alert color="red">{message ?? t('errors.generic')}</Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          loading={withdraw.isPending}
          disabled={!day}
          onClick={() => day && withdraw.mutate({ id: client.id, data: { withdrawn_on: day } })}
        >
          {t('clients.healthConsent.save')}
        </Button>
      </Group>
    </Stack>
  )
}
