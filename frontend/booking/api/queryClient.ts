import { QueryClient } from '@tanstack/react-query'

import { ApiError } from './client'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Offline, a request must fail and say so instead of waiting without a word.
      networkMode: 'always',
      // Client errors (4xx) do not go away on retry; network and server errors may.
      retry: (failureCount, error) =>
        !(error instanceof ApiError && error.status < 500) && failureCount < 2,
    },
  },
})
