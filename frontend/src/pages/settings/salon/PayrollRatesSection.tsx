import {
  Alert,
  Button,
  NumberInput,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
} from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { PatchedPayrollRatesRequest, PayrollRates } from '../../../api/generated/model'
import {
  getPayrollRatesListQueryKey,
  usePayrollRatesCreate,
  usePayrollRatesList,
  usePayrollRatesPartialUpdate,
} from '../../../api/generated/payroll/payroll'
import { today } from '../../finance/recurring/schedule'
import { LoadFailed, Section } from './Section'

type RateField = keyof PatchedPayrollRatesRequest

const GROUPS: { key: 'employee' | 'employer' | 'tax'; fields: RateField[] }[] = [
  { key: 'employee', fields: ['pension_employee', 'disability_employee', 'sickness_employee'] },
  {
    key: 'employer',
    fields: ['pension_employer', 'disability_employer', 'accident_employer', 'labour_fund', 'fgsp'],
  },
  {
    key: 'tax',
    fields: [
      'health',
      'tax_rate',
      'high_tax_rate',
      'tax_threshold',
      'tax_reduction',
      'employment_costs',
      'mandate_costs',
      'minimum_wage',
    ],
  },
]

const PERCENT_FIELDS: ReadonlySet<RateField> = new Set([
  'pension_employee',
  'disability_employee',
  'sickness_employee',
  'pension_employer',
  'disability_employer',
  'accident_employer',
  'labour_fund',
  'fgsp',
  'health',
  'tax_rate',
  'high_tax_rate',
  'mandate_costs',
])

/** Stawki płacowe (PAY-1): the year's ZUS, tax and minimum wage that pay is counted from. */
export function PayrollRatesSection() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const rows = usePayrollRatesList()
  const [year, setYear] = useState<number | null>(null)
  const refresh = () => queryClient.invalidateQueries({ queryKey: getPayrollRatesListQueryKey() })
  const create = usePayrollRatesCreate({
    mutation: {
      onSuccess: (row) => {
        setYear(row.year)
        notifications.show({
          color: 'green',
          message: t('payroll.rates.added', { year: row.year }),
        })
        void refresh()
      },
    },
  })
  const update = usePayrollRatesPartialUpdate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('payroll.rates.saved') })
        void refresh()
      },
    },
  })

  const years = [...(rows.data ?? [])].sort((first, second) => first.year - second.year)
  const currentYear = Number(today().slice(0, 4))
  const shown =
    years.find((row) => row.year === year) ??
    years.find((row) => row.year === currentYear) ??
    years.at(-1)
  const nextYear = (years.at(-1)?.year ?? currentYear) + 1

  return (
    <Section
      title={t('payroll.rates.title')}
      description={t('payroll.rates.description')}
      actions={
        <Button
          variant="default"
          size="xs"
          leftSection={<IconPlus size={16} />}
          loading={create.isPending}
          disabled={!rows.data}
          onClick={() => create.mutate({ data: { year: nextYear } })}
        >
          {t('payroll.rates.addYear', { year: nextYear })}
        </Button>
      }
    >
      {rows.isError ? (
        <LoadFailed onRetry={() => void rows.refetch()} />
      ) : (
        <Stack gap="md">
          <Alert color="yellow">{t('payroll.rates.accountant')}</Alert>
          {years.length > 1 && (
            <SegmentedControl
              value={String(shown?.year ?? '')}
              onChange={(value) => setYear(Number(value))}
              data={years.map((row) => String(row.year))}
              style={{ alignSelf: 'flex-start' }}
            />
          )}
          {shown &&
            GROUPS.map((group) => (
              <Stack key={group.key} gap={6}>
                <Text size="sm" fw={600}>
                  {t(`payroll.rates.groups.${group.key}`)}
                </Text>
                <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">
                  {group.fields.map((field) => (
                    <RateInput
                      key={`${shown.id}-${field}-${shown[field]}`}
                      row={shown}
                      field={field}
                      disabled={update.isPending}
                      onSave={(value) => update.mutate({ id: shown.id, data: { [field]: value } })}
                    />
                  ))}
                </SimpleGrid>
              </Stack>
            ))}
        </Stack>
      )}
    </Section>
  )
}

type RateInputProps = {
  row: PayrollRates
  field: RateField
  disabled: boolean
  onSave: (value: string) => void
}

function RateInput({ row, field, disabled, onSave }: RateInputProps) {
  const { t } = useTranslation()
  const percent = PERCENT_FIELDS.has(field)
  const saved = Number(row[field])
  return (
    <NumberInput
      label={t(`payroll.rates.fields.${field}`)}
      defaultValue={saved}
      min={0}
      max={percent ? 100 : undefined}
      decimalScale={2}
      decimalSeparator=","
      thousandSeparator=" "
      suffix={percent ? ' %' : ' zł'}
      hideControls
      disabled={disabled}
      onBlur={(event) => {
        const text = event.currentTarget.value.replace(/[^\d,]/g, '').replace(',', '.')
        const value = Number(text)
        if (text && Number.isFinite(value) && value !== saved && (!percent || value <= 100)) {
          onSave(value.toFixed(2))
        }
      }}
    />
  )
}
