import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Collapse,
  Group,
  Loader,
  NumberInput,
  Paper,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { ContractTypeEnum, StaffMember } from '../../../api/generated/model'
import {
  usePayrollAgreementsCalculationRetrieve,
  usePayrollAgreementsCreate,
  usePayrollAgreementsList,
} from '../../../api/generated/payroll/payroll'
import { formatDay, formatMoney, formatMonth } from '../../../lib/format'
import { fromCents } from '../../../lib/money'
import { today } from '../../finance/recurring/schedule'
import { agreementOn } from '../../payroll/pay'
import { PaySteps } from '../../payroll/PaySteps'
import { centsOf } from '../../sales/checkout'

const KINDS: readonly ContractTypeEnum[] = ['employment', 'mandate', 'b2b']

/** Umowa (PAY-1): the person's contracts by date and this month's pay from them. */
export function PayAgreements({ person }: { person: StaffMember }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const rows = usePayrollAgreementsList({ staff_member: person.id })
  const day = today()
  const monthStart = `${day.slice(0, 8)}01`
  const current = agreementOn(rows.data ?? [], day)
  const hasMonthContract = Boolean(agreementOn(rows.data ?? [], monthStart))
  const calculation = usePayrollAgreementsCalculationRetrieve(
    { staff_member: person.id, month: day },
    { query: { enabled: hasMonthContract, meta: { errorHandledInline: true } } },
  )
  const [kind, setKind] = useState<ContractTypeEnum | null>(null)
  const [salary, setSalary] = useState<number | null | undefined>(undefined)
  const [validFrom, setValidFrom] = useState<string | null>(null)
  const [student, setStudent] = useState<boolean | null>(null)
  const [sickness, setSickness] = useState<boolean | null>(null)
  const [showSteps, setShowSteps] = useState(false)
  const [error, setError] = useState<string>()
  const save = usePayrollAgreementsCreate({ mutation: { meta: { errorHandledInline: true } } })

  // The form starts from the current contract; a change applies from next month by default.
  const chosenKind = kind ?? current?.contract_type ?? 'employment'
  const chosenSalary = salary === undefined ? centsOf(current?.gross_salary ?? '') : salary
  const nextMonth = dayjs(monthStart).add(1, 'month').format('YYYY-MM-DD')
  const chosenFrom = validFrom ?? (current ? nextMonth : monthStart)
  const mandate = chosenKind === 'mandate'
  const chosenStudent = mandate && (student ?? current?.student_under_26 ?? false)
  const chosenSickness = mandate && (sickness ?? current?.sickness_insurance ?? false)
  const sorted = [...(rows.data ?? [])].sort((first, second) =>
    second.valid_from.localeCompare(first.valid_from),
  )

  const submit = () => {
    setError(undefined)
    save.mutate(
      {
        data: {
          staff_member: person.id,
          contract_type: chosenKind,
          gross_salary: fromCents(chosenSalary ?? 0),
          valid_from: chosenFrom,
          student_under_26: chosenStudent,
          sickness_insurance: chosenSickness,
        },
      },
      {
        onSuccess: () => {
          notifications.show({ color: 'green', message: t('payroll.agreements.saved') })
          setKind(null)
          setSalary(undefined)
          setValidFrom(null)
          setStudent(null)
          setSickness(null)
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
    <Stack gap="md">
      <Text size="sm" c="dimmed">
        {t('payroll.agreements.intro')}
      </Text>

      {sorted.length === 0 ? (
        <Alert color="gray">{t('payroll.agreements.empty')}</Alert>
      ) : (
        <Stack gap={6}>
          {sorted.map((row) => (
            <Group
              key={row.id}
              justify="space-between"
              wrap="nowrap"
              style={row === current || row.valid_from > day ? undefined : { opacity: 0.6 }}
            >
              <div>
                <Text size="sm" fw={600}>
                  {t(`payroll.contract.${row.contract_type}`)} ·{' '}
                  {t('payroll.agreements.salary', { amount: formatMoney(row.gross_salary ?? '0') })}
                </Text>
                {(row.student_under_26 || row.sickness_insurance) && (
                  <Text size="xs" c="dimmed">
                    {[
                      row.student_under_26 && t('payroll.agreements.student'),
                      row.sickness_insurance && t('payroll.agreements.sickness'),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </Text>
                )}
              </div>
              {row === current ? (
                <Badge color="teal" variant="light">
                  {t('payroll.agreements.current')}
                </Badge>
              ) : (
                <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
                  {t('payroll.agreements.from', { date: formatDay(row.valid_from) })}
                </Text>
              )}
            </Group>
          ))}
        </Stack>
      )}

      <Paper withBorder p="sm" radius="md">
        <Stack gap="sm">
          <Text fw={600}>{t('payroll.agreements.setTitle')}</Text>
          <SegmentedControl
            fullWidth
            value={chosenKind}
            onChange={(value) => setKind(value as ContractTypeEnum)}
            data={KINDS.map((value) => ({ value, label: t(`payroll.contract.${value}`) }))}
          />
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            <NumberInput
              label={t('payroll.agreements.gross')}
              description={t('payroll.agreements.grossHint')}
              value={chosenSalary === null ? '' : chosenSalary / 100}
              onChange={(value) => setSalary(centsOf(value))}
              min={0}
              decimalScale={2}
              decimalSeparator=","
              hideControls
            />
            <DatePickerInput
              label={t('payroll.agreements.validFrom')}
              description={t('payroll.agreements.validFromHint')}
              valueFormat="DD.MM.YYYY"
              value={chosenFrom}
              onChange={(value) => setValidFrom(value)}
            />
          </SimpleGrid>
          {mandate && (
            <Group gap="lg">
              <Checkbox
                label={t('payroll.agreements.studentLabel')}
                checked={chosenStudent}
                onChange={(event) => setStudent(event.currentTarget.checked)}
              />
              <Checkbox
                label={t('payroll.agreements.sicknessLabel')}
                checked={chosenSickness}
                disabled={chosenStudent}
                onChange={(event) => setSickness(event.currentTarget.checked)}
              />
            </Group>
          )}
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="flex-end">
            <Button onClick={submit} loading={save.isPending} disabled={chosenSalary === null}>
              {t('payroll.agreements.save')}
            </Button>
          </Group>
        </Stack>
      </Paper>

      <Paper withBorder p="sm" radius="md">
        <Stack gap="sm">
          <Text fw={600}>
            {t('payroll.calculation.title', { month: formatMonth(day.slice(0, 7)) })}
          </Text>
          {!hasMonthContract || calculation.isError ? (
            <Text size="sm" c="dimmed">
              {t('payroll.calculation.noContract')}
            </Text>
          ) : calculation.data ? (
            <>
              <SimpleGrid cols={3} spacing="xs">
                <Figure label={t('payroll.calculation.gross')} value={calculation.data.gross} />
                <Figure label={t('payroll.steps.net')} value={calculation.data.net} />
                <Figure label={t('payroll.steps.cost')} value={calculation.data.cost} />
              </SimpleGrid>
              <Button
                variant="subtle"
                size="xs"
                onClick={() => setShowSteps((open) => !open)}
                style={{ alignSelf: 'flex-start' }}
              >
                {showSteps ? t('payroll.calculation.hide') : t('payroll.calculation.show')}
              </Button>
              <Collapse expanded={showSteps}>
                <PaySteps
                  pay={{ ...calculation.data, contract: calculation.data.agreement.contract_type }}
                />
              </Collapse>
              <Text size="xs" c="dimmed">
                {t('payroll.calculation.note')}
              </Text>
            </>
          ) : (
            <Loader size="sm" />
          )}
        </Stack>
      </Paper>
    </Stack>
  )
}

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={700}>{formatMoney(value)}</Text>
    </div>
  )
}
