import {
  useStationsTypesHistoryList,
  useStationsUnitsHistoryList,
} from '../../api/generated/stations/stations'
import type { Station, StationType } from '../../api/generated/model'
import { HistoryDrawer } from '../../components/HistoryDrawer'

type Props<T> = { opened: boolean; item: T | undefined; onClose: () => void }

export function StationTypeHistoryDrawer({ opened, item, onClose }: Props<StationType>) {
  const history = useStationsTypesHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}

export function StationHistoryDrawer({ opened, item, onClose }: Props<Station>) {
  const history = useStationsUnitsHistoryList(item?.id ?? 0, {
    query: { enabled: opened && item !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={item?.name} history={history} />
}
