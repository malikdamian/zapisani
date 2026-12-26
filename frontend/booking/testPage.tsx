/** Opens the whole page in jsdom with a pretended API. For tests with `@vitest-environment jsdom`. */
import './i18n'

import { QueryClientProvider } from '@tanstack/react-query'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, beforeEach, expect, vi } from 'vitest'

import { queryClient } from './api/queryClient'
import { routes } from './router'

export const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

type Answer = (url: string, options?: RequestInit) => Response
export const fetchMock = vi.fn<(url: string, options?: RequestInit) => Promise<Response>>()
export const answerWith = (answer: Answer) =>
  fetchMock.mockImplementation(async (url, options) => answer(url, options))

let root: Root
let router: ReturnType<typeof createMemoryRouter>

/** Also a new visit to the page: nothing is remembered but what the API remembers. */
export async function open(address: string) {
  queryClient.clear()
  act(() => root.unmount())
  root = createRoot(document.body.appendChild(document.createElement('div')))
  router = createMemoryRouter(routes, { initialEntries: [address] })
  await act(async () =>
    root.render(
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>,
    ),
  )
}

/** What a screen reader gets, without the styles that Mantine puts in the page. */
const textOf = (element: Element) => {
  const copy = element.cloneNode(true) as Element
  copy.querySelectorAll('style, [aria-hidden="true"]').forEach((hidden) => hidden.remove())
  return copy.textContent ?? ''
}
export const text = () => textOf(document.body)
const settle = () => act(async () => await new Promise((done) => setTimeout(done, 10)))
// The check stays outside act(): an error inside it would drop React's waiting work.
export const shows = (part: string, timeout = 1000) =>
  vi.waitFor(async () => {
    await settle()
    expect(text()).toContain(part)
  }, timeout)
export const buttons = () => [...document.querySelectorAll('button')]
export const button = (name: string) => {
  const found = buttons().find((element) =>
    (element.getAttribute('aria-label') ?? textOf(element)).startsWith(name),
  )
  if (!found) throw new Error(`No button "${name}"`)
  return found
}
export const click = (name: string) => act(async () => button(name).click())
export const field = (label: string) => {
  const found = [...document.querySelectorAll('label')].find((element) =>
    element.textContent?.startsWith(label),
  )
  const input = found && document.getElementById(found.htmlFor)
  if (!input) throw new Error(`No field "${label}"`)
  return input as HTMLInputElement
}
export const type = (label: string, value: string) =>
  act(async () => {
    const input = field(label)
    const prototype = Object.getPrototypeOf(input) as object
    Object.getOwnPropertyDescriptor(prototype, 'value')?.set?.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
export const address = () => {
  const { pathname, search, hash } = router.state.location
  return pathname + search + hash
}

export function setUpPage(answer: Answer) {
  beforeEach(() => {
    fetchMock.mockReset()
    answerWith(answer)
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
    vi.stubGlobal('scrollTo', vi.fn())
    vi.stubGlobal('matchMedia', () => ({
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))
    root = createRoot(document.body.appendChild(document.createElement('div')))
  })
  afterEach(() => {
    act(() => root.unmount())
    document.body.innerHTML = ''
    document.head.querySelectorAll('script').forEach((script) => script.remove())
    vi.unstubAllGlobals()
  })
}
