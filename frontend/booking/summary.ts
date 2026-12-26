import { useTranslation } from 'react-i18next'

import {
  formatDayHeading,
  formatLongDuration,
  formatPrice,
  formatWeekdayDay,
  today,
} from '../src/lib/format'
import { chosenServices, peopleFor, totals } from './choice'
import { useChoice, useSalon } from './salon'

/** What the client has chosen so far, in words. */
export function useSummary() {
  const { t } = useTranslation()
  const { salon } = useSalon()
  const [choice] = useChoice()
  const services = chosenServices(salon, choice)
  const people = peopleFor(salon, services)
  // With one person who does it all, "anyone" is that person.
  const person = people.length === 1 ? people[0] : people.find(({ id }) => id === choice.person)
  const { minutes, price, isFrom } = totals(services)
  const total = formatPrice(String(price))
  const at = (format: (day: string) => string) =>
    choice.day && choice.time
      ? t('summary.when', { day: format(choice.day), time: choice.time })
      : null
  return {
    services,
    names: services.map((service) => service.name).join(' + '),
    person: person?.name ?? t('summary.anyone'),
    length: formatLongDuration(minutes),
    total: isFrom ? t('summary.from', { price: total }) : total,
    when: at((day) => formatDayHeading(day, today())),
    /** For the narrow bar of a phone. */
    whenShort: at(formatWeekdayDay),
  }
}
