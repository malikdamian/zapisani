import { useFinanceExpensesHistoryList } from '../../../api/generated/finance/finance'
import type { Expense } from '../../../api/generated/model'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { formatDay } from '../../../lib/format'

type Props = { opened: boolean; expense: Expense | undefined; onClose: () => void }

export function ExpenseHistoryDrawer({ opened, expense, onClose }: Props) {
  const history = useFinanceExpensesHistoryList(expense?.id ?? 0, {
    query: { enabled: opened && expense !== undefined },
  })
  const subject = expense && [formatDay(expense.date), expense.supplier].filter(Boolean).join(' · ')
  return <HistoryDrawer opened={opened} onClose={onClose} subject={subject} history={history} />
}
