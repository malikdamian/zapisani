import { useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  financeStaffCostsCreate,
  financeStaffCostsPartialUpdate,
  getFinanceStaffCostsMonthRetrieveQueryKey,
} from '../../../api/generated/finance/finance'
import type { StaffCostRow } from '../../../api/generated/model'
import type { AmountField } from './amounts'

/**
 * Saves one amount of a person's month: the first save creates the entry, later ones change it.
 *
 * Saves of one person run one after another, so two quick edits of a new row do not both try to
 * create the entry. Rejects with a message to show next to the field.
 */
export function useSaveStaffCost(month: string) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const queues = useRef(new Map<string, Promise<unknown>>())
  // Entries created here, until the refreshed month brings their ids.
  const created = useRef(new Map<string, number>())

  return (row: StaffCostRow, field: AmountField, amount: string): Promise<void> => {
    const key = `${month}:${row.staff_member.id}`
    const change = { [field]: amount } as Partial<Record<AmountField, string>>
    const save = async () => {
      const id = row.cost?.id ?? created.current.get(key)
      if (id !== undefined) {
        await financeStaffCostsPartialUpdate(id, change)
        return
      }
      const cost = await financeStaffCostsCreate({
        staff_member: row.staff_member.id,
        month,
        ...change,
      })
      created.current.set(key, cost.id)
    }
    const saved = (queues.current.get(key) ?? Promise.resolve()).catch(() => undefined).then(save)
    queues.current.set(key, saved)
    return saved
      .catch((error: unknown) => {
        const messages = apiErrorMessages(error)
        throw new Error(messages.fields[field] ?? messages.message ?? t('errors.generic'))
      })
      .then(() =>
        queryClient.invalidateQueries({ queryKey: getFinanceStaffCostsMonthRetrieveQueryKey() }),
      )
  }
}
