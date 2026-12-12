import type {
  ContractTypeEnum,
  PayAgreement,
  PayrollEntry,
  PayStep,
  PayStepEnum,
} from '../../api/generated/model'
import { formatMoney, formatRate } from '../../lib/format'

/** Pay (PAY-1): how a month's calculation reads, and which contract applies when. */

/** What the salon adds on top of the gross; every other step is the person's own. */
const EMPLOYER_STEPS: ReadonlySet<PayStepEnum> = new Set([
  'pension_employer',
  'disability_employer',
  'accident_employer',
  'labour_fund',
  'fgsp',
  'employer_total',
  'cost',
])

/** Sums and results, shown in bold. */
export const TOTAL_STEPS: ReadonlySet<PayStepEnum> = new Set([
  'social_employee',
  'tax_advance',
  'net',
  'employer_total',
  'cost',
])

export function splitSteps(steps: readonly PayStep[]): { person: PayStep[]; salon: PayStep[] } {
  return {
    person: steps.filter((step) => !EMPLOYER_STEPS.has(step.key)),
    salon: steps.filter((step) => EMPLOYER_STEPS.has(step.key)),
  }
}

/** "9,76% × 4806,00 zł" for a step counted from a base. */
export function stepDetail(step: PayStep): string {
  if (step.base === null || step.rate === null) return ''
  return `${formatRate(step.rate)} × ${formatMoney(step.base)}`
}

/** The amount as the calculation uses it: the tax reduction is taken off. */
export function stepAmount(step: PayStep): string {
  return step.key === 'tax_reduction' ? formatMoney(`-${step.amount}`) : formatMoney(step.amount)
}

/** The contract valid on ``day`` ("2026-12-01"): the latest one from that day or before. */
export function agreementOn<T extends Pick<PayAgreement, 'valid_from'>>(
  rows: readonly T[],
  day: string,
): T | undefined {
  return [...rows]
    .filter((row) => row.valid_from <= day)
    .sort((first, second) => second.valid_from.localeCompare(first.valid_from))[0]
}

/** A payroll entry's contract type; empty without a contract on the month's first day. */
export function entryContract(entry: Pick<PayrollEntry, 'contract_type'>): ContractTypeEnum | null {
  return (entry.contract_type ?? null) as ContractTypeEnum | null
}
