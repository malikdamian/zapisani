import type { AddOn, BookingItem } from '../../api/generated/model'
import type { ServiceRow } from './visitForm'

/** An extra ticked for one service in the visit form (ADR 015). */
export type RowAddOn = {
  addOn: number
  name: string
  price: string
  /** What it adds to the length of the service: 0 after "Dodaj bez wydłużania". */
  minutes: number
}

export type OfferedAddOn = RowAddOn & { ticked: boolean }

type Row = Pick<ServiceRow, 'service' | 'minutes' | 'addOns'>

const MIN_LENGTH = 5

export function addOnMinutes(row: Pick<ServiceRow, 'addOns'>): number {
  return (row.addOns ?? []).reduce((sum, addOn) => sum + addOn.minutes, 0)
}

/** The add-ons of a visit's service as the form keeps them. */
export function rowAddOns(item: Pick<BookingItem, 'add_ons'>): RowAddOn[] {
  return item.add_ons.map((addOn) => ({
    addOn: addOn.add_on,
    name: addOn.name,
    price: addOn.price ?? '0',
    minutes: addOn.extra_minutes,
  }))
}

/** The minutes it adds when it makes the visit longer. A ticked one that adds nothing now says
 * nothing about them, so they come from the list. */
function fullMinutes(addOn: RowAddOn, list: readonly AddOn[]): number {
  return addOn.minutes || (list.find((item) => item.id === addOn.addOn)?.extra_minutes ?? 0)
}

const fitting = (service: number | null, list: readonly AddOn[]) =>
  list.filter((addOn) => !addOn.is_archived && addOn.services.some((id) => id === service))

/** The chips of a service: what fits it, and what the visit has although it left the list. */
export function offeredAddOns(row: Row, list: readonly AddOn[]): OfferedAddOn[] {
  const ticked = new Map((row.addOns ?? []).map((addOn) => [addOn.addOn, addOn]))
  const offered = fitting(row.service, list).map((addOn): OfferedAddOn => {
    const mine = ticked.get(addOn.id)
    ticked.delete(addOn.id)
    return mine
      ? { ...mine, minutes: fullMinutes(mine, list), ticked: true }
      : {
          addOn: addOn.id,
          name: addOn.name,
          price: addOn.price,
          minutes: addOn.extra_minutes ?? 0,
          ticked: false,
        }
  })
  return [...offered, ...[...ticked.values()].map((addOn) => ({ ...addOn, ticked: true }))]
}

/** Whether a ticked add-on was added without making the visit longer. */
export function keepsLength(row: Row, list: readonly AddOn[]): boolean {
  return (row.addOns ?? []).some((addOn) => !addOn.minutes && fullMinutes(addOn, list) > 0)
}

function withAddOns(row: Row, addOns: RowAddOn[]): Pick<ServiceRow, 'addOns' | 'minutes'> {
  const change = addOnMinutes({ addOns }) - addOnMinutes(row)
  return {
    addOns,
    minutes: row.minutes === null ? null : Math.max(MIN_LENGTH, row.minutes + change),
  }
}

/** Ticks or unticks an add-on: the length changes by its minutes, so one typed by hand is not
 * lost. When the others do not make the visit longer, neither does a new one. */
export function toggleAddOn(row: Row, offered: OfferedAddOn, list: readonly AddOn[]) {
  const others = (row.addOns ?? []).filter((addOn) => addOn.addOn !== offered.addOn)
  if (offered.ticked) return withAddOns(row, others)
  const { addOn, name, price, minutes } = offered
  return withAddOns(row, [
    ...others,
    { addOn, name, price, minutes: keepsLength(row, list) ? 0 : minutes },
  ])
}

/** "Dodaj bez wydłużania": the prices stay and the visit has its own length again. */
export function withoutTime(row: Row) {
  return withAddOns(
    row,
    (row.addOns ?? []).map((addOn) => ({ ...addOn, minutes: 0 })),
  )
}

/** "Wydłuż jednak" */
export function withTime(row: Row, list: readonly AddOn[]) {
  return withAddOns(
    row,
    (row.addOns ?? []).map((addOn) => ({ ...addOn, minutes: fullMinutes(addOn, list) })),
  )
}

/** The add-ons for a new visit like this one: those still on the list, as the list has them now. */
export function addOnsAgain(row: Row, list: readonly AddOn[]) {
  const active = fitting(row.service, list)
  return withAddOns(
    row,
    (row.addOns ?? []).flatMap((old) => {
      const addOn = active.find((item) => item.id === old.addOn)
      if (!addOn) return []
      const minutes = old.minutes ? (addOn.extra_minutes ?? 0) : 0
      return [{ addOn: addOn.id, name: addOn.name, price: addOn.price, minutes }]
    }),
  )
}

/** "Electri 2ml + Lampa LED", for a tile and lists. */
export function withAddOnNames(item: Pick<BookingItem, 'service_name' | 'add_ons'>): string {
  return [item.service_name, ...item.add_ons.map((addOn) => addOn.name)].join(' + ')
}
