import '@fontsource-variable/inter'
import '@mantine/core/styles.css'
import '../src/touch.css'
import './i18n'

import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'

import { reportError, watchErrors } from '../src/lib/errorReports'
import { queryClient } from './api/queryClient'
import { createRouter } from './router'

watchErrors('booking')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={createRouter()} onError={reportError} />
    </QueryClientProvider>
  </StrictMode>,
)
