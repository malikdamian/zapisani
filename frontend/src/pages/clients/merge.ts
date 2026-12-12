import { type Client, MergeFieldGroupEnum } from '../../api/generated/model'

export const MERGE_GROUPS = Object.values(MergeFieldGroupEnum)

/** The stored values of a group of fields, the way the merge takes them over together. */
export function groupValues(client: Client, group: MergeFieldGroupEnum): unknown[] {
  switch (group) {
    case 'birthday':
      return [client.birth_day, client.birth_month, client.birth_year]
    case 'address':
      return [client.address, client.postal_code, client.city]
    case 'referred_by':
      return [client.referred_by, client.referred_by_text]
    case 'discounts':
      return [Number(client.service_discount_pct ?? 0), Number(client.product_discount_pct ?? 0)]
    case 'legacy':
      return [client.legacy_last_visit_at, client.legacy_last_staff, client.legacy_last_staff_text]
    default:
      return [client[group]]
  }
}

function isEmpty(values: unknown[]): boolean {
  return values.every(
    (value) => value === null || value === undefined || value === '' || value === 0,
  )
}

function sameValues(first: unknown[], second: unknown[]): boolean {
  return first.every((value, index) => (value ?? '') === (second[index] ?? ''))
}

/** Groups where the two clients differ: the only ones the merge screen asks about. */
export function differingGroups(kept: Client, other: Client): MergeFieldGroupEnum[] {
  return MERGE_GROUPS.filter(
    (group) => !sameValues(groupValues(kept, group), groupValues(other, group)),
  )
}

/** The first choice: the other client's value only where the kept one has none. */
export function defaultTake(kept: Client, other: Client): MergeFieldGroupEnum[] {
  return differingGroups(kept, other).filter(
    (group) => isEmpty(groupValues(kept, group)) && !isEmpty(groupValues(other, group)),
  )
}
