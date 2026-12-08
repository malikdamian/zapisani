import dayjs from 'dayjs'

import { APP_TIME_ZONE } from '../../lib/format'

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/

/** A month as "YYYY-MM", the form the finance pages keep in the page address. */
export function isMonth(value: string): boolean {
  return MONTH.test(value)
}

export function currentMonth(now: Date = new Date()): string {
  return dayjs(now).tz(APP_TIME_ZONE).format('YYYY-MM')
}

export function shiftMonth(month: string, by: number): string {
  return dayjs(`${month}-01`).add(by, 'month').format('YYYY-MM')
}

/** The month from the page address, or the current one. */
export function monthFromParams(params: URLSearchParams, now?: Date): string {
  const month = params.get('month') ?? ''
  return isMonth(month) ? month : currentMonth(now)
}
