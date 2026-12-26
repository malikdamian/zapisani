import type { ComponentType } from 'react'
import { createBrowserRouter, Navigate, Outlet, redirect, type RouteObject } from 'react-router'

import { BOOKS_VISITS, SEES_EVERYONE } from './auth/access'
import { GuestOnly } from './auth/GuestOnly'
import { RequireAuth } from './auth/RequireAuth'
import { RequirePermission } from './auth/RequirePermission'
import { FullPageLoader } from './components/FullPageLoader'
import { AppLayout, StartPage } from './layout/AppLayout'
import { type ModuleKey, modules } from './layout/modules'
import type { ModuleTab } from './layout/moduleTabs'
import { ComingSoonPage } from './pages/ComingSoonPage'
import { FinanceIndex, FinanceLayout } from './pages/finance/FinanceLayout'
import { financeTabs } from './pages/finance/tabs'
import { MessagesIndex, MessagesLayout } from './pages/messages/MessagesLayout'
import { messagesTabs } from './pages/messages/tabs'
import { ServicesIndex, ServicesLayout } from './pages/services/ServicesLayout'
import { servicesTabs } from './pages/services/tabs'
import { vouchersTabs } from './pages/vouchers/tabs'
import { VouchersIndex, VouchersLayout } from './pages/vouchers/VouchersLayout'
import { SettingsIndex, SettingsLayout } from './pages/settings/SettingsLayout'
import { StaffIndex, StaffLayout } from './pages/staff/StaffLayout'
import { staffTabs } from './pages/staff/tabs'
import { settingsTabs } from './pages/settings/tabs'

/** A tab of a module: its permissions are checked like a module's, its page loads on first use. */
function tabRoute(tab: ModuleTab, Component: () => Promise<ComponentType>): RouteObject {
  return {
    path: tab.path,
    element: (
      <RequirePermission anyOf={tab.anyOf} allOf={tab.allOf}>
        <Outlet />
      </RequirePermission>
    ),
    children: [{ index: true, lazy: { Component } }],
  }
}

// Modules that are built have their own routes; the others show "Wkrótce".
const moduleRoutes: Partial<Record<ModuleKey, RouteObject[]>> = {
  cashDesk: [
    {
      index: true,
      lazy: {
        Component: async () => (await import('./pages/finance/cashDesk/CashDeskPage')).CashDeskPage,
      },
    },
  ],
  finance: [
    {
      element: <FinanceLayout />,
      children: [
        { index: true, element: <FinanceIndex /> },
        tabRoute(
          financeTabs.dashboard,
          async () => (await import('./pages/finance/dashboard/DashboardPage')).DashboardPage,
        ),
        tabRoute(
          financeTabs.revenue,
          async () => (await import('./pages/finance/revenue/RevenuePage')).RevenuePage,
        ),
        tabRoute(
          financeTabs.expenses,
          async () => (await import('./pages/finance/expenses/ExpensesPage')).ExpensesPage,
        ),
        tabRoute(
          financeTabs.recurring,
          async () =>
            (await import('./pages/finance/recurring/RecurringExpensesPage')).RecurringExpensesPage,
        ),
        tabRoute(
          financeTabs.staffCosts,
          async () => (await import('./pages/finance/staffCosts/StaffCostsPage')).StaffCostsPage,
        ),
        tabRoute(
          financeTabs.categories,
          async () =>
            (await import('./pages/finance/categories/ExpenseCategoriesPage'))
              .ExpenseCategoriesPage,
        ),
      ],
    },
  ],
  staff: [
    {
      element: <StaffLayout />,
      children: [
        { index: true, element: <StaffIndex /> },
        tabRoute(
          staffTabs.people,
          async () => (await import('./pages/staff/people/StaffPeoplePage')).StaffPeoplePage,
        ),
        tabRoute(
          staffTabs.schedule,
          async () => (await import('./pages/staff/schedule/SchedulePage')).SchedulePage,
        ),
        tabRoute(
          staffTabs.timeOff,
          async () => (await import('./pages/staff/timeOff/TimeOffPage')).TimeOffPage,
        ),
      ],
    },
  ],
  services: [
    {
      element: <ServicesLayout />,
      children: [
        { index: true, element: <ServicesIndex /> },
        tabRoute(
          servicesTabs.priceList,
          async () => (await import('./pages/services/priceList/PriceListPage')).PriceListPage,
        ),
        tabRoute(
          servicesTabs.addOns,
          async () => (await import('./pages/services/addOns/AddOnsPage')).AddOnsPage,
        ),
        tabRoute(
          servicesTabs.packages,
          async () =>
            (await import('./pages/services/packages/PackageOffersPage')).PackageOffersPage,
        ),
        tabRoute(
          servicesTabs.forms,
          async () => (await import('./pages/services/forms/FormTemplatesPage')).FormTemplatesPage,
        ),
        tabRoute(
          servicesTabs.stations,
          async () => (await import('./pages/stations/StationsPage')).StationsPage,
        ),
        tabRoute(
          servicesTabs.import,
          async () => (await import('./pages/services/import/ImportPage')).ImportPage,
        ),
      ],
    },
  ],
  calendar: [
    {
      index: true,
      lazy: {
        Component: async () => (await import('./pages/calendar/CalendarPage')).CalendarPage,
      },
    },
    tabRoute(
      { path: 'to-close', allOf: ['close_visits'], anyOf: BOOKS_VISITS },
      async () => (await import('./pages/calendar/ToClosePage')).ToClosePage,
    ),
    tabRoute(
      { path: 'online', anyOf: SEES_EVERYONE },
      async () => (await import('./pages/calendar/online/OnlineNewsPage')).OnlineNewsPage,
    ),
    tabRoute(
      { path: 'visits/:bookingId/treatment', allOf: ['treatment_records'] },
      async () => (await import('./pages/calendar/treatment/TreatmentPage')).TreatmentPage,
    ),
    {
      path: 'waitlist',
      lazy: {
        Component: async () =>
          (await import('./pages/calendar/waitlist/WaitlistPage')).WaitlistPage,
      },
    },
  ],
  clients: [
    {
      index: true,
      lazy: {
        Component: async () => (await import('./pages/clients/ClientsPage')).ClientsPage,
      },
    },
    {
      path: 'duplicates',
      lazy: {
        Component: async () => (await import('./pages/clients/DuplicatesPage')).DuplicatesPage,
      },
    },
    tabRoute(
      { path: 'due', anyOf: ['manage_all_bookings'] },
      async () => (await import('./pages/clients/due/DueClientsPage')).DueClientsPage,
    ),
    {
      path: ':clientId',
      lazy: {
        Component: async () => (await import('./pages/clients/ClientCardPage')).ClientCardPage,
      },
    },
  ],
  payroll: [
    {
      index: true,
      lazy: {
        Component: async () => (await import('./pages/payroll/PayrollPage')).PayrollPage,
      },
    },
  ],
  reports: [
    {
      index: true,
      lazy: {
        Component: async () => (await import('./pages/reports/ReportsPage')).ReportsPage,
      },
    },
  ],
  messages: [
    {
      element: <MessagesLayout />,
      children: [
        { index: true, element: <MessagesIndex /> },
        tabRoute(
          messagesTabs.log,
          async () => (await import('./pages/messages/log/MessageLogPage')).MessageLogPage,
        ),
        {
          path: messagesTabs.campaigns.path,
          element: (
            <RequirePermission anyOf={messagesTabs.campaigns.anyOf}>
              <Outlet />
            </RequirePermission>
          ),
          children: [
            {
              index: true,
              lazy: {
                Component: async () =>
                  (await import('./pages/messages/campaigns/CampaignsPage')).CampaignsPage,
              },
            },
            {
              path: ':campaignId',
              lazy: {
                Component: async () =>
                  (await import('./pages/messages/campaigns/CampaignPage')).CampaignPage,
              },
            },
          ],
        },
        tabRoute(
          messagesTabs.templates,
          async () => (await import('./pages/messages/templates/TemplatesPage')).TemplatesPage,
        ),
        tabRoute(
          messagesTabs.care,
          async () => (await import('./pages/messages/care/CarePage')).CarePage,
        ),
        tabRoute(
          messagesTabs.settings,
          async () =>
            (await import('./pages/messages/settings/MessagingSettingsPage')).MessagingSettingsPage,
        ),
      ],
    },
  ],
  vouchers: [
    {
      element: <VouchersLayout />,
      children: [
        { index: true, element: <VouchersIndex /> },
        tabRoute(
          vouchersTabs.vouchers,
          async () => (await import('./pages/vouchers/VouchersPage')).VouchersPage,
        ),
        tabRoute(
          vouchersTabs.packages,
          async () => (await import('./pages/packages/PackagesPage')).PackagesPage,
        ),
        {
          path: `${vouchersTabs.packages.path}/sell`,
          element: (
            <RequirePermission allOf={['cash_desk', 'close_visits']}>
              <Outlet />
            </RequirePermission>
          ),
          children: [
            {
              index: true,
              lazy: {
                Component: async () =>
                  (await import('./pages/packages/SellPackagePage')).SellPackagePage,
              },
            },
          ],
        },
      ],
    },
  ],
  settings: [
    {
      element: <SettingsLayout />,
      children: [
        { index: true, element: <SettingsIndex /> },
        tabRoute(
          settingsTabs.hours,
          async () => (await import('./pages/settings/salon/pages')).HoursPage,
        ),
        tabRoute(
          settingsTabs.calendar,
          async () => (await import('./pages/settings/salon/pages')).CalendarSettingsPage,
        ),
        tabRoute(
          settingsTabs.checkout,
          async () => (await import('./pages/settings/salon/CheckoutSection')).CheckoutSection,
        ),
        tabRoute(
          settingsTabs.online,
          async () =>
            (await import('./pages/settings/online/OnlineSettingsPage')).OnlineSettingsPage,
        ),
        tabRoute(
          settingsTabs.forms,
          async () => (await import('./pages/settings/salon/FormsSection')).FormsSection,
        ),
        tabRoute(
          settingsTabs.payrollRates,
          async () =>
            (await import('./pages/settings/salon/PayrollRatesSection')).PayrollRatesSection,
        ),
        // The one page "Salon" before it was split into sections (UX-6).
        { path: '/settings/salon', element: <SettingsIndex /> },
        tabRoute(
          settingsTabs.team,
          async () => (await import('./pages/settings/team/TeamPage')).TeamPage,
        ),
        tabRoute(
          settingsTabs.import,
          async () => (await import('./pages/clients/import/ClientImportPage')).ClientImportPage,
        ),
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
      // The client's own phone, without a login (ADR 014).
      {
        path: '/karta',
        lazy: {
          Component: async () => (await import('./pages/signing/ClientPhonePage')).ClientPhonePage,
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
              { index: true, element: <StartPage /> },
              ...modules.map((module) => ({
                path: module.path,
                element: (
                  <RequirePermission anyOf={module.anyOf} allOf={module.allOf}>
                    <Outlet />
                  </RequirePermission>
                ),
                children: moduleRoutes[module.key] ?? [
                  { index: true, element: <ComingSoonPage moduleKey={module.key} /> },
                ],
              })),
              tabRoute(
                { path: '/my-earnings', anyOf: ['view_own_earnings'] },
                async () => (await import('./pages/payroll/MyEarningsPage')).MyEarningsPage,
              ),
              // Stanowiska was a module of its own before the menu was grouped (UX-2).
              {
                path: '/stations',
                element: <Navigate to={servicesTabs.stations.path} replace />,
              },
              // Kasa was a tab of Finanse before it got its own page (UXR-5).
              {
                path: '/finance/cash-desk',
                loader: ({ request }) => redirect('/cash-desk' + new URL(request.url).search),
              },
              {
                path: '*',
                lazy: {
                  Component: async () => (await import('./pages/NotFoundPage')).NotFoundPage,
                },
              },
            ],
          },
        ],
      },
    ],
  },
])
