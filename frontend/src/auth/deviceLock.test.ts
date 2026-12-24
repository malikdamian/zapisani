import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiFetch } from '../api/client'

const lockDevice = vi.hoisted(() => vi.fn())
vi.mock('./deviceLock', () => ({ lockDevice }))

function answer(status: number) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        new Response('{"code":"locked"}', {
          status,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    ),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  lockDevice.mockClear()
})

describe('device lock', () => {
  it('starts with the first 423 of any request', async () => {
    answer(423)
    await expect(apiFetch('/api/clients/')).rejects.toBeInstanceOf(ApiError)
    expect(lockDevice).toHaveBeenCalledOnce()
  })

  it('does not start with other errors', async () => {
    answer(403)
    await expect(apiFetch('/api/clients/')).rejects.toBeInstanceOf(ApiError)
    expect(lockDevice).not.toHaveBeenCalled()
  })
})
