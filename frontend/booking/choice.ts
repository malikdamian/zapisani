/** What the client has chosen. It lives in the page's address, so a reload and the browser's
 * "back" keep it. Nothing personal goes there. */
import type { OnlineSalon, OnlineService } from './api/generated/model'

/** As many as the API takes in one booking. */
export const MAX_SERVICES = 10

export type Choice = {
  services: number[]
  /** Null: anyone. */
  person: number | null
  /** The Monday of the week on the screen. */
  week: string | null
  day: string | null
  /** The hour in the salon's time, e.g. "10:15". */
  time: string | null
}

const DATE = /^\d{4}-\d{2}-\d{2}$/
const TIME = /^\d{1,2}:\d{2}$/

export function allServices(salon: Pick<OnlineSalon, 'categories'>): OnlineService[] {
  return salon.categories.flatMap((category) => category.services)
}

/** The chosen services in the order they were chosen. */
export function chosenServices(salon: OnlineSalon, choice: Choice): OnlineService[] {
  const offered = new Map(allServices(salon).map((service) => [service.id, service]))
  return choice.services.flatMap((id) => offered.get(id) ?? [])
}

/** The people who do all the services; everybody when none is chosen. */
export function peopleFor(salon: OnlineSalon, services: OnlineService[]) {
  return salon.people.filter(({ id }) => services.every((service) => service.people.includes(id)))
}

/** Reads the address. A service or person the salon no longer offers is left out. */
export function readChoice(params: URLSearchParams, salon: OnlineSalon): Choice {
  const offered = new Set(allServices(salon).map((service) => service.id))
  const ids = (params.get('services') ?? '').split(',').map(Number)
  const services = [...new Set(ids)].filter((id) => offered.has(id)).slice(0, MAX_SERVICES)
  const matching = (name: string, pattern: RegExp) => {
    const value = params.get(name)
    return value && pattern.test(value) ? value : null
  }
  const choice: Choice = {
    services,
    person: null,
    week: matching('week', DATE),
    day: matching('day', DATE),
    time: matching('time', TIME),
  }
  const people = peopleFor(salon, chosenServices(salon, choice))
  const person = Number(params.get('person'))
  return { ...choice, person: people.some(({ id }) => id === person) ? person : null }
}

export function writeChoice(choice: Choice): URLSearchParams {
  const params = new URLSearchParams()
  if (choice.services.length) params.set('services', choice.services.join(','))
  for (const name of ['person', 'week', 'day', 'time'] as const) {
    const value = choice[name]
    if (value !== null) params.set(name, String(value))
  }
  return params
}

/** Another service changes who can do the visit and when, so the rest is chosen again. */
export function toggleService(choice: Choice, id: number): Choice {
  const services = choice.services.includes(id)
    ? choice.services.filter((other) => other !== id)
    : [...choice.services, id]
  return { services, person: null, week: null, day: null, time: null }
}

/** ``price_max`` is set when a price is a range: the total is then "from". */
export function totals(services: OnlineService[]) {
  const sum = (values: number[]) => values.reduce((total, value) => total + value, 0)
  return {
    minutes: sum(services.map((service) => service.duration_minutes)),
    price: sum(services.map((service) => Number(service.price))),
    isFrom: services.some((service) => service.price_max !== null),
  }
}
