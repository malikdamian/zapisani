import { ActionIcon, Box, Button, Group, Loader, Stack, Text } from '@mantine/core'
import { IconMessage } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { WaitlistEntry, WaitlistSlot } from '../../../api/generated/model'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useWaitlistSlotsList } from '../../../api/generated/waitlist/waitlist'
import { useCurrentUser } from '../../../auth/useMe'
import { formatHour, formatWeekdayDate } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { SendMessageModal } from '../../messages/send/SendMessageModal'
import { pickerName } from '../calendar'
import { bookablePeople } from '../visitForm'
import type { VisitDraft } from '../VisitModal'
import { visitDraft } from './freed'

type Props = { entry: WaitlistEntry; isPhone?: boolean; onBook: (draft: VisitDraft) => void }

/** "Sprawdź terminy" (WL-3): her next free times; clicking one opens the visit form, and the icon
 * next to it the SMS with this time (WL-4). */
export function EntrySlots({ entry, isPhone, onBook }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const staff = useStaffMembersList()
  const slots = useWaitlistSlotsList(entry.id)
  const [offered, setOffered] = useState<WaitlistSlot | null>(null)
  const people = staff.data ?? []
  const bookable = new Set(bookablePeople(people, me).map((item) => item.id))
  const name = (id: number) => {
    const person = people.find((item) => item.id === id)
    return person ? pickerName(person, people) : '–'
  }
  if (slots.isPending) return <Loader size="sm" m="sm" />
  if (slots.isError) {
    return (
      <Group gap="sm" p="sm">
        <Text size="sm">{t('waitlist.slots.failed')}</Text>
        <Button size="xs" variant="default" onClick={() => void slots.refetch()}>
          {t('common.retry')}
        </Button>
      </Group>
    )
  }
  const found = slots.data
  const others = found.some((slot) => !bookable.has(slot.staff_member))
  const Row = isPhone ? Stack : Group

  return (
    <Box bg="gray.0" p="sm" style={{ borderRadius: 'var(--mantine-radius-md)' }}>
      <Text size="sm" fw={600} mb={found.length > 0 ? 8 : 0}>
        {t(found.length > 0 ? 'waitlist.slots.title' : 'waitlist.slots.none')}
      </Text>
      <Row gap={8}>
        {found.map((slot) => {
          const label = [
            formatWeekdayDate(slot.starts_at),
            formatHour(slot.starts_at),
            name(slot.staff_member),
          ].join(' · ')
          return (
            <Group key={`${slot.staff_member}-${slot.starts_at}`} gap={4} wrap="nowrap">
              <Button
                variant="outline"
                h={isPhone ? 44 : undefined}
                flex={isPhone ? 1 : undefined}
                disabled={!bookable.has(slot.staff_member)}
                onClick={() => onBook(visitDraft(entry, slot))}
              >
                {label}
              </Button>
              <ActionIcon
                variant="default"
                size={isPhone ? 44 : 36}
                aria-label={t('waitlist.slots.sms', { slot: label })}
                title={t('waitlist.slots.sms', { slot: label })}
                onClick={() => setOffered(slot)}
              >
                <IconMessage size={16} />
              </ActionIcon>
            </Group>
          )
        })}
      </Row>
      <Text size="xs" c="dimmed" mt={8}>
        {t(found.length > 0 ? 'waitlist.slots.hint' : 'waitlist.slots.noneHint')}
        {others && ` ${t('waitlist.slots.notYours')}`}
      </Text>
      <SendMessageModal
        opened={offered !== null}
        onClose={() => setOffered(null)}
        channel="sms"
        clientName={clientName(entry.client_info)}
        offer={
          offered
            ? {
                entry: entry.id,
                staff_member: offered.staff_member,
                starts_at: offered.starts_at,
              }
            : undefined
        }
      />
    </Box>
  )
}
