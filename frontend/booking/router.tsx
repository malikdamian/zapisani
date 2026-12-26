import { createBrowserRouter, type RouteObject } from 'react-router'

import { NotFound } from './NotFound'
import { SalonPage } from './SalonPage'
import { CallPage } from './steps/CallPage'
import { CodeStep } from './steps/CodeStep'
import { DetailsStep } from './steps/DetailsStep'
import { DonePage } from './steps/DonePage'
import { ServicesStep } from './steps/ServicesStep'
import { TextPage } from './steps/TextPage'
import { TimeStep } from './steps/TimeStep'
import { VisitPage } from './visits/VisitPage'
import { VisitsPage } from './visits/VisitsPage'

export const routes: RouteObject[] = [
  {
    path: '/:slug',
    element: <SalonPage />,
    children: [
      { index: true, element: <ServicesStep /> },
      { path: 'time', element: <TimeStep /> },
      { path: 'details', element: <DetailsStep /> },
      { path: 'code', element: <CodeStep /> },
      { path: 'call', element: <CallPage /> },
      { path: 'done', element: <DonePage /> },
      { path: 'visits', element: <VisitsPage /> },
      { path: 'w', element: <VisitPage /> },
      { path: 'terms', element: <TextPage name="terms" /> },
      { path: 'privacy', element: <TextPage name="privacy_notice" /> },
    ],
  },
  { path: '*', element: <NotFound /> },
]

export const createRouter = () => createBrowserRouter(routes)
