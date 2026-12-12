import {
  Alert,
  Button,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import { useServicesList } from '../../api/generated/services/services'
import { useVouchersCreate } from '../../api/generated/vouchers/vouchers'
import { fromCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { ClientPicker, type PickedClient } from '../sales/ClientPicker'
import { normaliseCode } from './vouchers'

type Props = { opened: boolean; onClose: () => void }

/** Dodaj istniejący (papierowy): a voucher sold before the switch-over, with no revenue. */
export function PaperVoucherModal({ opened, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal opened={opened} onClose={onClose} title={t('vouchers.paper.title')} fullScreen={isPhone}>
      {opened && <PaperForm onDone={onClose} />}
    </Modal>
  )
}

function PaperForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const services = useServicesList()
  const create = useVouchersCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [kind, setKind] = useState<'amount' | 'service'>('amount')
  const [code, setCode] = useState('')
  const [value, setValue] = useState<number | null>(null)
  const [balance, setBalance] = useState<number | null>(null)
  const [service, setService] = useState<number | null>(null)
  const [validUntil, setValidUntil] = useState<string | null>(null)
  const [buyer, setBuyer] = useState<PickedClient | null>(null)
  const [recipient, setRecipient] = useState('')
  const [errors, setErrors] = useState<string[]>([])

  const ready = Boolean(
    normaliseCode(code) && value && validUntil && (kind === 'amount' || service !== null),
  )
  const save = () => {
    if (!value || !validUntil) return
    setErrors([])
    create.mutate(
      {
        data: {
          code: normaliseCode(code),
          kind,
          value: fromCents(value),
          balance: balance === null ? undefined : fromCents(balance),
          service: kind === 'service' ? service : null,
          valid_until: validUntil,
          buyer: buyer?.id ?? null,
          recipient_name: recipient.trim(),
        },
      },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('vouchers.paper.saved') })
          void queryClient.invalidateQueries({
            predicate: (query) => String(query.queryKey[0]).startsWith('/api/vouchers/'),
          })
          onDone()
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          const all = [messages.message, ...Object.values(messages.fields)].filter(
            (message): message is string => Boolean(message),
          )
          setErrors(all.length ? all : [t('errors.generic')])
        },
      },
    )
  }

  const amountInput = {
    min: 0,
    decimalScale: 2,
    decimalSeparator: ',',
    hideControls: true,
  } as const
  return (
    <Stack gap="md">
      <SegmentedControl
        fullWidth
        value={kind}
        onChange={(next) => setKind(next as 'amount' | 'service')}
        data={[
          { value: 'amount', label: t('vouchers.sell.amountKind') },
          { value: 'service', label: t('vouchers.sell.serviceKind') },
        ]}
      />
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
        <TextInput
          label={t('vouchers.paper.code')}
          required
          value={code}
          onChange={(event) => setCode(event.currentTarget.value)}
          styles={{ input: { letterSpacing: 1, fontWeight: 700 } }}
          data-autofocus
        />
        <DatePickerInput
          label={t('vouchers.sell.validUntil')}
          valueFormat="DD.MM.YYYY"
          required
          value={validUntil}
          onChange={(next) => setValidUntil(next)}
        />
        {kind === 'service' && (
          <Select
            label={t('vouchers.sell.service')}
            searchable
            data={(services.data ?? [])
              .filter((entry) => !entry.is_archived)
              .map((entry) => ({ value: String(entry.id), label: entry.name }))}
            value={service === null ? null : String(service)}
            onChange={(next) => setService(next ? Number(next) : null)}
          />
        )}
        <NumberInput
          label={t('vouchers.paper.value')}
          required
          value={value === null ? '' : value / 100}
          onChange={(next) => setValue(centsOf(next))}
          {...amountInput}
        />
        <NumberInput
          label={t('vouchers.paper.balance')}
          description={t('vouchers.paper.balanceHint')}
          value={balance === null ? '' : balance / 100}
          onChange={(next) => setBalance(centsOf(next))}
          {...amountInput}
        />
        <ClientPicker label={t('vouchers.sell.buyer')} value={buyer} onChange={setBuyer} />
        <TextInput
          label={t('vouchers.sell.recipient')}
          value={recipient}
          onChange={(event) => setRecipient(event.currentTarget.value)}
        />
      </SimpleGrid>
      {errors.map((message) => (
        <Alert key={message} color="red">
          {message}
        </Alert>
      ))}
      <Group justify="flex-end">
        <Button variant="default" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button onClick={save} disabled={!ready} loading={create.isPending}>
          {t('vouchers.paper.save')}
        </Button>
      </Group>
    </Stack>
  )
}
