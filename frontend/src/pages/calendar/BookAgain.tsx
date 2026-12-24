import { Button, Center, Divider, Modal, Stack, Text } from '@mantine/core'
import { DatePicker } from '@mantine/dates'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { Booking } from '../../api/generated/model'
import { formatWeekdayInText } from '../../lib/format'
import { toCalendarTime } from './calendar'
import { offeredReturn } from './visitForm'

type Props = {
  /** The visit to book again; null keeps the dialog closed. */
  booking: Booking | null
  onClose: () => void
  /** Opens "Nowa wizyta" with the visit's client and services on this day (YYYY-MM-DD). */
  onPick: (booking: Booking, day: string) => void
}

/** "Umów ponownie" (FIX-2, RET-2): the day comes from the return interval of the services or from
 * a date picker, then Nowa wizyta opens with the same client, services and people. */
export function BookAgainDialog({ booking, onClose, onPick }: Props) {
  const { t } = useTranslation()
  const today = dayjs(toCalendarTime(new Date())).format('YYYY-MM-DD')
  const offered = booking && offeredReturn(booking, today)
  return (
    <Modal opened={booking !== null} onClose={onClose} title={t('again.title')} size="auto">
      <Stack gap="sm">
        <Text size="sm" c="dimmed" maw={300}>
          {t('again.hint')}
        </Text>
        {booking && offered && (
          <>
            <Button size="md" data-autofocus onClick={() => onPick(booking, offered.day)}>
              {t('again.suggested', {
                count: offered.weeks,
                day: formatWeekdayInText(offered.day),
              })}
            </Button>
            <Divider label={t('again.otherDay')} />
          </>
        )}
        <Center>
          <DatePicker
            minDate={today}
            defaultDate={offered?.day ?? today}
            getDayProps={(day) =>
              day === offered?.day
                ? {
                    style: {
                      background: 'var(--mantine-primary-color-light)',
                      outline: '1px solid var(--mantine-primary-color-filled)',
                      fontWeight: 700,
                    },
                  }
                : {}
            }
            onChange={(value) => {
              if (value && booking) onPick(booking, value)
            }}
          />
        </Center>
      </Stack>
    </Modal>
  )
}
