import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import { ApiError, apiErrorMessages } from './api/client'
import {
  getOnlineMeRetrieveQueryKey,
  onlineBookingsCreate,
  onlinePhoneCheckCreate,
  useOnlineMeRetrieve,
} from './api/generated/endpoints'
import type { OnlineClient } from './api/generated/model'
import { newKey } from './draft'
import { useChoice, useGoTo, useSalon, useStepLink, visitQueryKey } from './salon'
import { startOf } from './times'

const NOBODY: OnlineClient = { phone: '', first_name: '', last_name: '' }

/** Who this browser is remembered as. When that cannot be read, the client types her data. */
export function useRememberedClient() {
  const { slug } = useSalon()
  const cache = useQueryClient()
  const { data, isPending } = useOnlineMeRetrieve(slug)
  const remember = (client: OnlineClient) =>
    cache.setQueryData(getOnlineMeRetrieveQueryKey(slug), client)
  return { client: data ?? NOBODY, isPending, remember, forget: () => remember(NOBODY) }
}

/** "krok 2 z 4". Only a phone that is not remembered needs the step with the code. */
export function useStepCounter(number: 2 | 3): string {
  const { t } = useTranslation()
  const { client, isPending } = useRememberedClient()
  return isPending ? '' : t('step', { number, all: client.phone ? 3 : 4 })
}

export function refusalOf(error: unknown): { code: string; detail: string } | null {
  if (!(error instanceof ApiError) || typeof error.data !== 'object' || !error.data) return null
  const { code, detail } = error.data as Record<string, unknown>
  return typeof code === 'string' && typeof detail === 'string' ? { code, detail } : null
}

/** Runs one thing at a time and keeps the text of its error for the page. */
export function useAction() {
  const { t } = useTranslation()
  const [isRunning, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // A double tap comes before the button is disabled, and it must not book twice.
  const isBusy = useRef(false)
  const run = async (action: () => Promise<unknown>) => {
    if (isBusy.current) return
    isBusy.current = true
    setRunning(true)
    setError(null)
    try {
      await action()
    } catch (problem) {
      const { message, fields } = apiErrorMessages(problem)
      setError(message ?? Object.values(fields)[0] ?? t('errors.action'))
    } finally {
      isBusy.current = false
      setRunning(false)
    }
  }
  return { run, isRunning, error, setError }
}

export type Action = ReturnType<typeof useAction>

/** The person check and the SMS with a code. */
export function useSendCode(getToken: () => Promise<string>) {
  const { t } = useTranslation()
  const { slug, updateDraft } = useSalon()
  return async (phone: string) => {
    let token: string
    try {
      token = await getToken()
    } catch {
      throw new ApiError(0, { detail: t('errors.personCheck') })
    }
    const { id } = await onlinePhoneCheckCreate(slug, { phone, turnstile_token: token })
    updateDraft({ check: { id, phone, sentAt: Date.now() } })
  }
}

/** Told once, on the way back to the hours: somebody else has just taken the chosen hour, or the
 * client has another visit then. Kept with the entry in the browser's history, so it is gone after
 * the next choice. */
export type RefusedHour = { time: string; reason: 'taken' | 'overlapping' }

const BY_PHONE_ONLY = ['blocked', 'too_many_visits', 'same_service']

/** Books the chosen visit and opens what comes next. */
export function useBook() {
  const cache = useQueryClient()
  const navigate = useNavigate()
  const { slug, draft, updateDraft } = useSalon()
  const [choice] = useChoice()
  const goTo = useGoTo()
  const link = useStepLink()
  const { forget } = useRememberedClient()

  return async (name: { firstName: string; lastName: string }) => {
    if (!choice.day || !choice.time) return
    const wanted = {
      services: choice.services,
      person: choice.person,
      starts_at: startOf(choice.day, choice.time),
    }
    // Another visit needs another key, or the server would return the one booked before.
    const visit = JSON.stringify(wanted)
    const request = draft.request?.visit === visit ? draft.request : { key: newKey(), visit }
    updateDraft({ request })
    try {
      const booked = await onlineBookingsCreate(slug, {
        ...wanted,
        request_key: request.key,
        first_name: name.firstName.trim(),
        last_name: name.lastName.trim(),
        note: draft.note?.trim() ?? '',
        wants_promotions: draft.wantsPromotions,
      })
      cache.setQueryData(visitQueryKey(slug, booked.key), booked)
      // Now with the name, so that the next visit needs no form.
      void cache.invalidateQueries({ queryKey: getOnlineMeRetrieveQueryKey(slug) })
      void cache.invalidateQueries({ queryKey: [`/api/public/${slug}/times/`] })
      updateDraft({ note: null, wantsPromotions: false, request: null })
      // Not the code step: "back" must not lead to a code that was used.
      void navigate(`/${slug}/done#${booked.key}`, { replace: true })
    } catch (error) {
      const refusal = refusalOf(error)
      if (refusal?.code === 'taken' || refusal?.code === 'overlapping') {
        const refusedHour: RefusedHour = { time: choice.time, reason: refusal.code }
        updateDraft({ request: null })
        void cache.invalidateQueries({ queryKey: [`/api/public/${slug}/times/`] })
        void navigate(link('time', { time: null }), { state: { refusedHour } })
      } else if (refusal && BY_PHONE_ONLY.includes(refusal.code)) {
        updateDraft({ refusal })
        goTo('call')
      } else if (refusal?.code === 'phone_needed') {
        forget()
        throw error
      } else {
        throw error
      }
    }
  }
}
