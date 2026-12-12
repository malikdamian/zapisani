import type { MyService } from '../../api/generated/model'

/** What a service of Moje zarobki is marked with: "rabat 10%", "voucher" or "gratis". */
export type ServiceNote = { kind: 'discount'; percent: number } | { kind: 'voucher' | 'free' }

export function serviceNotes(item: MyService): ServiceNote[] {
  const notes: ServiceNote[] = []
  const list = Number(item.list_price)
  if (item.is_free) notes.push({ kind: 'free' })
  else if (Number(item.discount) > 0 && list > 0) {
    notes.push({ kind: 'discount', percent: Math.round((Number(item.discount) / list) * 100) })
  }
  if (item.with_voucher) notes.push({ kind: 'voucher' })
  return notes
}
