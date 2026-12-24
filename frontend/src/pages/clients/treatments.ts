import type { ClientFormRow } from '../../api/generated/model'

type FormBadge = { state: 'sealed' | 'voided' | 'toCheck' | 'notDone'; color: string }

/** What stands out about a signed form in the list; nothing for a usual one. */
export function formBadge(
  form: Pick<ClientFormRow, 'sealed_until' | 'voided_at' | 'needs_check' | 'decision'>,
): FormBadge | undefined {
  if (form.sealed_until) return { state: 'sealed', color: 'gray' }
  if (form.voided_at) return { state: 'voided', color: 'gray' }
  if (form.needs_check) return { state: 'toCheck', color: 'red' }
  if (form.decision === 'not_done') return { state: 'notDone', color: 'orange' }
  return undefined
}
