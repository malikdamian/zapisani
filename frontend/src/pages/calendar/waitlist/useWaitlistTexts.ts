import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'

import type { StaffMember, WaitlistEntry } from '../../../api/generated/model'
import { useServicesList } from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { APP_TIME_ZONE, formatHour, formatWeekdayDate } from '../../../lib/format'
import { todayInApp } from '../../vouchers/vouchers'
import { pickerName } from '../calendar'
import { daysBetween, daysWaiting, hoursText, weekdaysText } from './waitlist'

/** How an entry reads, the same on the list, a phone, the client card and in the form. */
export function useWaitlistTexts() {
  const { t } = useTranslation()
  const services = useServicesList()
  const staff = useStaffMembersList()
  const people: readonly StaffMember[] = staff.data ?? []

  const service = (id: number) => services.data?.find((item) => item.id === id)?.name ?? '–'
  /** "Basia lub Dorota", or "dowolna osoba". */
  const who = (ids: readonly number[]) => {
    const names = people.filter((item) => ids.includes(item.id))
    return names.length
      ? names.map((item) => pickerName(item, people)).join(` ${t('waitlist.or')} `)
      : t('waitlist.anyone')
  }
  /** "pn–pt, po 15:00", or "dowolny dzień i godzina". */
  const when = (
    weekdays: readonly number[],
    timeFrom: string | null | undefined,
    timeTo: string | null | undefined,
  ) => {
    const hours = hoursText(timeFrom, timeTo)
    const days = weekdaysText(weekdays)
    if (!days && !hours) return t('waitlist.anyTime')
    const time =
      hours === null
        ? null
        : hours.kind === 'range'
          ? `${hours.from}–${hours.to}`
          : t(`waitlist.${hours.kind}`, { time: hours.time })
    return [days ?? t('waitlist.anyDay'), time].filter(Boolean).join(', ')
  }
  const waits = (entry: WaitlistEntry) => {
    const today = todayInApp()
    if (entry.is_expired) {
      return t('waitlist.expiredDays', { count: daysBetween(entry.date_to ?? today, today) })
    }
    const days = daysWaiting(entry, today)
    return days > 0 ? t('waitlist.waitsDays', { count: days }) : t('waitlist.waitsToday')
  }
  /** "nie odebrała, pn 21.12 14:10", or how the SMS with a time went. */
  const contact = (entry: WaitlistEntry) => {
    const last = entry.last_contact
    if (!last) return t('waitlist.noContact')
    const result =
      last.message_status && last.starts_at
        ? t('waitlist.smsOffer', {
            offer: `${formatWeekdayDate(last.starts_at)}, ${formatHour(last.starts_at)}`,
            status: t(`visitMessages.statuses.${last.message_status}`),
          })
        : t(`waitlist.results.${last.result}`)
    return t('waitlist.lastContact', {
      result,
      when: dayjs(last.created_at).tz(APP_TIME_ZONE).format('dd D.MM H:mm').toLocaleLowerCase('pl'),
    })
  }
  return { service, who, when, waits, contact }
}
