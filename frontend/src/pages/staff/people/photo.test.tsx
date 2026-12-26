// @vitest-environment jsdom
import { act } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { StaffMember } from '../../../api/generated/model'
import { ania, json, member, openApp, press, setUpApp, shows, until } from '../../calendar/testApp'

const PHOTO = '/api/staff/members/5/photo/'
let person: StaffMember
let sent: { method: string; file: unknown }[]
let refuse: string | undefined
const drawn = vi.fn()

setUpApp((path, options) => {
  if (path === '/api/auth/me/') return json(member({ permissions: ['manage_staff'] }))
  if (path === '/api/staff/members/') return json([person])
  if (path === PHOTO) {
    const file = options?.body instanceof FormData ? options.body.get('file') : null
    sent.push({ method: options?.method ?? 'GET', file })
    if (refuse) return json({ file: [refuse] }, 400)
    person = { ...person, photo_version: options?.method === 'DELETE' ? '' : 'nowe' }
    return json(person)
  }
  if (path.startsWith('/api/')) return json([])
  return undefined
})

beforeEach(() => {
  person = ania
  sent = []
  refuse = undefined
  drawn.mockClear()
  vi.stubGlobal(
    'Image',
    class {
      src = ''
      naturalWidth = 600
      naturalHeight = 1000
      decode() {
        return this.src.includes('broken') ? Promise.reject(new Error()) : Promise.resolve()
      }
    },
  )
  vi.stubGlobal('URL', URL)
  URL.createObjectURL = (file) => `blob:${(file as File).name}`
  URL.revokeObjectURL = () => undefined
  HTMLCanvasElement.prototype.getContext = (() => ({
    fillRect: () => undefined,
    drawImage: drawn,
  })) as unknown as HTMLCanvasElement['getContext']
  HTMLCanvasElement.prototype.toBlob = (done) => done(new Blob(['jpeg'], { type: 'image/jpeg' }))
})

async function openProfile() {
  await openApp('/staff/people?person=5')
  await shows('Zdjęcie na stronie rezerwacji')
}

const chooseFile = (name: string, type = 'image/jpeg') =>
  act(async () => {
    const input = document.querySelector<HTMLInputElement>('input[type=file]')!
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [new File(['x'], name, { type })],
    })
    input.dispatchEvent(new Event('change', { bubbles: true }))
    await Promise.resolve()
  })

const photo = () => document.querySelector<HTMLImageElement>('img[alt="Zdjęcie: Ania"]')

describe('the photo in the profile', () => {
  it('is cropped, saved and removed', async () => {
    await openProfile()
    expect(photo()).toBeNull()

    await chooseFile('ania.jpg')
    await shows('Wybierz kadr')
    const frame = document.querySelector('[aria-label="Kadr zdjęcia, przesuwaj strzałkami"]')!
    await act(async () => {
      frame.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }))
    })
    await press('Zapisz zdjęcie')
    await shows('Zapisano zdjęcie.')

    // The largest square of 600 px from the middle, moved up by a twentieth.
    expect(drawn).toHaveBeenCalledWith(expect.anything(), 0, 170, 600, 600, 0, 0, 600, 600)
    expect(sent).toEqual([{ method: 'POST', file: expect.any(Blob) }])
    await until(() => expect(photo()?.getAttribute('src')).toBe(`${PHOTO}?v=nowe`))

    await press('Usuń zdjęcie')
    await shows('Usunięto zdjęcie.')
    expect(photo()).toBeNull()
    expect(sent.at(-1)?.method).toBe('DELETE')
  })

  it('says what is wrong with a file and sends nothing', async () => {
    await openProfile()

    await chooseFile('ania.pdf', 'application/pdf')
    await shows('Dodaj plik JPG, PNG lub WebP.')
    await chooseFile('broken.jpg')
    await shows('Nie udało się odczytać zdjęcia. Wybierz inne.')

    expect(document.body.textContent).not.toContain('Wybierz kadr')
    expect(sent).toEqual([])
  })

  it('shows the answer of the server in the window and keeps the profile open', async () => {
    refuse = 'Plik jest większy niż 2 MB.'
    await openProfile()
    await chooseFile('ania.jpg')
    await shows('Wybierz kadr')
    await press('Zapisz zdjęcie')
    await shows(refuse)

    await act(async () => {
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    })
    await until(() => expect(document.body.textContent).not.toContain('Wybierz kadr'))
    expect(document.body.textContent).toContain('Edytuj osobę')
  })
})
