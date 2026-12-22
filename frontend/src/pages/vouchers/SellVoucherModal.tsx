import {
  Alert,
  Button,
  Chip,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { Sale, SaleMethodEnum } from '../../api/generated/model'
import { useSalesCreate, useSalesSettingsRetrieve } from '../../api/generated/sales/sales'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useCurrentUser } from '../../auth/useMe'
import { formatMoney, formatPrice } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { staffName } from '../calendar/calendar'
import { centsOf } from '../sales/checkout'
import { ClientPicker, type PickedClient } from '../sales/ClientPicker'
import { type Recipient, RecipientField } from './RecipientField'
import { defaultValidUntil, hasFullName, normaliseCode, todayInApp } from './vouchers'

type Props = { opened: boolean; onClose: () => void; onSold?: (sale: Sale) => void }

const METHODS: readonly SaleMethodEnum[] = ['card', 'cash', 'blik', 'transfer']

/** Sprzedaj voucher (VCH-1, mockup "Vouchery"): a sale with one voucher item. */
export function SellVoucherModal({ opened, onClose, onSold }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal opened={opened} onClose={onClose} title={t('vouchers.sell.title')} fullScreen={isPhone}>
      {opened && (
        <SellForm
          onCancel={onClose}
          onSold={(sale) => {
            onClose()
            onSold?.(sale)
          }}
        />
      )}
    </Modal>
  )
}

function SellForm({ onCancel, onSold }: { onCancel: () => void; onSold: (sale: Sale) => void }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const settings = useSalesSettingsRetrieve()
  const services = useServicesList()
  const staff = useStaffMembersList()
  const create = useSalesCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [kind, setKind] = useState<'amount' | 'service'>('amount')
  const [amount, setAmount] = useState<number | null>(null)
  const [service, setService] = useState<number | null>(null)
  const [buyer, setBuyer] = useState<PickedClient | null>(null)
  const [recipient, setRecipient] = useState<Recipient>({ name: '', client: null })
  const [validUntil, setValidUntil] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [method, setMethod] = useState<SaleMethodEnum>('card')
  const [receivedBy, setReceivedBy] = useState<number | null>(me.staff_member)
  const [error, setError] = useState<string>()

  const chosen = services.data?.find((entry) => entry.id === service)
  // A service with a price range has no single price, so its voucher value is typed.
  const serviceCents = chosen && !chosen.price_max ? centsOf(chosen.price) : null
  const valueCents = kind === 'amount' ? amount : (serviceCents ?? amount)
  const defaultEnd = settings.data
    ? defaultValidUntil(todayInApp(), settings.data.voucher_validity_months ?? 12)
    : null
  const end = validUntil ?? defaultEnd
  const ready = Boolean(
    valueCents &&
    valueCents > 0 &&
    (kind === 'amount' || chosen) &&
    end &&
    hasFullName(recipient.name),
  )

  const sell = () => {
    if (!valueCents || !end) return
    setError(undefined)
    const value = fromCents(valueCents)
    create.mutate(
      {
        data: {
          client: buyer?.id ?? null,
          received_by: receivedBy,
          items: [
            {
              kind: 'voucher',
              service: kind === 'service' ? service : null,
              list_price: value,
              voucher_code: normaliseCode(code),
              valid_until: end,
              recipient_name: recipient.name.trim(),
              recipient: recipient.client,
            },
          ],
          payments: [{ method, amount: value }],
        },
      },
      {
        onSuccess: (sale) => {
          notifications.show({
            color: 'green',
            message: t('vouchers.sell.sold', { amount: formatMoney(sale.total) }),
          })
          void queryClient.invalidateQueries({
            predicate: (query) => {
              const key = String(query.queryKey[0])
              return key.startsWith('/api/vouchers/') || key.startsWith('/api/finance/')
            },
          })
          onSold(sale)
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Stack gap="md">
      <SegmentedControl
        fullWidth
        value={kind}
        onChange={(value) => setKind(value as 'amount' | 'service')}
        data={[
          { value: 'amount', label: t('vouchers.sell.amountKind') },
          { value: 'service', label: t('vouchers.sell.serviceKind') },
        ]}
      />
      {kind === 'service' && (
        <Select
          label={t('vouchers.sell.service')}
          searchable
          data={(services.data ?? [])
            .filter((entry) => !entry.is_archived)
            .map((entry) => ({
              value: String(entry.id),
              label: `${entry.name} · ${formatPrice(entry.price, entry.price_max)}`,
            }))}
          value={service === null ? null : String(service)}
          onChange={(value) => setService(value ? Number(value) : null)}
        />
      )}
      {(kind === 'amount' || (chosen && serviceCents === null)) && (
        <NumberInput
          label={t('vouchers.sell.amount')}
          placeholder={t('vouchers.sell.amountPlaceholder')}
          value={amount === null ? '' : amount / 100}
          onChange={(value) => setAmount(centsOf(value))}
          min={0}
          decimalScale={2}
          decimalSeparator=","
          hideControls
          data-autofocus
        />
      )}
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
        <ClientPicker label={t('vouchers.sell.buyer')} value={buyer} onChange={setBuyer} />
        <RecipientField
          label={t('vouchers.sell.recipient')}
          value={recipient}
          onChange={setRecipient}
        />
        <DatePickerInput
          label={t('vouchers.sell.validUntil')}
          valueFormat="DD.MM.YYYY"
          value={end}
          onChange={(value) => setValidUntil(value)}
        />
        <TextInput
          label={t('vouchers.sell.code')}
          description={t('vouchers.sell.codeHint')}
          value={code}
          onChange={(event) => setCode(event.currentTarget.value)}
          styles={{ input: { letterSpacing: 1, fontWeight: 700 } }}
        />
      </SimpleGrid>
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('checkout.payment')}
        </Text>
        <Chip.Group value={method} onChange={(value) => setMethod(value as SaleMethodEnum)}>
          <Group gap="xs" role="group" aria-label={t('checkout.payment')}>
            {METHODS.map((entry) => (
              <Chip key={entry} value={entry}>
                {t(`checkout.methods.${entry}`)}
              </Chip>
            ))}
          </Group>
        </Chip.Group>
      </Stack>
      <Select
        label={t('checkout.receivedBy')}
        data={(staff.data ?? [])
          .filter((person) => person.is_active)
          .map((person) => ({ value: String(person.id), label: staffName(person) }))}
        value={receivedBy === null ? null : String(receivedBy)}
        onChange={(value) => setReceivedBy(value ? Number(value) : null)}
        clearable
      />
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button onClick={sell} disabled={!ready} loading={create.isPending}>
          {valueCents
            ? t('vouchers.sell.save', { amount: formatMoney(fromCents(valueCents)) })
            : t('vouchers.sell.saveEmpty')}
        </Button>
      </Group>
    </Stack>
  )
}
