/** Cloudflare Turnstile: tells people from robots before an SMS is paid for (ADR 017).
 * https://developers.cloudflare.com/turnstile/get-started/client-side-rendering/ */
import { useCallback, useEffect, useRef } from 'react'

const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

type Options = {
  sitekey: string
  language: string
  size: string
  execution: 'execute'
  appearance: 'interaction-only'
  callback: (token: string) => void
  'error-callback': () => boolean
  'timeout-callback': () => void
}

type Turnstile = {
  render: (box: HTMLElement, options: Options) => string
  execute: (widget: string) => void
  reset: (widget: string) => void
  remove: (widget: string) => void
}

declare global {
  interface Window {
    turnstile?: Turnstile
  }
}

let loading: Promise<Turnstile> | null = null

function loadTurnstile(): Promise<Turnstile> {
  loading ??= new Promise<Turnstile>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error(SCRIPT)))
    script.onerror = () => reject(new Error(SCRIPT))
    document.head.append(script)
  }).catch((error: unknown) => {
    // The next try loads it again.
    loading = null
    throw error
  })
  return loading
}

/** The check runs when a code is asked for, because a token works once and only for minutes. The
 * box stays empty unless Cloudflare wants the person to do something. */
export function usePersonCheck(siteKey: string) {
  const box = useRef<HTMLDivElement>(null)
  const widget = useRef<string | null>(null)
  const answer = useRef<{ resolve: (token: string) => void; reject: () => void } | null>(null)

  useEffect(() => {
    // Early, so that the button does not wait for it. A failure comes back in getToken().
    loadTurnstile().catch(() => undefined)
    return () => {
      if (widget.current) window.turnstile?.remove(widget.current)
      widget.current = null
    }
  }, [])

  const getToken = useCallback(async (): Promise<string> => {
    const turnstile = await loadTurnstile()
    return new Promise((resolve, reject) => {
      const fail = () => reject(new Error('Turnstile gave no token'))
      answer.current = { resolve, reject: fail }
      if (!box.current) return fail()
      if (widget.current) turnstile.reset(widget.current)
      widget.current ??= turnstile.render(box.current, {
        sitekey: siteKey,
        language: 'pl',
        size: 'flexible',
        execution: 'execute',
        appearance: 'interaction-only',
        callback: (token) => answer.current?.resolve(token),
        'error-callback': () => {
          answer.current?.reject()
          return true
        },
        'timeout-callback': () => answer.current?.reject(),
      })
      turnstile.execute(widget.current)
    })
  }, [siteKey])

  return { box, getToken }
}
