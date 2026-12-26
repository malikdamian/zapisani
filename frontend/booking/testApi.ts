import { makeSalon } from './testSalon'
import { json } from './testPage'

const DAYS: Record<string, string[]> = {
  '2027-01-05': ['2027-01-05T09:15:00Z', '2027-01-05T14:00:00Z'],
  '2027-01-07': ['2027-01-07T17:00:00Z'],
}

/** Free on Tuesday 5 and Thursday 7 January; Kasia (8) has nothing. */
export function salonApi(url: string): Response {
  const { pathname, searchParams } = new URL(url, 'http://localhost')
  if (pathname.endsWith('/info/')) return json(200, makeSalon())
  if (pathname.endsWith('/me/')) return json(200, { phone: '', first_name: '', last_name: '' })
  const from = searchParams.get('date') ?? '2027-01-01'
  const free = searchParams.get('person') === '8' ? {} : DAYS
  const days = Array.from({ length: Number(searchParams.get('days')) }, (_, number) => {
    const date = new Date(Date.parse(from) + number * 86_400_000).toISOString().slice(0, 10)
    return { date, times: (free as typeof DAYS)[date] ?? [] }
  })
  return json(200, {
    first_date: '2027-01-01',
    last_date: '2027-02-01',
    days,
    people: [
      { id: 7, first_day: '2027-01-05' },
      { id: 8, first_day: null },
    ],
  })
}
