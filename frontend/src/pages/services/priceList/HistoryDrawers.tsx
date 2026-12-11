import {
  useServicesCategoriesHistoryList,
  useServicesHistoryList,
} from '../../../api/generated/services/services'
import type { Service, ServiceCategory } from '../../../api/generated/model'
import { HistoryDrawer } from '../../../components/HistoryDrawer'

type Props<T> = { opened: boolean; item: T | undefined; onClose: () => void }

export function CategoryHistoryDrawer({ opened, item, onClose }: Props<ServiceCategory>) {
  const history = useServicesCategoriesHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}

export function ServiceHistoryDrawer({ opened, item, onClose }: Props<Service>) {
  const history = useServicesHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}
