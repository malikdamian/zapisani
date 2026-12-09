import dayjs from 'dayjs'

import type { FinanceExpensesListParams, PaymentMethodEnum } from '../../../api/generated/model'
import { PaymentMethodEnum as PaymentMethods } from '../../../api/generated/model'
import { isMonth, monthFromParams } from '../month'

export type ExpenseFilters = {
  /** YYYY-MM */
  month: string
  /** YYYY-MM: the last month of a range that starts with ``month`` (links from the dashboard). */
  until: string | null
  /** "g:<group id>" or "c:<category id>" */
  category: string | null
  paymentMethod: PaymentMethodEnum | null
  search: string
  showArchived: boolean
}

const CATEGORY = /^[gc]:\d+$/

/** The filters kept in the page address, so a reload or the back button keeps them. */
export function parseFilters(params: URLSearchParams, now?: Date): ExpenseFilters {
  const category = params.get('category') ?? ''
  const paymentMethod = params.get('payment') ?? ''
  const month = monthFromParams(params, now)
  const until = params.get('until') ?? ''
  return {
    month,
    until: isMonth(until) && until > month ? until : null,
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
  if (filters.until) params.set('until', filters.until)
  if (filters.category) params.set('category', filters.category)
  if (filters.paymentMethod) params.set('payment', filters.paymentMethod)
  if (filters.search) params.set('search', filters.search)
  if (filters.showArchived) params.set('archived', '1')
  return params
}

export function apiParams(filters: ExpenseFilters): FinanceExpensesListParams {
  const params: FinanceExpensesListParams = {
    date_after: `${filters.month}-01`,
    date_before: dayjs(`${filters.until ?? filters.month}-01`)
      .endOf('month')
      .format('YYYY-MM-DD'),
  }
  if (!filters.showArchived) params.is_archived = false
  const [kind, id] = filters.category?.split(':') ?? []
  if (kind === 'g') params.group = Number(id)
  if (kind === 'c') params.category = Number(id)
  if (filters.paymentMethod) params.payment_method = filters.paymentMethod
  if (filters.search.trim()) params.search = filters.search.trim()
  return params
}
