import {
  Alert,
  Anchor,
  Button,
  Divider,
  Group,
  Popover,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconAlertTriangle, IconSearch } from '@tabler/icons-react'
import { keepPreviousData } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Fragment, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'

import { useBookingsQuickSearchList } from '../api/generated/bookings/bookings'
import type { NextVisit } from '../api/generated/model'
import { useServicesList } from '../api/generated/services/services'
import { useStaffMembersList } from '../api/generated/staff/staff'
import { readsClients, seesEveryone } from '../auth/access'
import { useCurrentUser } from '../auth/useMe'
import { useResultKeys } from '../components/useResultKeys'
import { APP_TIME_ZONE, formatPhone, formatTime } from '../lib/format'
import { staffName, visitPath } from '../pages/calendar/calendar'
import { type VisitDraft, VisitModal } from '../pages/calendar/VisitModal'
import { canBook, phoneFromSearch } from '../pages/calendar/visitForm'
import { clientName } from '../pages/clients/clients'

// The mockup searches from the third character on.
const MIN_QUERY = 3

/** The search in the header (CAL-7): a few digits of the phone or a name, from any screen. */
export function QuickSearch() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const me = useCurrentUser()
  const bookable = canBook(me)
  const [value, setValue] = useState('')
  const [opened, setOpened] = useState(false)
  const [draft, setDraft] = useState<VisitDraft | null>(null)
  const [query] = useDebouncedValue(value.trim(), 200)
  const searching = query.length >= MIN_QUERY
  const results = useBookingsQuickSearchList(
    { q: query },
    { query: { enabled: searching, placeholderData: keepPreviousData } },
  )
  const services = useServicesList({ query: { enabled: searching } })
  const staff = useStaffMembersList({ query: { enabled: searching } })
  const phone = phoneFromSearch(query)
  const found = searching ? (results.data ?? []) : []

  const list = useRef<HTMLDivElement>(null)
  const { field, onKeyDown } = useResultKeys(
    list,
    searching && results.isSuccess && !results.isPlaceholderData && query === value.trim(),
  )

  const close = () => {
    setOpened(false)
    setValue('')
  }
  // The calendar of someone who sees only their own visits would not show another person's.
  const opensVisit = (visit: NextVisit) =>
    seesEveryone(me) || visit.staff_member === me.staff_member
  const nextVisit = (visit: NextVisit | null) => {
    if (!visit) return t('quickSearch.noNextVisit')
    const day = dayjs(visit.starts_at).tz(APP_TIME_ZONE).format('dd DD.MM')
    const service = services.data?.find((item) => item.id === visit.service)
    const person = staff.data?.find((item) => item.id === visit.staff_member)
    return t('quickSearch.nextVisit', {
      when: `${day.charAt(0).toUpperCase()}${day.slice(1)}, ${formatTime(visit.starts_at)}`,
      details: [service?.name, person && staffName(person)].filter(Boolean).join(' · '),
    })
  }

  return (
    <>
      <Popover
        opened={opened && searching && (results.isSuccess || results.isPlaceholderData)}
        onChange={setOpened}
        width={380}
        position="bottom-start"
        shadow="md"
        trapFocus={false}
        returnFocus
      >
        <Popover.Target>
          <TextInput
            aria-label={t('quickSearch.label')}
            placeholder={t('quickSearch.placeholder')}
            leftSection={<IconSearch size={16} />}
            value={value}
            onChange={(event) => {
              setValue(event.currentTarget.value)
              setOpened(true)
            }}
            onFocus={() => setOpened(true)}
            ref={field}
            onKeyDown={(event) => {
              if (event.key === 'Escape') setOpened(false)
              else onKeyDown(event)
            }}
            w={{ base: 150, xs: 220, sm: 300 }}
          />
        </Popover.Target>
        <Popover.Dropdown p="xs">
          {found.length === 0 ? (
            <Stack gap="xs" ref={list} onKeyDown={onKeyDown}>
              <Text size="sm">
                {phone
                  ? t('quickSearch.noPhone', { phone: query })
                  : t('quickSearch.noName', { name: query })}
              </Text>
              {bookable && (
                <Anchor
                  component="button"
                  type="button"
                  size="sm"
                  ta="left"
                  data-result="action"
                  onClick={() => {
                    setDraft({ newClient: { phone } })
                    close()
                  }}
                >
                  {phone ? t('quickSearch.addWithPhone') : t('quickSearch.add')}
                </Anchor>
              )}
            </Stack>
          ) : (
            <Stack gap="xs" ref={list} onKeyDown={onKeyDown}>
              {found.map((result, index) => (
                <Fragment key={result.client.id}>
                  {index > 0 && <Divider />}
                  <Stack gap={4}>
                    <Group justify="space-between" wrap="nowrap">
                      {readsClients(me) ? (
                        <Anchor
                          component={Link}
                          to={`/clients/${result.client.id}`}
                          onClick={close}
                          c="inherit"
                          fw={600}
                          truncate
                          data-result
                          data-touch
                        >
                          {clientName(result.client)}
                        </Anchor>
                      ) : (
                        <Text fw={600} truncate>
                          {clientName(result.client)}
                        </Text>
                      )}
                      <Text size="sm" c="dimmed" style={{ flex: 'none' }}>
                        {result.client.phone ? formatPhone(result.client.phone) : ''}
                      </Text>
                    </Group>
                    {result.client.alert && (
                      <Alert
                        color="orange"
                        variant="light"
                        p={6}
                        icon={<IconAlertTriangle size={14} />}
                      >
                        <Text size="xs">{result.client.alert}</Text>
                      </Alert>
                    )}
                    {result.next_visit && opensVisit(result.next_visit) ? (
                      <Anchor
                        component={Link}
                        to={visitPath(result.next_visit.booking, result.next_visit.starts_at)}
                        onClick={close}
                        size="xs"
                        data-touch
                      >
                        {nextVisit(result.next_visit)}
                      </Anchor>
                    ) : (
                      <Text size="xs" c="dimmed">
                        {nextVisit(result.next_visit)}
                      </Text>
                    )}
                    <Group gap="xs">
                      {bookable && (
                        <Button
                          size="compact-sm"
                          // Without the client card, booking is what Enter opens.
                          data-result={readsClients(me) ? undefined : true}
                          onClick={() => {
                            setDraft({ client: result.client })
                            close()
                          }}
                        >
                          {t('clients.card.book')}
                        </Button>
                      )}
                      {readsClients(me) && (
                        <Button
                          size="compact-sm"
                          variant="default"
                          onClick={() => {
                            close()
                            void navigate(`/clients/${result.client.id}`)
                          }}
                        >
                          {t('quickSearch.card')}
                        </Button>
                      )}
                    </Group>
                  </Stack>
                </Fragment>
              ))}
            </Stack>
          )}
        </Popover.Dropdown>
      </Popover>
      <VisitModal opened={draft !== null} draft={draft ?? {}} onClose={() => setDraft(null)} />
    </>
  )
}
