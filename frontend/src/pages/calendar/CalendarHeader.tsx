import { Group, VisuallyHidden } from '@mantine/core'
import type { ComponentProps, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { CalendarTabs } from './CalendarTabs'

type Props = Pick<ComponentProps<typeof CalendarTabs>, 'active'> & { children?: ReactNode }

/** The first row of the three calendar tabs. It is as tall with buttons as without them, so the
 * tabs stay in place when the person switches (TEST-5). */
export function CalendarHeader({ active, children }: Props) {
  const { t } = useTranslation()
  return (
    <>
      <VisuallyHidden component="h1">{t('modules.calendar')}</VisuallyHidden>
      <Group justify="space-between" wrap="nowrap" gap="sm" mih={38}>
        <CalendarTabs active={active} />
        {children && (
          <Group gap="sm" wrap="nowrap" ml="auto">
            {children}
          </Group>
        )}
      </Group>
    </>
  )
}
