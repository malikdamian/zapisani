import { createBrowserRouter, Navigate } from 'react-router'

import { GuestOnly } from './auth/GuestOnly'
import { RequireAuth } from './auth/RequireAuth'
import { RequirePermission } from './auth/RequirePermission'
import { FullPageLoader } from './components/FullPageLoader'
import { AppLayout } from './layout/AppLayout'
import { modules } from './layout/modules'
import { ComingSoonPage } from './pages/ComingSoonPage'

export const router = createBrowserRouter([
  {
    HydrateFallback: FullPageLoader,
    children: [
      {
        element: <GuestOnly />,
        children: [
          {
            path: '/login',
            lazy: { Component: async () => (await import('./pages/LoginPage')).LoginPage },
          },
        ],
      },
      // Open to everyone: a logged-in person may also follow a reset or invitation link.
      {
        path: '/forgot-password',
        lazy: {
          Component: async () => (await import('./pages/ForgotPasswordPage')).ForgotPasswordPage,
        },
      },
      {
        path: '/set-password',
        lazy: { Component: async () => (await import('./pages/SetPasswordPage')).SetPasswordPage },
      },
      {
        path: '/',
        element: <RequireAuth />,
        children: [
          {
            element: <AppLayout />,
            children: [
              { index: true, element: <Navigate to="/calendar" replace /> },
              ...modules.map((module) => ({
                path: module.path,
                element: (
                  <RequirePermission anyOf={module.anyOf}>
                    <ComingSoonPage moduleKey={module.key} />
                  </RequirePermission>
                ),
              })),
              { path: '*', element: <Navigate to="/" replace /> },
            ],
          },
        ],
      },
    ],
  },
])
