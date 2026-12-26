import { Group, VisuallyHidden } from '@mantine/core'
import { Children, type ComponentProps, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { closesVisits } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { CalendarTabs } from './CalendarTabs'
import { useOnlineNews } from './online/useOnlineNews'
import { canBook } from './visitForm'

type Props = Pick<ComponentProps<typeof CalendarTabs>, 'active'> & { children?: ReactNode }

/** The first row of the calendar tabs. It is as tall with buttons as without them, so the
 * tabs stay in place when the person switches (TEST-5); with neither there is no row. */
export function CalendarHeader({ active, children }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const news = useOnlineNews().data?.length
  const tabs = canBook(me) || closesVisits(me) || Boolean(news) || active === 'online'
  const empty = !tabs && Children.toArray(children).length === 0
  return (
    <>
      <VisuallyHidden component="h1">{t('modules.calendar')}</VisuallyHidden>
      {!empty && (
        <Group justify="space-between" wrap="nowrap" gap="sm" mih={38}>
          <CalendarTabs active={active} />
          {children && (
            <Group gap="sm" wrap="nowrap" ml="auto">
              {children}
            </Group>
          )}
        </Group>
      )}
    </>
  )
}
