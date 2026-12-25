import {
  Alert,
  Button,
  CloseButton,
  Group,
  Loader,
  NumberInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { PayrollEntry } from '../../api/generated/model'
import {
  usePayrollEntriesPartialUpdate,
  usePayrollEntriesServicesList,
} from '../../api/generated/payroll/payroll'
import { formatDay, formatMoney, formatRate } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { entryContract } from './pay'
import { PaySteps } from './PaySteps'

type Props = { entry: PayrollEntry; canCorrect: boolean; onClose: () => void }

/** One person's pay in the month (mockup "Wynagrodzenia"): the calculation, corrections and
 * the services the commission comes from. */
export function EntryDetails({ entry, canCorrect, onClose }: Props) {
  const { t } = useTranslation()
  const services = usePayrollEntriesServicesList(entry.id)
  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div>
          <Text fw={700} size="lg">
            {entry.staff_member_name}
          </Text>
          <Text size="sm" c="dimmed">
            <ContractLabel entry={entry} />
          </Text>
        </div>
        <CloseButton aria-label={t('common.close')} onClick={onClose} />
      </Group>

      <Text fw={600}>{t('payroll.month.calculation')}</Text>
      <PaySteps
        pay={{
          ...entry,
          net: entry.calculated_net,
          contract: entryContract(entry),
        }}
      />
      <Corrections key={entry.id} entry={entry} editable={canCorrect} />

      <Text fw={600} mt="xs">
        {t('payroll.month.services', { count: entry.services_count })}
      </Text>
      {services.isPending ? (
        <Loader size="sm" />
      ) : (services.data ?? []).length === 0 ? (
        <Text size="sm" c="dimmed">
          {t('payroll.month.noServices')}
        </Text>
      ) : (
        <Stack gap={4}>
          {services.data?.map((item, index) => (
            <Group key={`${item.date}-${index}`} gap="sm" wrap="nowrap" justify="space-between">
              <Text size="sm" c="dimmed" w={80} style={{ flexShrink: 0 }}>
                {formatDay(item.date)}
              </Text>
              <Text size="sm" style={{ flex: 1 }} truncate>
                {item.kind === 'addon' && '+ '}
                {item.name}
              </Text>
              <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
                {formatMoney(item.price)} × {formatRate(item.commission_rate)}
              </Text>
              <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
                {formatMoney(item.commission_amount)}
              </Text>
            </Group>
          ))}
        </Stack>
      )}
      <Text size="xs" c="dimmed">
        {t('payroll.month.rateRule')}
      </Text>
    </Stack>
  )
}

type Field = 'zus_correction' | 'tax_correction' | 'net_correction'
const FIELDS: { field: Field; calculated: keyof PayrollEntry }[] = [
  { field: 'zus_correction', calculated: 'calculated_zus' },
  { field: 'tax_correction', calculated: 'calculated_tax' },
  { field: 'net_correction', calculated: 'calculated_net' },
]

/** Corrections replace a calculated amount, e.g. from the accountant's payroll list. */
function Corrections({ entry, editable }: { entry: PayrollEntry; editable: boolean }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const cents = (value: string | null | undefined) => (value ? centsOf(value) : null)
  const [values, setValues] = useState<Record<Field, number | null>>({
    zus_correction: cents(entry.zus_correction),
    tax_correction: cents(entry.tax_correction),
    net_correction: cents(entry.net_correction),
  })
  const [other, setOther] = useState<number | null>(cents(entry.other))
  const [note, setNote] = useState(entry.correction_note ?? '')
  const [error, setError] = useState<string>()
  const save = usePayrollEntriesPartialUpdate({ mutation: { meta: { errorHandledInline: true } } })

  if (!editable) {
    if (!entry.is_corrected) return null
    return (
      <Alert color="orange" title={t('payroll.month.corrected')}>
        {entry.correction_note}
      </Alert>
    )
  }

  const money = (value: number | null) => (value === null ? null : fromCents(value))
  const submit = (clear = false) => {
    setError(undefined)
    save.mutate(
      {
        id: entry.id,
        data: clear
          ? {
              zus_correction: null,
              tax_correction: null,
              net_correction: null,
              other: '0.00',
              correction_note: '',
            }
          : {
              zus_correction: money(values.zus_correction),
              tax_correction: money(values.tax_correction),
              net_correction: money(values.net_correction),
              other: fromCents(other ?? 0),
              correction_note: note.trim(),
            },
      },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('payroll.month.correctionSaved') })
          if (clear) {
            setValues({ zus_correction: null, tax_correction: null, net_correction: null })
            setOther(null)
            setNote('')
          }
          void queryClient.invalidateQueries({
            predicate: (query) => String(query.queryKey[0]).startsWith('/api/payroll/'),
          })
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Stack gap="xs" mt="xs">
      <Text fw={600}>{t('payroll.month.corrections')}</Text>
      <SimpleGrid cols={2} spacing="xs">
        {FIELDS.map(({ field, calculated }) => (
          <NumberInput
            key={field}
            label={t(`payroll.month.fields.${field}`)}
            placeholder={formatMoney(String(entry[calculated]))}
            value={values[field] === null ? '' : values[field] / 100}
            onChange={(value) => setValues((current) => ({ ...current, [field]: centsOf(value) }))}
            min={0}
            decimalScale={2}
            decimalSeparator=","
            hideControls
            size="xs"
          />
        ))}
        <NumberInput
          label={t('payroll.month.fields.other')}
          value={other === null || other === 0 ? '' : other / 100}
          onChange={(value) => setOther(centsOf(value))}
          min={0}
          decimalScale={2}
          decimalSeparator=","
          hideControls
          size="xs"
        />
      </SimpleGrid>
      <TextInput
        label={t('payroll.month.fields.note')}
        placeholder={t('payroll.month.notePlaceholder')}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
        size="xs"
      />
      {error && <Alert color="red">{error}</Alert>}
      <Group gap="xs">
        <Button size="xs" onClick={() => submit()} loading={save.isPending}>
          {t('payroll.month.saveCorrection')}
        </Button>
        {entry.is_corrected && (
          <Button size="xs" variant="default" onClick={() => submit(true)}>
            {t('payroll.month.clearCorrection')}
          </Button>
        )}
      </Group>
    </Stack>
  )
}

/** "Umowa o pracę", "Umowa zlecenie · student do 26 lat" or "Bez umowy". */
export function ContractLabel({ entry }: { entry: PayrollEntry }) {
  const { t } = useTranslation()
  const contract = entryContract(entry)
  if (contract === null) return <>{t('payroll.month.noContract')}</>
  const name = t(`payroll.contract.${contract}`)
  return <>{entry.student_under_26 ? `${name} · ${t('payroll.agreements.student')}` : name}</>
}
