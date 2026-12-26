import { useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { OnlineSalon, OnlineVisit } from './api/generated/model'
import { allServices, type Choice, readChoice, writeChoice } from './choice'
import type { Draft } from './draft'

export type SalonContext = {
  /** The salon's part of the address. */
  slug: string
  salon: OnlineSalon
  /** Loads the salon's offer again: it may have changed while the page was open. */
  reload: () => void
  draft: Draft
  updateDraft: (change: Partial<Draft>) => void
}

export function useSalon(): SalonContext {
  return useOutletContext<SalonContext>()
}

export function useChoice(): [Choice, (change: Partial<Choice>) => void] {
  const { salon } = useSalon()
  const [params, setParams] = useSearchParams()
  const choice = readChoice(params, salon)
  // Replaces the entry, so "back" goes to the last step and not through every tap.
  const change = (values: Partial<Choice>) =>
    setParams(writeChoice({ ...choice, ...values }), {
      replace: true,
      preventScrollReset: true,
    })
  return [choice, change]
}

const STEPS = {
  services: '',
  time: '/time',
  details: '/details',
  code: '/code',
  call: '/call',
} as const
export type Step = keyof typeof STEPS

/** The address of a step with the present choice, or with a changed one. */
export function useStepLink(): (step: Step, change?: Partial<Choice>) => string {
  const { slug } = useSalon()
  const [choice] = useChoice()
  return (step, change) => `/${slug}${STEPS[step]}?${writeChoice({ ...choice, ...change })}`
}

export function useGoTo(): (step: Step) => void {
  const navigate = useNavigate()
  const link = useStepLink()
  return (step) => void navigate(link(step))
}

/** The hours for the same services, or the list when the salon no longer offers them all. */
export function bookAgainLink(slug: string, salon: OnlineSalon, visit: OnlineVisit): string {
  const offered = new Set(allServices(salon).map((service) => service.id))
  const ids = visit.services.map((service) => service.id)
  return ids.every((id) => offered.has(id)) ? `/${slug}/time?services=${ids}` : `/${slug}`
}

export function phoneLink(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, '')}`
}

/** The generated key does not know the visit, because its key goes in a header. */
export function visitQueryKey(slug: string, key: string) {
  return [`/api/public/${slug}/visit/`, key] as const
}
