import { createBrowserRouter, Navigate } from 'react-router'

import { GuestOnly } from './auth/GuestOnly'
import { RequireAuth } from './auth/RequireAuth'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { SetPasswordPage } from './pages/SetPasswordPage'

export const router = createBrowserRouter([
  { element: <GuestOnly />, children: [{ path: '/login', element: <LoginPage /> }] },
  // Open to everyone: a logged-in person may also follow a reset or invitation link.
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/set-password', element: <SetPasswordPage /> },
  { path: '/', element: <RequireAuth />, children: [{ index: true, element: <HomePage /> }] },
  { path: '*', element: <Navigate to="/" replace /> },
])
