import {
  type Icon,
  IconAlertTriangle,
  IconCash,
  IconCashOff,
  IconCheck,
  IconFileAlert,
  IconFileCheck,
  IconFileOff,
  IconFileX,
  IconHourglass,
  IconNote,
  IconSparkles,
  IconUserExclamation,
  IconWorld,
} from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import type { TileIcon } from './calendar'

const ICONS: Record<TileIcon, { icon: Icon; color: string }> = {
  alert: { icon: IconAlertTriangle, color: 'orange-8' },
  formNotDone: { icon: IconFileOff, color: 'red-8' },
  formToCheck: { icon: IconFileAlert, color: 'red-8' },
  formGuardian: { icon: IconUserExclamation, color: 'orange-8' },
  formMissing: { icon: IconFileX, color: 'orange-8' },
  formWaiting: { icon: IconHourglass, color: 'blue-8' },
  formSigned: { icon: IconFileCheck, color: 'green-9' },
  overdue: { icon: IconCashOff, color: 'red-8' },
  firstVisit: { icon: IconSparkles, color: 'violet-8' },
  online: { icon: IconWorld, color: 'indigo-8' },
  note: { icon: IconNote, color: 'gray-8' },
  confirmed: { icon: IconCheck, color: 'green-9' },
  paid: { icon: IconCash, color: 'green-9' },
}

/** One icon of a visit tile (UX-3), named for screen readers; the legend names it in text. */
export function VisitIcon({ name, named = true }: { name: TileIcon; named?: boolean }) {
  const { t } = useTranslation()
  const { icon: TablerIcon, color } = ICONS[name]
  return (
    <TablerIcon
      size={14}
      color={`var(--mantine-color-${color})`}
      style={{ flex: 'none' }}
      {...(named
        ? { role: 'img', 'aria-label': t(`calendar.icons.${name}`) }
        : { 'aria-hidden': true })}
    />
  )
}
