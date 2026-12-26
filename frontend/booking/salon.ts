import { useNavigate, useOutletContext, useSearchParams } from 'react-router'

import type { OnlineSalon } from './api/generated/model'
import { type Choice, readChoice, writeChoice } from './choice'

export type SalonContext = {
  /** The salon's part of the address. */
  slug: string
  salon: OnlineSalon
  /** Loads the salon's offer again: it may have changed while the page was open. */
  reload: () => void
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

export const STEPS = { services: '', time: '/time', details: '/details' } as const
export type Step = keyof typeof STEPS

/** The address of a step with the present choice. */
export function useStepLink(): (step: Step) => string {
  const { slug } = useSalon()
  const [choice] = useChoice()
  return (step) => `/${slug}${STEPS[step]}?${writeChoice(choice)}`
}

export function useGoTo(): (step: Step) => void {
  const navigate = useNavigate()
  const link = useStepLink()
  return (step) => void navigate(link(step))
}

export function phoneLink(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, '')}`
}
