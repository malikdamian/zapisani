import { useQueryClient } from '@tanstack/react-query'

import { useClientsCreate } from '../../api/generated/clients/clients'
import type { BookingClient, Client } from '../../api/generated/model'

/** What the form needs of a client: a card's, a search result's or a visit's client. */
export type VisitClient = BookingClient

export type NewClient = {
  first_name: string
  last_name: string
  phone: string
  email: string
  alert: string
  sms: boolean
  marketing: boolean
}

export const EMPTY_CLIENT: NewClient = {
  first_name: '',
  last_name: '',
  phone: '',
  email: '',
  alert: '',
  sms: true,
  marketing: false,
}

/** Saves a client added inside a form, with the consents ticked there. */
export function useSaveClient() {
  const queryClient = useQueryClient()
  const create = useClientsCreate({ mutation: { meta: { errorHandledInline: true } } })
  const save = async (newClient: NewClient): Promise<Client> => {
    const saved = await create.mutateAsync({
      data: {
        first_name: newClient.first_name.trim(),
        last_name: newClient.last_name.trim(),
        phone: newClient.phone.trim(),
        email: newClient.email.trim(),
        alert: newClient.alert.trim(),
        consents: [
          ...(newClient.sms ? [{ channel: 'sms', purpose: 'notifications' } as const] : []),
          ...(newClient.marketing ? [{ channel: 'sms', purpose: 'marketing' } as const] : []),
        ].map((kind) => ({ ...kind, granted: true, source: 'reception' as const })),
      },
    })
    void queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/clients/'),
    })
    return saved
  }
  return { save, isPending: create.isPending }
}
