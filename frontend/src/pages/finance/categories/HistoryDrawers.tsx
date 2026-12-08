import {
  useFinanceExpenseCategoriesHistoryList,
  useFinanceExpenseGroupsHistoryList,
} from '../../../api/generated/finance/finance'
import type { ExpenseCategory, ExpenseGroup } from '../../../api/generated/model'
import { HistoryDrawer } from '../../../components/HistoryDrawer'

type Props<T> = { opened: boolean; item: T | undefined; onClose: () => void }

export function GroupHistoryDrawer({ opened, item, onClose }: Props<ExpenseGroup>) {
  const history = useFinanceExpenseGroupsHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}

export function CategoryHistoryDrawer({ opened, item, onClose }: Props<ExpenseCategory>) {
  const history = useFinanceExpenseCategoriesHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}
