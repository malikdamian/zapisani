import type { CommissionRate } from '../../../api/generated/model'

/** "default", "c12" (category 12) or "s34" (service 34): what a rate is for. */
export type TargetKey = string

export const DEFAULT_TARGET: TargetKey = 'default'

export function targetKey(row: Pick<CommissionRate, 'category' | 'service'>): TargetKey {
  if (row.service) return `s${row.service}`
  if (row.category) return `c${row.category}`
  return DEFAULT_TARGET
}

export function parseTarget(key: TargetKey): { category: number | null; service: number | null } {
  const id = Number(key.slice(1))
  if (key.startsWith('s')) return { category: null, service: id }
  if (key.startsWith('c')) return { category: id, service: null }
  return { category: null, service: null }
}

/** The rate of each target valid on ``date``; targets that follow the broader rate are left out. */
export function ratesOn(
  rows: readonly CommissionRate[],
  date: string,
): Map<TargetKey, CommissionRate> {
  const latest = new Map<TargetKey, CommissionRate>()
  for (const row of rows) {
    if (row.valid_from > date) continue
    const key = targetKey(row)
    const known = latest.get(key)
    if (!known || row.valid_from > known.valid_from) latest.set(key, row)
  }
  return new Map([...latest].filter(([, row]) => row.rate !== null))
}

/** Rows that start after ``date``, the soonest first. */
export function plannedRates(rows: readonly CommissionRate[], date: string): CommissionRate[] {
  return rows
    .filter((row) => row.valid_from > date)
    .sort((a, b) => a.valid_from.localeCompare(b.valid_from))
}

/** Every row, the newest first: the history of the person's rates. */
export function rateHistory(rows: readonly CommissionRate[]): CommissionRate[] {
  return [...rows].sort((a, b) => b.valid_from.localeCompare(a.valid_from) || b.id - a.id)
}
