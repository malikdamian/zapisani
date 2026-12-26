import 'dayjs/locale/pl'

import dayjs from 'dayjs'
import timezone from 'dayjs/plugin/timezone'
import utc from 'dayjs/plugin/utc'

dayjs.extend(utc)
dayjs.extend(timezone)
dayjs.locale('pl')

export const APP_TIME_ZONE = 'Europe/Warsaw'

// Polish style groups only numbers of 5+ digits by default; the app shows "1 234,56 zł".
const money = new Intl.NumberFormat('pl-PL', {
  style: 'currency',
  currency: 'PLN',
  useGrouping: 'always',
})

const signedMoney = new Intl.NumberFormat('pl-PL', {
  style: 'currency',
  currency: 'PLN',
  useGrouping: 'always',
  signDisplay: 'exceptZero',
})

/** The API sends amounts as decimal strings, e.g. "1234.56"; ``signed`` adds "+" above zero. */
export function formatMoney(amount: string | number, { signed = false } = {}): string {
  return (signed ? signedMoney : money).format(Number(amount))
}

const wholePrice = new Intl.NumberFormat('pl-PL', { useGrouping: 'always' })
const exactPrice = new Intl.NumberFormat('pl-PL', {
  useGrouping: 'always',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function priceNumber(amount: string): string {
  const value = Number(amount)
  return (Number.isInteger(value) ? wholePrice : exactPrice).format(value)
}

/**
 * A price of the price list: "120 zł", "99,50 zł", or a range "150–250 zł". Salons write whole
 * prices without grosze. The display form of ranges may still change, so it lives only here.
 */
export function formatPrice(price: string, priceMax?: string | null): string {
  const text = priceMax ? `${priceNumber(price)}–${priceNumber(priceMax)}` : priceNumber(price)
  return `${text}\u00a0zł`
}

/** 45 → "45 min", 90 → "1 h 30 min", 120 → "2 h". */
export function formatDuration(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (!hours) return `${rest}\u00a0min`
  return rest ? `${hours}\u00a0h ${rest}\u00a0min` : `${hours}\u00a0h`
}

/** 45 → "45 min", 90 → "1 godz. 30 min", for clients, who read it once. */
export function formatLongDuration(minutes: number): string {
  return formatDuration(minutes).replace('\u00a0h', '\u00a0godz.')
}

const fileSize = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 1 })

/** 245 KB, 1,2 MB */
export function formatFileSize(bytes: number): string {
  const kilobytes = bytes / 1024
  if (kilobytes < 1024) return `${fileSize.format(Math.max(1, Math.round(kilobytes)))} KB`
  return `${fileSize.format(kilobytes / 1024)} MB`
}

/** The present day in the salon, "2026-12-26". */
export function today(): string {
  return dayjs().tz(APP_TIME_ZONE).format('YYYY-MM-DD')
}

type DateInput = string | Date

const inAppTimeZone = (value: DateInput) => dayjs(value).tz(APP_TIME_ZONE)

/** The day of a moment in the salon, "2026-12-04". */
export function isoDay(value: DateInput): string {
  return inAppTimeZone(value).format('YYYY-MM-DD')
}

/** 04.12.2026 */
export function formatDate(value: DateInput): string {
  return inAppTimeZone(value).format('DD.MM.YYYY')
}

/** 04.12.2026, for values without a time ("2026-12-04"), which need no time zone. */
export function formatDay(value: string): string {
  return dayjs(value).format('DD.MM.YYYY')
}

/** "2026-12-04" → "4.12", for short lists within a year. */
export function formatDayMonth(value: string): string {
  return dayjs(value).format('D.MM')
}

/** "2027-01-01" → "piątek, 1 stycznia 2027", for values without a time. */
export function formatLongDay(value: string): string {
  return dayjs(value).format('dddd, D MMMM YYYY')
}

/** "2027-12-31" → "31 grudnia 2027", a day without a time inside a sentence. */
export function formatDayInText(value: string): string {
  return dayjs(value).format('D MMMM YYYY')
}

/** A day title without the year of today: "Sobota, 12 grudnia", but "Piątek, 1 stycznia 2027";
 * with ``short``, "So, 12 grudnia". */
export function formatDayHeading(value: string, today: string, { short = false } = {}): string {
  const title = short ? dayjs(value).format('dd, D MMMM YYYY') : formatDayTitle(value)
  return dayjs(value).isSame(today, 'year') ? title.replace(/ \d{4}$/, '') : title
}

/** "2026-12-12" → "Sobota, 12 grudnia 2026", a day as a page title. */
export function formatDayTitle(value: string): string {
  const day = formatLongDay(value)
  return day.charAt(0).toUpperCase() + day.slice(1)
}

// 2024-01-01 was a Monday, the weekday 0 of the backend.
const FIRST_MONDAY = '2024-01-01'

/** 0 → "poniedziałek" … 6 → "niedziela". */
export function formatWeekday(weekday: number): string {
  return dayjs(FIRST_MONDAY).add(weekday, 'day').format('dddd')
}

/** 0 → "Pn" … 6 → "Nd", for narrow column headers. */
export function formatWeekdayShort(weekday: number): string {
  return dayjs(FIRST_MONDAY).add(weekday, 'day').format('dd')
}

/** "2027-02-01" → "Pn 1". */
export function formatShortDay(value: string): string {
  return dayjs(value).format('dd D')
}

/** "śr 23.12", a moment's day in a short list of times. */
export function formatWeekdayDate(value: DateInput): string {
  return inAppTimeZone(value).format('dd D.MM').toLocaleLowerCase('pl')
}

/** "2027-01-13" → "śr 13.01", for values without a time. */
export function formatWeekdayDay(value: string): string {
  return dayjs(value).format('dd D.MM').toLocaleLowerCase('pl')
}

/** "4–10 stycznia" or "28 grudnia – 3 stycznia", a week near today, so without the year. */
export function formatWeek(start: string, end: string): string {
  const [first, last] = [dayjs(start), dayjs(end)]
  const full = last.format('D MMMM')
  return first.isSame(last, 'month')
    ? `${first.format('D')}–${full}`
    : `${first.format('D MMMM')} – ${full}`
}

/** "2027-01-13" → "śr, 13 stycznia", a day of the coming year inside a sentence. */
export function formatWeekdayInText(value: string): string {
  return dayjs(value).format('dd, D MMMM').toLocaleLowerCase('pl')
}

/** 04.12.2026 14:30 */
export function formatDateTime(value: DateInput): string {
  return inAppTimeZone(value).format('DD.MM.YYYY HH:mm')
}

/** "9:00–10:30", a visit's time in the calendar. */
export function formatTimeRange(start: DateInput, end: DateInput): string {
  return `${formatHour(start)}–${formatHour(end)}`
}

/** 9:00 */
export function formatHour(value: DateInput): string {
  return inAppTimeZone(value).format('H:mm')
}

/** 14:30 */
export function formatTime(value: DateInput): string {
  return inAppTimeZone(value).format('HH:mm')
}

/** piątek, 4 grudnia 2026 */
export function formatLongDate(value: DateInput): string {
  return inAppTimeZone(value).format('dddd, D MMMM YYYY')
}

/** "2026-12" → "grudzień 2026". */
export function formatMonth(month: string): string {
  return dayjs(`${month}-01`).format('MMMM YYYY')
}

/** "styczeń – grudzień 2026", or "listopad 2025 – luty 2026" across years. */
export function formatMonthRange(start: string, end: string): string {
  if (start === end) return formatMonth(start)
  const first = dayjs(`${start}-01`)
  return start.slice(0, 4) === end.slice(0, 4)
    ? `${first.format('MMMM')} – ${formatMonth(end)}`
    : `${formatMonth(start)} – ${formatMonth(end)}`
}

/** "2026-12-10" → "10 grudnia". */
export function formatDayOfMonth(value: string): string {
  return dayjs(value).format('D MMMM')
}

/** "1–10 listopada 2026", "1 stycznia – 15 listopada 2025", or both dates in full across years. */
export function formatDayRange(start: string, end: string): string {
  const first = dayjs(start)
  const last = dayjs(end)
  const full = last.format('D MMMM YYYY')
  if (first.isSame(last, 'day')) return full
  if (first.isSame(last, 'month')) return `${first.format('D')}–${full}`
  if (first.isSame(last, 'year')) return `${first.format('D MMMM')} – ${full}`
  return `${first.format('D MMMM YYYY')} – ${full}`
}

/** "21–27.12" or "28.12–3.01", a week where the full range has no room. */
export function formatShortWeek(start: string, end: string): string {
  const [first, last] = [dayjs(start), dayjs(end)]
  return `${first.format(first.isSame(last, 'month') ? 'D' : 'D.MM')}–${last.format('D.MM')}`
}

const decimal = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 1 })
const signedDecimal = new Intl.NumberFormat('pl-PL', {
  maximumFractionDigits: 1,
  signDisplay: 'exceptZero',
})

/** "53,3"; with ``signed``, "+12,5" or "-4". */
export function formatNumber(value: string | number, { signed = false } = {}): string {
  return (signed ? signedDecimal : decimal).format(Number(value))
}

/** "53,3%"; with ``signed``, "+12,5%" or "-4%". */
export function formatPercent(value: string | number, { signed = false } = {}): string {
  return `${formatNumber(value, { signed })}%`
}

const rate = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 2 })

/** A commission rate: "38,25%", "30%". */
export function formatRate(value: string | number): string {
  return `${rate.format(Number(value))}%`
}

type Person = { first_name: string; last_name: string; email: string }

/** "Anna Kowalska", or the e-mail when the name is empty. */
export function formatPersonName(person: Person): string {
  return [person.first_name, person.last_name].filter(Boolean).join(' ') || person.email
}

/** "+48601234567" → "+48 601 234 567"; other countries stay as stored. */
export function formatPhone(phone: string): string {
  const polish = /^\+48(\d{3})(\d{3})(\d{3})$/.exec(phone)
  return polish ? `+48 ${polish[1]} ${polish[2]} ${polish[3]}` : phone
}

/** "2026-12-16" → "Grudzień 2026", a month as a page title. */
export function formatMonthTitle(value: string): string {
  const month = dayjs(value).format('MMMM YYYY')
  return month.charAt(0).toUpperCase() + month.slice(1)
}

/** Wall-clock times of a shift: "08:00:00", "16:00:00" → "8–16"; "08:30:00" → "8:30–16". */
export function formatClockRange(start: string, end: string): string {
  const short = (time: string) => {
    const [hours, minutes] = time.split(':')
    return minutes === '00' ? String(Number(hours)) : `${Number(hours)}:${minutes}`
  }
  return `${short(start)}–${short(end)}`
}
