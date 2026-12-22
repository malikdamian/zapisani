import type {
  Booking,
  BookingItem,
  Service,
  WaitlistEntry,
  WaitlistMatchesListParams,
} from '../../../api/generated/model'
import { waitlistMatchesList } from '../../../api/generated/waitlist/waitlist'
import type { VisitDraft } from '../VisitModal'
import { visitItems } from '../calendar'
import type { WaitlistDraft } from './waitlist'

/** One person's time that a cancelled or moved visit no longer takes. */
export type FreedTime = { person: number; start: string; end: string }

type Timed = { items: readonly Pick<BookingItem, 'staff_member' | 'starts_at' | 'ends_at'>[] }
type Span = { from: number; to: number }

/** Each person's time in the visit; her services back to back are one stretch. */
function spansOf(visit: Timed): Map<number, Span[]> {
  const spans = new Map<number, Span[]>()
  const items = [...visit.items].sort((a, b) => a.starts_at.localeCompare(b.starts_at))
  for (const item of items) {
    const from = new Date(item.starts_at).getTime()
    const to = new Date(item.ends_at).getTime()
    const own = spans.get(item.staff_member) ?? []
    const last = own.at(-1)
    if (last && from <= last.to) last.to = Math.max(last.to, to)
    else own.push({ from, to })
    spans.set(item.staff_member, own)
  }
  return spans
}

function without(span: Span, taken: readonly Span[]): Span[] {
  return taken.reduce<Span[]>(
    (left, { from, to }) =>
      left.flatMap((part) =>
        to <= part.from || from >= part.to
          ? [part]
          : [
              { from: part.from, to: from },
              { from: to, to: part.to },
            ].filter((rest) => rest.from < rest.to),
      ),
    [span],
  )
}

/** What the visit freed: all of its time, or after a move only the time it no longer takes. */
export function freedTimes(before: Timed, after?: Timed): FreedTime[] {
  const taken = after ? spansOf(after) : new Map<number, Span[]>()
  return [...spansOf(before)].flatMap(([person, spans]) =>
    spans
      .flatMap((span) => without(span, taken.get(person) ?? []))
      .map(({ from, to }) => ({
        person,
        start: new Date(from).toISOString(),
        end: new Date(to).toISOString(),
      })),
  )
}

export function matchParams(time: FreedTime): WaitlistMatchesListParams {
  return { staff_member: time.person, starts_at: time.start, ends_at: time.end }
}

/** How many clients wait for any of the times. Only a hint: 0 when it cannot be checked. */
export async function countWaiting(times: readonly FreedTime[]): Promise<number> {
  try {
    const found = await Promise.all(times.map((time) => waitlistMatchesList(matchParams(time))))
    return new Set(found.flat().map((match) => match.entry.id)).size
  } catch {
    return 0
  }
}

/** The visit form filled in from an entry and the time she was offered. */
export function visitDraft(
  entry: WaitlistEntry,
  offer: { staff_member: number; starts_at: string },
): VisitDraft {
  return {
    client: entry.client_info,
    staffMember: offer.staff_member,
    start: new Date(offer.starts_at),
    waiting: entry,
  }
}

/** "Dopisz do oczekujących" on a cancelled visit: she waits for its first service. */
export function draftAfterCancelling(
  booking: Booking,
  services: readonly Service[],
): WaitlistDraft {
  const [item] = visitItems(booking)
  const service = services.find((entry) => entry.id === item?.service)
  return {
    client: booking.client_info,
    service: item?.service ?? null,
    // The service's own length stays its own when the price list changes.
    minutes:
      item && item.duration_minutes !== service?.duration_minutes ? item.duration_minutes : null,
    person: item?.staff_member ?? null,
  }
}
