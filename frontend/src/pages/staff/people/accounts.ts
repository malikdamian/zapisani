import type { Membership, StaffMember } from '../../../api/generated/model'

/** "Anna Kowalska · anna@example.com", or the e-mail alone when the name is empty. */
export function accountLabel(account: Membership): string {
  const name = [account.first_name, account.last_name].filter(Boolean).join(' ')
  return name ? `${name} · ${account.email}` : account.email
}

/** Active accounts of people who accepted the invitation and are not linked to anyone else.
 * The person being edited keeps their own account. */
export function accountOptions(
  accounts: readonly Membership[],
  people: readonly StaffMember[],
  person?: StaffMember,
): { value: string; label: string }[] {
  const linked = new Set(
    people.filter((other) => other.id !== person?.id).map((other) => other.membership),
  )
  return accounts
    .filter((account) => !linked.has(account.id))
    .filter((account) => account.status === 'active' || account.id === person?.membership)
    .map((account) => ({ value: String(account.id), label: accountLabel(account) }))
}
