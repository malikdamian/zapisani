import { Box, Button, Group, Paper, Stack, Text } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconMessage, IconPhone } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { WaitlistMatch } from '../../../api/generated/model'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useWaitlistMatchesList } from '../../../api/generated/waitlist/waitlist'
import { useCurrentUser } from '../../../auth/useMe'
import { formatPhone, formatTimeRange, formatWeekdayDate } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { SendMessageModal } from '../../messages/send/SendMessageModal'
import { staffName } from '../calendar'
import { bookablePeople } from '../visitForm'
import type { VisitDraft } from '../VisitModal'
import { type FreedTime, matchParams, visitDraft } from './freed'
import { CALL_RESULTS, useWaitlistActions } from './useWaitlistActions'
import { useWaitlistTexts } from './useWaitlistTexts'

type Props = {
  time: FreedTime
  /** The visit was moved, so the time is its old one. */
  moved: boolean
  onBook: (draft: VisitDraft) => void
}

/** "Na ten termin czekają N osób" (WL-3, mockup "ZwolnionyTermin"); nothing when nobody fits. */
export function FreedMatches({ time, moved, onBook }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const staff = useStaffMembersList()
  const matches = useWaitlistMatchesList(matchParams(time))
  if (!matches.data?.length) return null
  const person = staff.data?.find((item) => item.id === time.person)
  const mayBook = bookablePeople(staff.data ?? [], me).some((item) => item.id === time.person)

  return (
    <Paper withBorder radius="md" style={{ overflow: 'hidden' }}>
      <Box bg="brand.0" p="sm">
        <Text size="sm" fw={700}>
          {t(moved ? 'waitlist.freed.waiting' : 'waitlist.freed.title', {
            count: matches.data.length,
          })}
        </Text>
        <Text size="xs" c="dimmed">
          {t('waitlist.freed.time', {
            when: `${formatWeekdayDate(time.start)}, ${formatTimeRange(time.start, time.end)}`,
            person: person ? staffName(person) : '–',
          })}
        </Text>
        {!mayBook && (
          <Text size="xs" c="dimmed">
            {t('waitlist.freed.notYours')}
          </Text>
        )}
      </Box>
      {matches.data.map((match) => (
        <MatchRow
          key={match.entry.id}
          match={match}
          person={time.person}
          onBook={mayBook ? onBook : undefined}
        />
      ))}
    </Paper>
  )
}

function MatchRow({
  match,
  person,
  onBook,
}: {
  match: WaitlistMatch
  person: number
  onBook?: (draft: VisitDraft) => void
}) {
  const { t } = useTranslation()
  const texts = useWaitlistTexts()
  const actions = useWaitlistActions()
  // Easier to hit with a finger; the side panel of the desktop is narrow.
  const size = useMediaQuery('(max-width: 48em)') ? 'sm' : 'xs'
  const [noting, setNoting] = useState(false)
  const [sending, setSending] = useState(false)
  const { entry } = match
  const { phone } = entry.client_info
  const offer = { staff_member: person, starts_at: match.starts_at }

  return (
    <Stack
      gap={6}
      p="sm"
      bg={match.declined ? 'gray.1' : undefined}
      style={{ borderTop: '1px solid var(--mantine-color-gray-3)' }}
    >
      <Group justify="space-between" align="baseline" gap={4}>
        <Text size="sm" fw={600}>
          {clientName(entry.client_info)}
        </Text>
        <Text size="xs" c="dimmed">
          {texts.waits(entry)}
        </Text>
      </Group>
      <Text size="xs" c="dimmed">
        {[
          texts.service(entry.service),
          texts.who(entry.staff_members ?? []),
          texts.when(entry.weekdays ?? [], entry.time_from, entry.time_to),
        ].join(', ')}
      </Text>
      {entry.note && (
        <Text size="xs" c="dimmed" fs="italic">
          {entry.note}
        </Text>
      )}
      <Text size="sm">
        {t('waitlist.freed.fits')}{' '}
        <strong>{formatTimeRange(match.starts_at, match.ends_at)}</strong>
      </Text>
      {(match.declined || entry.last_contact) && (
        <Text size="xs" c="orange.9">
          {match.declined ? t('waitlist.freed.declined') : texts.contact(entry)}
        </Text>
      )}
      <Group gap={6}>
        <Button
          size={size}
          disabled={!onBook}
          onClick={() => onBook?.(visitDraft(entry, offer))}
          aria-label={t('waitlist.freed.bookFor', { client: clientName(entry.client_info) })}
        >
          {t('waitlist.freed.book')}
        </Button>
        {phone && (
          <Button
            component="a"
            href={`tel:${phone}`}
            size={size}
            variant="default"
            leftSection={<IconPhone size={14} />}
          >
            {formatPhone(phone)}
          </Button>
        )}
        <Button
          size={size}
          variant="default"
          leftSection={<IconMessage size={14} />}
          onClick={() => setSending(true)}
        >
          {t('waitlist.sms')}
        </Button>
        <Button
          size={size}
          variant="default"
          aria-expanded={noting}
          onClick={() => setNoting(!noting)}
        >
          {t('waitlist.freed.result')}
        </Button>
      </Group>
      {noting && (
        <Group gap={6}>
          {CALL_RESULTS.map((result) => (
            <Button
              key={result}
              size={size === 'sm' ? 'sm' : 'compact-sm'}
              radius="xl"
              variant="default"
              loading={actions.isPending}
              onClick={() => {
                actions.note(entry, result, offer)
                setNoting(false)
              }}
            >
              {t(result === 'declined' ? 'waitlist.freed.declined' : `waitlist.calls.${result}`)}
            </Button>
          ))}
        </Group>
      )}
      <SendMessageModal
        opened={sending}
        onClose={() => setSending(false)}
        channel="sms"
        clientName={clientName(entry.client_info)}
        offer={{ entry: entry.id, ...offer }}
      />
    </Stack>
  )
}
