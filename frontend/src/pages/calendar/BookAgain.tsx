import { Button, Group, Menu, Stack, Text } from '@mantine/core'
import { IconRepeat } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Booking } from '../../api/generated/model'
import { AGAIN_WEEKS, againDay } from './visitForm'

type Props = {
  booking: Booking
  /** Opens "Nowa wizyta" with the visit's services on this day (YYYY-MM-DD). */
  onPick: (booking: Booking, day: string) => void
}

function useChips(booking: Booking) {
  const { t } = useTranslation()
  const today = new Date()
  return AGAIN_WEEKS.map((weeks) => {
    const day = againDay(booking, weeks, today)
    return { day, label: t('again.chip', { weeks, date: dayjs(day).format('D.MM') }) }
  })
}

/** "Umów ponownie" in the visit panel (CAL-11, mockup "Kalendarz"): a button that shows the chips. */
export function BookAgainButton({ booking, onPick }: Props) {
  const { t } = useTranslation()
  const [opened, setOpened] = useState(false)
  const chips = useChips(booking)
  return (
    <Stack gap={6}>
      <Button
        variant="default"
        leftSection={<IconRepeat size={16} />}
        onClick={() => setOpened((value) => !value)}
        aria-expanded={opened}
        styles={{ root: { borderStyle: 'dashed' } }}
      >
        {t('again.button')}
      </Button>
      {opened && (
        <>
          <Group gap={6}>
            {chips.map((chip) => (
              <Button
                key={chip.day}
                size="compact-sm"
                radius="xl"
                variant="default"
                onClick={() => onPick(booking, chip.day)}
              >
                {chip.label}
              </Button>
            ))}
          </Group>
          <Text size="xs" c="dimmed">
            {t('again.hint')}
          </Text>
        </>
      )}
    </Stack>
  )
}

/** "Umów ponownie" next to a past visit on the client card (CAL-11): a menu of the chips. */
export function BookAgainMenu({ booking, onPick }: Props) {
  const { t } = useTranslation()
  const chips = useChips(booking)
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <Button size="compact-sm" variant="subtle" leftSection={<IconRepeat size={14} />}>
          {t('again.button')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{t('again.hint')}</Menu.Label>
        {chips.map((chip) => (
          <Menu.Item key={chip.day} onClick={() => onPick(booking, chip.day)}>
            {chip.label}
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  )
}
