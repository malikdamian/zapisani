import { Box, Button, Group, Loader, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { WaitlistEntry } from '../../../api/generated/model'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useWaitlistSlotsList } from '../../../api/generated/waitlist/waitlist'
import { useCurrentUser } from '../../../auth/useMe'
import { formatHour, formatWeekdayDate } from '../../../lib/format'
import { pickerName } from '../calendar'
import { bookablePeople } from '../visitForm'
import type { VisitDraft } from '../VisitModal'
import { visitDraft } from './freed'

type Props = { entry: WaitlistEntry; isPhone?: boolean; onBook: (draft: VisitDraft) => void }

/** "Sprawdź terminy" (WL-3): her next free times; clicking one opens the visit form. */
export function EntrySlots({ entry, isPhone, onBook }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const staff = useStaffMembersList()
  const slots = useWaitlistSlotsList(entry.id)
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
        {found.map((slot) => (
          <Button
            key={`${slot.staff_member}-${slot.starts_at}`}
            variant="outline"
            h={isPhone ? 44 : undefined}
            disabled={!bookable.has(slot.staff_member)}
            onClick={() => onBook(visitDraft(entry, slot))}
          >
            {[
              formatWeekdayDate(slot.starts_at),
              formatHour(slot.starts_at),
              name(slot.staff_member),
            ].join(' · ')}
          </Button>
        ))}
      </Row>
      <Text size="xs" c="dimmed" mt={8}>
        {t(found.length > 0 ? 'waitlist.slots.hint' : 'waitlist.slots.noneHint')}
        {others && ` ${t('waitlist.slots.notYours')}`}
      </Text>
    </Box>
  )
}
