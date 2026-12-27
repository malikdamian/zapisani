import '@fontsource-variable/inter'
import '@mantine/core/styles.css'
import '@mantine/charts/styles.css'
import '@mantine/dates/styles.css'
import '@mantine/notifications/styles.css'
import 'mantine-datatable/styles.css'
import './touch.css'
import 'dayjs/locale/pl'
import './i18n'

import { MantineProvider } from '@mantine/core'
import { DatesProvider } from '@mantine/dates'
import { Notifications } from '@mantine/notifications'
import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'

import { queryClient } from './api/queryClient'
import { DeviceLockGate } from './auth/DeviceLockGate'
import { reportError, watchErrors } from './lib/errorReports'
import { watchKeyboard } from './lib/keyboard'
import { router } from './router'
import { cssVariablesResolver, theme } from './theme'

watchErrors('staff')
watchKeyboard()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}>
      <DatesProvider settings={{ locale: 'pl', firstDayOfWeek: 1 }}>
        <Notifications position="bottom-center" />
        <QueryClientProvider client={queryClient}>
          <DeviceLockGate>
            <RouterProvider router={router} onError={reportError} />
          </DeviceLockGate>
        </QueryClientProvider>
      </DatesProvider>
    </MantineProvider>
  </StrictMode>,
)
