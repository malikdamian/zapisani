import { useQueryClient } from '@tanstack/react-query'

/** Reloads every client query (lists, cards, tags, history) after a change. */
export function useRefreshClients() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('/api/clients/'),
    })
}
