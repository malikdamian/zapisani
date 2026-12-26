// @vitest-environment jsdom
import { MantineProvider, Modal } from '@mantine/core'
import { act, useState } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import i18n from '../i18n'
import { UnsavedDialog } from './UnsavedDialog'
import { useCloseGuard, useReportChanges } from './useCloseGuard'

function Form({ onChanged }: { onChanged: (changed: boolean) => void }) {
  const [note, setNote] = useState('')
  useReportChanges([note], onChanged)
  return (
    <>
      <output>note: {note}</output>
      <button onClick={() => setNote('Kasia')}>type</button>
      <button onClick={() => setNote('')}>clear</button>
    </>
  )
}

function Window({ onClose }: { onClose: () => void }) {
  const guard = useCloseGuard(onClose)
  return (
    <>
      <Modal opened {...guard.modal}>
        <Form onChanged={guard.onChanged} />
      </Modal>
      <UnsavedDialog {...guard.dialog} />
    </>
  )
}

let root: Root
const onClose = vi.fn()

const click = (label: string) =>
  act(() => {
    const button = [...document.querySelectorAll('button')].find(
      (item) => item.textContent === label,
    )
    if (!button) throw new Error(`No button "${label}"`)
    button.click()
  })
const escape = () =>
  act(async () => {
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await new Promise((resolve) => setTimeout(resolve))
  })
const asks = () => document.body.textContent.includes(i18n.t('unsaved.text'))

beforeEach(() => {
  onClose.mockClear()
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('matchMedia', () => ({
    matches: false,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  root = createRoot(document.body.appendChild(document.createElement('div')))
  act(() =>
    root.render(
      <MantineProvider env="test">
        <Window onClose={onClose} />
      </MantineProvider>,
    ),
  )
})

afterEach(() => {
  act(() => root.unmount())
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('a form in a window', () => {
  it('closes at once without changes', async () => {
    await escape()

    expect(onClose).toHaveBeenCalledOnce()
    expect(asks()).toBe(false)
  })

  it('asks first with changes, and Esc then only answers the question', async () => {
    click('type')
    await escape()
    expect(asks()).toBe(true)

    await escape()
    expect(asks()).toBe(false)
    expect(document.body.textContent).toContain('note: Kasia')
    expect(onClose).not.toHaveBeenCalled()
  })

  it('closes when the changes may be lost', async () => {
    click('type')
    await escape()
    click(i18n.t('unsaved.leave'))

    expect(onClose).toHaveBeenCalledOnce()
  })

  it('does not ask when the changes were taken back', async () => {
    click('type')
    click('clear')
    await escape()

    expect(onClose).toHaveBeenCalledOnce()
    expect(asks()).toBe(false)
  })
})
