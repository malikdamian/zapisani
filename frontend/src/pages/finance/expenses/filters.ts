import dayjs from 'dayjs'

import type { FinanceExpensesListParams, PaymentMethodEnum } from '../../../api/generated/model'
import { PaymentMethodEnum as PaymentMethods } from '../../../api/generated/model'
import { APP_TIME_ZONE } from '../../../lib/format'

export type ExpenseFilters = {
  /** YYYY-MM */
  month: string
  /** "g:<group id>" or "c:<category id>" */
  category: string | null
  paymentMethod: PaymentMethodEnum | null
  search: string
  showArchived: boolean
}

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/
const CATEGORY = /^[gc]:\d+$/

export function currentMonth(now: Date = new Date()): string {
  return dayjs(now).tz(APP_TIME_ZONE).format('YYYY-MM')
}

export function shiftMonth(month: string, by: number): string {
  return dayjs(`${month}-01`).add(by, 'month').format('YYYY-MM')
}

/** The filters kept in the page address, so a reload or the back button keeps them. */
export function parseFilters(params: URLSearchParams, now?: Date): ExpenseFilters {
  const month = params.get('month') ?? ''
  const category = params.get('category') ?? ''
  const paymentMethod = params.get('payment') ?? ''
  return {
    month: MONTH.test(month) ? month : currentMonth(now),
    category: CATEGORY.test(category) ? category : null,
    paymentMethod: Object.values(PaymentMethods).includes(paymentMethod as PaymentMethodEnum)
      ? (paymentMethod as PaymentMethodEnum)
      : null,
    search: params.get('search') ?? '',
    showArchived: params.get('archived') === '1',
  }
}

export function filtersToSearchParams(filters: ExpenseFilters): URLSearchParams {
  const params = new URLSearchParams({ month: filters.month })
  if (filters.category) params.set('category', filters.category)
  if (filters.paymentMethod) params.set('payment', filters.paymentMethod)
  if (filters.search) params.set('search', filters.search)
  if (filters.showArchived) params.set('archived', '1')
  return params
}

export function apiParams(filters: ExpenseFilters): FinanceExpensesListParams {
  const start = dayjs(`${filters.month}-01`)
  const params: FinanceExpensesListParams = {
    date_after: start.format('YYYY-MM-DD'),
    date_before: start.endOf('month').format('YYYY-MM-DD'),
  }
  if (!filters.showArchived) params.is_archived = false
  const [kind, id] = filters.category?.split(':') ?? []
  if (kind === 'g') params.group = Number(id)
  if (kind === 'c') params.category = Number(id)
  if (filters.paymentMethod) params.payment_method = filters.paymentMethod
  if (filters.search.trim()) params.search = filters.search.trim()
  return params
}
