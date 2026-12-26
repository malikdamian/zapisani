import { createBrowserRouter, type RouteObject } from 'react-router'

import { NotFound } from './NotFound'
import { SalonPage } from './SalonPage'
import { DetailsStep } from './steps/DetailsStep'
import { ServicesStep } from './steps/ServicesStep'
import { TimeStep } from './steps/TimeStep'

export const routes: RouteObject[] = [
  {
    path: '/:slug',
    element: <SalonPage />,
    children: [
      { index: true, element: <ServicesStep /> },
      { path: 'time', element: <TimeStep /> },
      { path: 'details', element: <DetailsStep /> },
    ],
  },
  { path: '*', element: <NotFound /> },
]

export const createRouter = () => createBrowserRouter(routes)
