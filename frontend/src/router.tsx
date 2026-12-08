import { createBrowserRouter, Navigate, Outlet, type RouteObject } from 'react-router'

import { GuestOnly } from './auth/GuestOnly'
import { RequireAuth } from './auth/RequireAuth'
import { RequirePermission } from './auth/RequirePermission'
import { FullPageLoader } from './components/FullPageLoader'
import { AppLayout } from './layout/AppLayout'
import { type ModuleKey, modules } from './layout/modules'
import { ComingSoonPage } from './pages/ComingSoonPage'
import { SettingsIndex, SettingsLayout } from './pages/settings/SettingsLayout'
import { settingsTabs } from './pages/settings/tabs'

// Modules that are built have their own routes; the others show "Wkrótce".
const moduleRoutes: Partial<Record<ModuleKey, RouteObject[]>> = {
  settings: [
    {
      element: <SettingsLayout />,
      children: [
        { index: true, element: <SettingsIndex /> },
        {
          path: settingsTabs.team.path,
          element: (
            <RequirePermission anyOf={settingsTabs.team.anyOf}>
              <Outlet />
            </RequirePermission>
          ),
          children: [
            {
              index: true,
              lazy: {
                Component: async () => (await import('./pages/settings/team/TeamPage')).TeamPage,
              },
            },
          ],
        },
      ],
    },
  ],
}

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
                    <Outlet />
                  </RequirePermission>
                ),
                children: moduleRoutes[module.key] ?? [
                  { index: true, element: <ComingSoonPage moduleKey={module.key} /> },
                ],
              })),
              { path: '*', element: <Navigate to="/" replace /> },
            ],
          },
        ],
      },
    ],
  },
])
