import dayjs from 'dayjs'
import type { TFunction } from 'i18next'

import type {
  CashDeskCategoryOption,
  CashDeskDay,
  CashDeskOption,
} from '../../../api/generated/model'
import { parseAmount, toCents } from '../../../lib/money'
import type { GroupedOptions } from '../expenses/categories'

/** Grosze of a typed amount; null when it is not an amount. */
export function typedCents(text: string): number | null {
  const amount = parseAmount(text)
  return amount === null ? null : toCents(amount)
}

/** Grosze of an API amount, which can be below zero ("-30.50"). */
export function apiCents(amount: string): number {
  return Math.round(Number(amount) * 100)
}

/** What to know before closing the day: visits not checked out, and visits still to come. */
export function openVisitTexts(
  t: TFunction,
  day: Pick<CashDeskDay, 'visits_to_close' | 'visits_ahead'>,
): string[] {
  return [
    ...(day.visits_to_close
      ? [t('finance.cashDesk.close.visitsToClose', { count: day.visits_to_close })]
      : []),
    ...(day.visits_ahead
      ? [t('finance.cashDesk.close.visitsAhead', { count: day.visits_ahead })]
      : []),
  ]
}

type ClosePreview = { expected: number | null; difference: number | null; takenOut: number | null }

/** What closing the day shows while the amounts are typed, in grosze (null until known). */
export function closePreview({
  opening,
  cashChange,
  counted,
  left,
}: {
  opening: number | null
  cashChange: string
  counted: string
  left: string
}): ClosePreview {
  const expected = opening === null ? null : opening + apiCents(cashChange)
  const countedCents = typedCents(counted)
  const leftCents = typedCents(left)
  return {
    expected,
    difference: expected === null || countedCents === null ? null : countedCents - expected,
    takenOut: countedCents === null || leftCents === null ? null : countedCents - leftCents,
  }
}

/** Missing cash is red, extra cash orange; a match has no colour. */
export function differenceColor(cents: number | null): string | undefined {
  if (cents === null || cents === 0) return undefined
  return cents < 0 ? 'red' : 'orange'
}

/** The list filter for the month of ``day`` ("2026-12-10"). */
export function monthOf(day: string): { date_after: string; date_before: string } {
  const start = dayjs(day).startOf('month')
  return {
    date_after: start.format('YYYY-MM-DD'),
    date_before: start.endOf('month').format('YYYY-MM-DD'),
  }
}

/** The categories of the cash desk under their group names, in the order they come in. */
export function categoryGroups(categories: readonly CashDeskCategoryOption[]): GroupedOptions {
  const groups: GroupedOptions = []
  for (const category of categories) {
    let group = groups.find((item) => item.group === category.group_name)
    if (!group) {
      group = { group: category.group_name, items: [] }
      groups.push(group)
    }
    group.items.push({ value: String(category.id), label: category.name })
  }
  return groups
}

/** Select data; an entry keeps its current choice even when it is no longer offered. */
export function optionItems(
  options: readonly CashDeskOption[],
  current?: { id: number | null | undefined; name: string | null | undefined },
) {
  const items = options.map((option) => ({ value: String(option.id), label: option.name }))
  if (current?.id != null && !options.some((option) => option.id === current.id)) {
    items.push({ value: String(current.id), label: current.name ?? String(current.id) })
  }
  return items
}
