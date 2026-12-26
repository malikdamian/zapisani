// @vitest-environment jsdom
import { act, useRef } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useResultKeys } from './useResultKeys'

const open = vi.fn()

function Search({ results, ready = true }: { results: string[]; ready?: boolean }) {
  const list = useRef<HTMLDivElement>(null)
  const { field, onKeyDown } = useResultKeys(list, ready)
  return (
    <>
      <input ref={field} onKeyDown={onKeyDown} />
      <div ref={list} onKeyDown={onKeyDown}>
        {results.map((name) => (
          <button key={name} data-result onClick={() => open(name)}>
            {name}
          </button>
        ))}
        <button data-result="action" onClick={() => open('add')}>
          add
        </button>
      </div>
    </>
  )
}

let root: Root
const show = (results: string[], ready = true) =>
  act(() => root.render(<Search results={results} ready={ready} />))
const press = (key: string) =>
  act(() => {
    document.activeElement?.dispatchEvent(
      new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }),
    )
  })
const focused = () => document.activeElement?.textContent
const focusField = () => act(() => document.querySelector('input')?.focus())

beforeEach(() => {
  open.mockClear()
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('requestAnimationFrame', (run: () => void) => {
    run()
    return 0
  })
  root = createRoot(document.body.appendChild(document.createElement('div')))
})

afterEach(() => {
  act(() => root.unmount())
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('the keyboard of a search', () => {
  it('moves between the field and the results', () => {
    show(['Ewa', 'Ola'])
    focusField()

    press('ArrowDown')
    press('ArrowDown')
    expect(focused()).toBe('Ola')
    press('ArrowUp')
    expect(focused()).toBe('Ewa')
    press('ArrowUp')
    expect(document.activeElement?.tagName).toBe('INPUT')
  })

  it('opens the only result with Enter', () => {
    show(['Ewa'])
    focusField()
    press('Enter')

    expect(open).toHaveBeenCalledExactlyOnceWith('Ewa')
  })

  it('goes to the first of several results, and to the action when nothing is found', () => {
    show(['Ewa', 'Ola'])
    focusField()
    press('Enter')
    expect(focused()).toBe('Ewa')

    show([])
    focusField()
    press('Enter')
    expect(focused()).toBe('add')
    expect(open).not.toHaveBeenCalled()
  })

  it('waits for the results of the typed text, unless typing goes on', () => {
    show(['Ola'], false)
    focusField()
    press('Enter')
    expect(open).not.toHaveBeenCalled()
    show(['Ewa'])
    expect(open).toHaveBeenCalledExactlyOnceWith('Ewa')

    show(['Ewa'], false)
    press('Enter')
    press('b')
    show(['Ewa'])
    expect(open).toHaveBeenCalledOnce()
  })
})
