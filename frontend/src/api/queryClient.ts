import { notifications } from '@mantine/notifications'
import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'

import i18n from '../i18n'
import { reportError } from '../lib/errorReports'
import { ApiError, apiErrorMessages } from './client'
import { getAuthMeRetrieveQueryKey } from './generated/auth/auth'

type RequestMeta = {
  /** The component shows the error itself (e.g. a form), so no notification. */
  errorHandledInline?: boolean
}

declare module '@tanstack/react-query' {
  interface Register {
    queryMeta: RequestMeta
    mutationMeta: RequestMeta
  }
}

function onRequestError(error: unknown, meta: RequestMeta | undefined, loading = false) {
  reportError(error)
  if (meta?.errorHandledInline) return
  // The client's form replaces the whole app.
  if (error instanceof ApiError && error.status === 423) return
  if (error instanceof ApiError && error.status === 403) {
    // Maybe the session ended: <RequireAuth> sends the person to the login page if /me fails.
    void queryClient.invalidateQueries({ queryKey: getAuthMeRetrieveQueryKey() })
  }
  const message = apiErrorMessages(error).message ?? i18n.t('errors.generic')
  notifications.show({
    // A page loads several things at once; while a message is open, the same one is not repeated.
    ...(loading ? { id: `load:${message}` } : {}),
    color: 'red',
    title: i18n.t('errors.title'),
    message,
  })
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error, query) => onRequestError(error, query.meta, true),
  }),
  mutationCache: new MutationCache({
    onError: (error, _variables, _context, mutation) => onRequestError(error, mutation.meta),
  }),
  defaultOptions: {
    queries: {
      // Client errors (4xx) do not go away on retry; network and server errors may.
      retry: (failureCount, error) =>
        !(error instanceof ApiError && error.status < 500) && failureCount < 2,
    },
  },
})
