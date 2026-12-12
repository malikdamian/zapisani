import {
  Alert,
  Badge,
  Button,
  CloseButton,
  Group,
  Loader,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { VoucherEvent } from '../../api/generated/model'
import {
  useVouchersPartialUpdate,
  useVouchersRetrieve,
  useVouchersVoidCreate,
} from '../../api/generated/vouchers/vouchers'
import { formatDay, formatMoney } from '../../lib/format'
import { eventSign, formatCode, STATUS_COLOR } from './vouchers'

type Props = { id: number; canManage: boolean; onClose: () => void }

/** A voucher's details (mockup "Vouchery"): balance, validity, buyer and its history. */
export function VoucherDetails({ id, canManage, onClose }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const voucher = useVouchersRetrieve(id)
  const [mode, setMode] = useState<'extend' | 'void' | null>(null)
  const [validUntil, setValidUntil] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string>()
  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/vouchers/'),
    })
  const done = (message: string) => {
    notifications.show({ color: 'green', message })
    setMode(null)
    setError(undefined)
    void refresh()
  }
  const failed = (problem: unknown) => {
    const messages = apiErrorMessages(problem)
    setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
  }
  const update = useVouchersPartialUpdate({ mutation: { meta: { errorHandledInline: true } } })
  const voidVoucher = useVouchersVoidCreate({ mutation: { meta: { errorHandledInline: true } } })

  if (voucher.isPending) return <Loader size="sm" />
  if (voucher.isError) return <Alert color="red">{t('vouchers.loadFailed')}</Alert>
  const data = voucher.data
  const open = data.status === 'active' || data.status === 'expired'

  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div>
          <Text fw={700} size="xl" style={{ letterSpacing: 1 }}>
            {formatCode(data.code)}
          </Text>
          <Text size="sm" c="dimmed">
            {data.kind === 'amount'
              ? t('vouchers.kindAmount', { value: formatMoney(data.value) })
              : t('vouchers.kindService', { service: data.service_name ?? '' })}
          </Text>
        </div>
        <Group gap="xs" wrap="nowrap">
          <Badge color={STATUS_COLOR[data.status]} variant="light">
            {t(`vouchers.status.${data.status}`)}
          </Badge>
          <CloseButton aria-label={t('common.close')} onClick={onClose} />
        </Group>
      </Group>
      <SimpleGrid cols={2} spacing="xs">
        <Figure label={t('vouchers.columns.balance')}>{formatMoney(data.balance)}</Figure>
        <Figure label={t('vouchers.columns.validUntil')}>{formatDay(data.valid_until)}</Figure>
      </SimpleGrid>
      <Text size="sm">
        {t('vouchers.boughtBy')} <strong>{data.buyer_name ?? '–'}</strong>
        {data.recipient_name && ` · ${t('vouchers.forWhom', { name: data.recipient_name })}`}
      </Text>
      {data.is_voided && data.void_reason && (
        <Text size="sm" c="red">
          {t('vouchers.voidedBecause', { reason: data.void_reason })}
        </Text>
      )}

      <Text fw={600} mt={4}>
        {t('vouchers.history.title')}
      </Text>
      <Stack gap={6}>
        {data.history.map((event, index) => (
          <Group
            key={`${event.kind}-${event.date}-${index}`}
            gap="sm"
            wrap="nowrap"
            align="flex-start"
            pb={6}
            style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}
          >
            <Text size="sm" c="dimmed" w={84} style={{ flexShrink: 0 }}>
              {formatDay(event.date)}
            </Text>
            <Text size="sm" style={{ flex: 1 }}>
              <EventText event={event} />
            </Text>
            {event.amount !== null && (
              <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
                {eventSign(event)}
                {formatMoney(String(Math.abs(Number(event.amount))))}
              </Text>
            )}
          </Group>
        ))}
      </Stack>

      {canManage && open && mode === null && (
        <Group gap="xs" mt={4}>
          <Button size="xs" variant="default" onClick={() => setMode('extend')}>
            {t('vouchers.extend')}
          </Button>
          <Button size="xs" variant="outline" color="red" onClick={() => setMode('void')}>
            {t('vouchers.void')}
          </Button>
        </Group>
      )}
      {mode === 'extend' && (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <DatePickerInput
              label={t('vouchers.columns.validUntil')}
              valueFormat="DD.MM.YYYY"
              value={validUntil ?? data.valid_until}
              onChange={(value) => setValidUntil(value)}
            />
            <Group gap="xs">
              <Button
                size="xs"
                loading={update.isPending}
                disabled={!validUntil || validUntil === data.valid_until}
                onClick={() =>
                  validUntil &&
                  update.mutate(
                    { id, data: { valid_until: validUntil } },
                    { onSuccess: () => done(t('vouchers.extended')), onError: failed },
                  )
                }
              >
                {t('common.save')}
              </Button>
              <Button size="xs" variant="default" onClick={() => setMode(null)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Paper>
      )}
      {mode === 'void' && (
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <Text size="sm">{t('vouchers.voidHint')}</Text>
            <TextInput
              aria-label={t('vouchers.voidReason')}
              placeholder={t('vouchers.voidReason')}
              value={reason}
              onChange={(event) => setReason(event.currentTarget.value)}
            />
            <Group gap="xs">
              <Button
                size="xs"
                color="red"
                disabled={!reason.trim()}
                loading={voidVoucher.isPending}
                onClick={() =>
                  voidVoucher.mutate(
                    { id, data: { reason: reason.trim() } },
                    { onSuccess: () => done(t('vouchers.voided')), onError: failed },
                  )
                }
              >
                {t('vouchers.void')}
              </Button>
              <Button size="xs" variant="default" onClick={() => setMode(null)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Paper>
      )}
      {error && <Alert color="red">{error}</Alert>}
    </Stack>
  )
}

function EventText({ event }: { event: VoucherEvent }) {
  const { t } = useTranslation()
  if (event.kind === 'sold') {
    const methods = event.methods.map((method) => t(`checkout.methods.${method}`)).join(', ')
    return <>{t('vouchers.history.sold', { methods })}</>
  }
  if (event.kind === 'added') return <>{t('vouchers.history.added')}</>
  if (event.kind === 'voided') return <>{t('vouchers.history.voided', { reason: event.reason })}</>
  return <>{[event.services.join(', '), event.people.join(', ')].filter(Boolean).join(' · ')}</>
}

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Paper bg="gray.0" p="xs" radius="md">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={700} size="lg">
        {children}
      </Text>
    </Paper>
  )
}
