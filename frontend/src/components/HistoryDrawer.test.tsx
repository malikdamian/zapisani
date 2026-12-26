import { MantineProvider } from '@mantine/core'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, test } from 'vitest'

import type { HistoryEntry } from '../api/generated/model'
import '../i18n'
import { HistoryTimeline } from './HistoryDrawer'

const entry = (id: number, fields: Partial<HistoryEntry>): HistoryEntry => ({
  id,
  date: '2026-12-26T09:00:00Z',
  action: 'changed',
  user: null,
  by_client: false,
  changes: [],
  ...fields,
})

test('each change says who made it', () => {
  const user = { first_name: 'Ania', last_name: 'Kowal', email: 'ania@example.com' }
  const data = [entry(1, { user }), entry(2, { by_client: true }), entry(3, {})]

  const html = renderToStaticMarkup(
    <MantineProvider>
      <HistoryTimeline
        history={{ data, isPending: false, isError: false, refetch: () => undefined }}
      />
    </MantineProvider>,
  )

  const authors = [...html.matchAll(/ · ([^<]+)</g)].map((match) => match[1])
  expect(authors).toEqual(['Ania Kowal', 'Klientka (online)', 'System'])
})
