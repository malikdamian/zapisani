import { useSearchParams } from 'react-router'

import { type Period, type PeriodMode, parsePeriod, tabPeriod, withPeriod } from './period'

/** The module's period from the page address, as the tab shows it, and a way to change it. */
export function useFinancePeriod(mode: PeriodMode = 'any'): [Period, (period: Period) => void] {
  const [params, setParams] = useSearchParams()
  const period = tabPeriod(parsePeriod(params), mode)
  const setPeriod = (next: Period) =>
    setParams((current) => withPeriod(current, next), { replace: true })
  return [period, setPeriod]
}
