import { type KeyboardEvent, type RefObject, useCallback, useEffect, useRef } from 'react'

const RESULT = '[data-result]'

/** The keyboard of a search field and its results, the elements marked with `data-result`. The
 * arrows move between them and Enter opens the one with the focus. Enter in the field opens the
 * only result; with several it goes to the first one, so nobody is chosen by accident. An action
 * under the results, marked `data-result="action"`, is not a result to open that way.
 * ``ready``: the results shown belong to the text typed. Enter pressed earlier waits for them. */
export function useResultKeys(list: RefObject<HTMLElement | null>, ready: boolean) {
  const field = useRef<HTMLInputElement>(null)
  const waiting = useRef(false)

  const enter = useCallback(() => {
    const items = [...(list.current?.querySelectorAll<HTMLElement>(RESULT) ?? [])]
    const found = items.filter((item) => item.dataset.result !== 'action')
    if (found.length === 1) found[0].click()
    else items[0]?.focus()
  }, [list])

  useEffect(() => {
    if (!ready || !waiting.current) return
    waiting.current = false
    // The results may appear a moment after the answer.
    const frame = requestAnimationFrame(enter)
    return () => cancelAnimationFrame(frame)
  }, [ready, enter])

  const onKeyDown = (event: KeyboardEvent) => {
    const inField = event.target === field.current
    if (inField) waiting.current = false
    if (event.key === 'Enter' && inField) {
      event.preventDefault()
      if (ready) enter()
      else waiting.current = true
      return
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    const items = [...(list.current?.querySelectorAll<HTMLElement>(RESULT) ?? [])]
    const current = items.findIndex((item) => item === event.target)
    if (items.length === 0 || (current === -1 && !inField)) return
    event.preventDefault()
    if (event.key === 'ArrowDown') items[Math.min(current + 1, items.length - 1)].focus()
    else if (current > 0) items[current - 1].focus()
    else field.current?.focus()
  }
  return { field, onKeyDown }
}
