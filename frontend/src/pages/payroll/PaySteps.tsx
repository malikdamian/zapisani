import { Group, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { ContractTypeEnum, PayStep } from '../../api/generated/model'
import { formatMoney } from '../../lib/format'
import { splitSteps, stepAmount, stepDetail, TOTAL_STEPS } from './pay'

/** A month's pay figures, from a person's calculation or a payroll entry. */
export type PayFigures = {
  steps: readonly PayStep[]
  gross: string
  base_salary: string
  commission: string
  net: string
  contract: ContractTypeEnum | null
}

/** A month's pay step by step: what the person pays from the gross, then what the salon adds. */
export function PaySteps({ pay }: { pay: PayFigures }) {
  const { t } = useTranslation()
  const { person, salon } = splitSteps(pay.steps)
  const commission = Number(pay.commission) > 0
  return (
    <Stack gap={6}>
      <Line
        label={t('payroll.calculation.gross')}
        detail={
          commission
            ? t('payroll.calculation.grossDetail', {
                base: formatMoney(pay.base_salary),
                commission: formatMoney(pay.commission),
              })
            : ''
        }
        amount={formatMoney(pay.gross)}
        bold
      />
      {person.length === 0 ? (
        <>
          <Text size="sm" c="dimmed">
            {pay.contract === 'b2b'
              ? t('payroll.calculation.b2b')
              : pay.contract === null
                ? t('payroll.calculation.noContractPay')
                : t('payroll.calculation.student')}
          </Text>
          <Line label={t('payroll.steps.net')} amount={formatMoney(pay.net)} bold />
        </>
      ) : (
        person.map((step) => (
          <Line
            key={step.key}
            label={t(`payroll.steps.${step.key}`)}
            detail={stepDetail(step)}
            amount={stepAmount(step)}
            bold={TOTAL_STEPS.has(step.key)}
          />
        ))
      )}
      {salon.length > 0 && (
        <>
          <Text size="xs" fw={700} c="dimmed" tt="uppercase" mt="sm">
            {t('payroll.calculation.salonAdds')}
          </Text>
          {salon.map((step) => (
            <Line
              key={step.key}
              label={t(`payroll.steps.${step.key}`)}
              detail={stepDetail(step)}
              amount={stepAmount(step)}
              bold={TOTAL_STEPS.has(step.key)}
            />
          ))}
        </>
      )}
    </Stack>
  )
}

type LineProps = { label: string; detail?: string; amount: string; bold?: boolean }

function Line({ label, detail, amount, bold }: LineProps) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="sm" align="flex-start">
      <div>
        <Text size="sm" fw={bold ? 700 : undefined}>
          {label}
        </Text>
        {detail && (
          <Text size="xs" c="dimmed">
            {detail}
          </Text>
        )}
      </div>
      <Text size="sm" fw={bold ? 700 : undefined} style={{ whiteSpace: 'nowrap' }}>
        {amount}
      </Text>
    </Group>
  )
}
