import { Button, Group, Paper, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Client } from '../../../api/generated/model'
import { useWaitlistList } from '../../../api/generated/waitlist/waitlist'
import { useWaitlistTexts } from './useWaitlistTexts'
import { rangeText, type WaitlistDraft } from './waitlist'
import { WaitlistModal } from './WaitlistModal'

/** What the client is waiting for, on her card; nothing when she is not on the list. */
export function ClientWaitlist({ client }: { client: Client }) {
  const { t } = useTranslation()
  const texts = useWaitlistTexts()
  const entries = useWaitlistList({ client: client.id })
  const [draft, setDraft] = useState<WaitlistDraft | null>(null)
  if (!entries.data?.length) return null
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Text fw={600}>{t('waitlist.onCard')}</Text>
        {entries.data.map((entry) => (
          <Group key={entry.id} justify="space-between" wrap="nowrap">
            <div>
              <Text size="sm">
                {texts.service(entry.service)} · {texts.who(entry.staff_members ?? [])}
              </Text>
              <Text size="sm" c="dimmed">
                {[
                  texts.when(entry.weekdays ?? [], entry.time_from, entry.time_to),
                  rangeText(entry.date_from ?? '', entry.date_to ?? ''),
                  texts.waits(entry),
                ].join(' · ')}
              </Text>
            </div>
            <Button size="xs" variant="default" onClick={() => setDraft({ entry })}>
              {t('waitlist.edit')}
            </Button>
          </Group>
        ))}
      </Stack>
      <WaitlistModal draft={draft} onClose={() => setDraft(null)} />
    </Paper>
  )
}
