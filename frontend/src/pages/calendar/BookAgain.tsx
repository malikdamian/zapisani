import { Center, Modal, Stack, Text } from '@mantine/core'
import { DatePicker } from '@mantine/dates'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { Booking } from '../../api/generated/model'
import { toCalendarTime } from './calendar'

type Props = {
  /** The visit to book again; null keeps the dialog closed. */
  booking: Booking | null
  onClose: () => void
  /** Opens "Nowa wizyta" with the visit's client and services on this day (YYYY-MM-DD). */
  onPick: (booking: Booking, day: string) => void
}

/** "Umów ponownie" (FIX-2): the day comes from a date picker instead of fixed week chips, then
 * Nowa wizyta opens with the same client, services and people. */
export function BookAgainDialog({ booking, onClose, onPick }: Props) {
  const { t } = useTranslation()
  const today = dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD')
  return (
    <Modal opened={booking !== null} onClose={onClose} title={t('again.title')} size="auto">
      <Stack gap="sm">
        <Text size="sm" c="dimmed" maw={300}>
          {t('again.hint')}
        </Text>
        <Center>
          <DatePicker
            minDate={today}
            defaultDate={today}
            onChange={(value) => {
              if (value && booking) onPick(booking, value)
            }}
          />
        </Center>
      </Stack>
    </Modal>
  )
}
