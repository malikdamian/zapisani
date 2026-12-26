import { afterEach, beforeEach, vi } from 'vitest'

type Options = { callback: (token: string) => void; 'error-callback': () => boolean }

/** One object for all tests: the page loads Cloudflare's script once. */
export const turnstile = {
  fails: false,
  tokens: 0,
  answer: (() => undefined) as () => void,
  render: (_box: HTMLElement, options: Options) => {
    turnstile.answer = () =>
      turnstile.fails
        ? options['error-callback']()
        : options.callback(`token-${(turnstile.tokens += 1)}`)
    return 'widget'
  },
  execute: () => turnstile.answer(),
  reset: () => undefined,
  remove: () => undefined,
}

/** Cloudflare's check without Cloudflare. Goes after `setUpPage()`. */
export function setUpTurnstile() {
  beforeEach(() => {
    Object.assign(turnstile, { fails: false, tokens: 0 })
    document.cookie = 'csrftoken=abc'
    vi.stubGlobal('turnstile', turnstile)
    // jsdom loads no scripts, so the tag only says that it is ready.
    vi.spyOn(document.head, 'append').mockImplementation((script) => {
      setTimeout(() => (script as HTMLScriptElement).onload?.(new Event('load')))
    })
  })
  afterEach(() => vi.restoreAllMocks())
}
