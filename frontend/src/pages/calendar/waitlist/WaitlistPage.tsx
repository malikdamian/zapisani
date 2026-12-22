import {
  Alert,
  Anchor,
  Box,
  Button,
  Center,
  Chip,
  Drawer,
  Group,
  Loader,
  Menu,
  Paper,
  Select,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconPhone } from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Navigate } from 'react-router'

import type { WaitlistEntry } from '../../../api/generated/model'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useWaitlistList } from '../../../api/generated/waitlist/waitlist'
import { useCurrentUser } from '../../../auth/useMe'
import { MainAction } from '../../../components/MainAction'
import { MoreButton } from '../../../components/MoreButton'
import { formatPhone } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { staffName } from '../calendar'
import { CalendarTabs } from '../CalendarTabs'
import { canBook } from '../visitForm'
import { type VisitDraft, VisitModal } from '../VisitModal'
import { EntrySlots } from './EntrySlots'
import { CALL_RESULTS, useWaitlistActions } from './useWaitlistActions'
import { useWaitlistTexts } from './useWaitlistTexts'
import { rangeText, shownEntries, type WaitlistDraft, type WaitlistFilters } from './waitlist'
import { WaitlistModal } from './WaitlistModal'

const NO_FILTERS: WaitlistFilters = { expired: false, service: null, person: null }

/** Kalendarz › Oczekujące (WL-2, mockup "Oczekujace"): who is waiting for a time. */
export function WaitlistPage() {
  const me = useCurrentUser()
  return canBook(me) ? <Waitlist /> : <Navigate to="/calendar" replace />
}

function Waitlist() {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const texts = useWaitlistTexts()
  const actions = useWaitlistActions()
  const entries = useWaitlistList()
  const staff = useStaffMembersList()
  const [filters, setFilters] = useState<WaitlistFilters>(NO_FILTERS)
  const [selected, setSelected] = useState<WaitlistEntry[]>([])
  const [draft, setDraft] = useState<WaitlistDraft | null>(null)
  const [visit, setVisit] = useState<VisitDraft | null>(null)
  // Whose free times are shown under her row.
  const [checked, setChecked] = useState<number | null>(null)
  const all = entries.data ?? []
  const shown = shownEntries(all, filters)
  const expired = all.filter((entry) => entry.is_expired).length
  const chosen = shown.filter((entry) => selected.some((item) => item.id === entry.id))
  const serviceIds = [...new Set(all.map((entry) => entry.service))]
  const people = (staff.data ?? []).filter(
    (item) => item.is_active !== false && item.takes_bookings !== false,
  )
  const filter = (changes: Partial<WaitlistFilters>) => {
    setFilters({ ...filters, ...changes })
    setSelected([])
  }
  const empty = (
    <Stack gap={4} align="center" p="lg">
      <Text fw={600}>{t(filters.expired ? 'waitlist.emptyExpired' : 'waitlist.empty')}</Text>
      {!filters.expired && (
        <Text size="sm" c="dimmed" ta="center">
          {t('waitlist.emptyHint')}
        </Text>
      )}
    </Stack>
  )

  return (
    <Stack gap="sm">
      <Title order={1} size="h2">
        {t('modules.calendar')}
      </Title>
      <CalendarTabs active="waitlist" />
      <Group gap="sm">
        <Chip.Group
          value={filters.expired ? 'expired' : 'waiting'}
          onChange={(value) => filter({ expired: value === 'expired' })}
        >
          <Chip value="waiting">{t('waitlist.waiting', { count: all.length - expired })}</Chip>
          <Chip value="expired">{t('waitlist.expired', { count: expired })}</Chip>
        </Chip.Group>
        <Select
          aria-label={t('visit.service')}
          placeholder={t('waitlist.allServices')}
          data={serviceIds.map((id) => ({ value: String(id), label: texts.service(id) }))}
          value={filters.service === null ? null : String(filters.service)}
          onChange={(value) => filter({ service: value ? Number(value) : null })}
          clearable
          w={{ base: '100%', xs: 210 }}
        />
        <Select
          aria-label={t('visit.person')}
          placeholder={t('waitlist.everyone')}
          data={people.map((item) => ({ value: String(item.id), label: staffName(item) }))}
          value={filters.person === null ? null : String(filters.person)}
          onChange={(value) => filter({ person: value ? Number(value) : null })}
          clearable
          w={{ base: '100%', xs: 210 }}
        />
        <Group ml="auto">
          <MainAction onClick={() => setDraft({})}>{t('waitlist.add')}</MainAction>
        </Group>
      </Group>

      {chosen.length > 0 && !isPhone && (
        <Paper bg="brand.0" p="xs" radius="md">
          <Group gap="sm">
            <Text size="sm" fw={600} mr="auto">
              {t('waitlist.selected', { count: chosen.length })}
            </Text>
            <Button
              size="xs"
              variant="default"
              loading={actions.isPending}
              onClick={() => actions.removeMany(chosen, () => setSelected([]))}
            >
              {t('waitlist.remove')}
            </Button>
            <Button size="xs" variant="subtle" onClick={() => setSelected([])}>
              {t('waitlist.unselect')}
            </Button>
          </Group>
        </Paper>
      )}

      {entries.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('waitlist.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void entries.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : entries.isPending ? (
        <Center p="xl">
          <Loader />
        </Center>
      ) : shown.length === 0 ? (
        <Paper withBorder radius="md">
          {empty}
        </Paper>
      ) : isPhone ? (
        <EntryCards
          entries={shown}
          checked={checked}
          onCheck={setChecked}
          onEdit={(entry) => setDraft({ entry })}
          onBook={setVisit}
        />
      ) : (
        <DataTable<WaitlistEntry>
          records={shown}
          withTableBorder
          borderRadius="md"
          verticalSpacing="sm"
          selectedRecords={chosen}
          onSelectedRecordsChange={setSelected}
          selectionCheckboxProps={{ 'aria-label': t('waitlist.select') }}
          allRecordsSelectionCheckboxProps={{ 'aria-label': t('waitlist.selectAll') }}
          rowExpansion={{
            trigger: 'never',
            expanded: {
              recordIds: checked === null ? [] : [checked],
              onRecordIdsChange: () => undefined,
            },
            content: ({ record }) => (
              <Box p="sm">
                <EntrySlots entry={record} onBook={setVisit} />
              </Box>
            ),
          }}
          columns={[
            {
              accessor: 'client',
              title: t('clients.columns.name'),
              render: (entry) => (
                <>
                  <Anchor component={Link} to={`/clients/${entry.client}`} size="sm" fw={600}>
                    {clientName(entry.client_info)}
                  </Anchor>
                  <Text size="sm" c="dimmed">
                    {entry.client_info.phone
                      ? formatPhone(entry.client_info.phone)
                      : t('clients.noPhone')}
                  </Text>
                </>
              ),
            },
            {
              accessor: 'service',
              title: t('waitlist.columns.what'),
              render: (entry) => (
                <>
                  <Text size="sm" fw={500}>
                    {texts.service(entry.service)}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {texts.who(entry.staff_members ?? [])}
                  </Text>
                </>
              ),
            },
            {
              accessor: 'when',
              title: t('waitlist.columns.when'),
              render: (entry) => (
                <>
                  <Text size="sm">
                    {texts.when(entry.weekdays ?? [], entry.time_from, entry.time_to)}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {rangeText(entry.date_from ?? '', entry.date_to ?? '')}
                  </Text>
                  {entry.note && (
                    <Text size="sm" c="dimmed" fs="italic" lineClamp={2}>
                      {entry.note}
                    </Text>
                  )}
                </>
              ),
            },
            {
              accessor: 'contact',
              title: t('waitlist.columns.contact'),
              render: (entry) => (
                <>
                  <Text size="sm">{texts.contact(entry)}</Text>
                  <Text size="sm" c="dimmed">
                    {[
                      texts.waits(entry),
                      entry.created_by_name &&
                        t('waitlist.addedBy', { name: entry.created_by_name }),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </Text>
                </>
              ),
            },
            {
              accessor: 'actions',
              title: '',
              textAlign: 'right',
              render: (entry) => (
                <Group gap={6} justify="flex-end" wrap="nowrap">
                  {!entry.is_expired && (
                    <Button
                      size="xs"
                      variant="default"
                      aria-expanded={checked === entry.id}
                      onClick={() => setChecked(checked === entry.id ? null : entry.id)}
                    >
                      {t('waitlist.slots.check')}
                    </Button>
                  )}
                  <Menu position="bottom-end" withinPortal>
                    <Menu.Target>
                      <MoreButton
                        label={t('common.menu', { name: clientName(entry.client_info) })}
                      />
                    </Menu.Target>
                    <Menu.Dropdown>
                      {CALL_RESULTS.map((result) => (
                        <Menu.Item key={result} onClick={() => actions.note(entry, result)}>
                          {t(`waitlist.calls.${result}`)}
                        </Menu.Item>
                      ))}
                      <Menu.Divider />
                      {entry.is_expired && (
                        <Menu.Item onClick={() => actions.prolong(entry)}>
                          {t('waitlist.prolong')}
                        </Menu.Item>
                      )}
                      <Menu.Item onClick={() => setDraft({ entry })}>
                        {t('waitlist.edit')}
                      </Menu.Item>
                      <Menu.Item color="red" onClick={() => actions.remove(entry)}>
                        {t('waitlist.remove')}
                      </Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Group>
              ),
            },
          ]}
        />
      )}
      <WaitlistModal draft={draft} onClose={() => setDraft(null)} />
      <VisitModal opened={visit !== null} draft={visit ?? {}} onClose={() => setVisit(null)} />
    </Stack>
  )
}

type CardsProps = {
  entries: readonly WaitlistEntry[]
  checked: number | null
  onCheck: (id: number | null) => void
  onEdit: (entry: WaitlistEntry) => void
  onBook: (draft: VisitDraft) => void
}

/** The list on a phone (mockup "TelefonOczekujace"): calling is the main action, the rest is in
 * a sheet with targets of 44 px and more. */
function EntryCards({ entries, checked, onCheck, onEdit, onBook }: CardsProps) {
  const { t } = useTranslation()
  const texts = useWaitlistTexts()
  const actions = useWaitlistActions()
  const [open, setOpen] = useState<WaitlistEntry | null>(null)
  const act = (action: (entry: WaitlistEntry) => void) => () => {
    if (open) action(open)
    setOpen(null)
  }
  const item = { variant: 'subtle', color: 'dark', h: 48, justify: 'flex-start' } as const

  return (
    <>
      <Stack gap="sm" pb={72}>
        {entries.map((entry) => (
          <Paper key={entry.id} withBorder p="sm" radius="md">
            <Stack gap={6}>
              <Group justify="space-between" wrap="nowrap" align="baseline">
                <Anchor component={Link} to={`/clients/${entry.client}`} fw={600} c="dark">
                  {clientName(entry.client_info)}
                </Anchor>
                <Text size="xs" c="dimmed" style={{ flex: 'none' }}>
                  {texts.waits(entry)}
                </Text>
              </Group>
              <Text size="sm">
                {texts.service(entry.service)} · {texts.who(entry.staff_members ?? [])}
              </Text>
              <Text size="sm" c="dimmed">
                {texts.when(entry.weekdays ?? [], entry.time_from, entry.time_to)} ·{' '}
                {rangeText(entry.date_from ?? '', entry.date_to ?? '')}
              </Text>
              {entry.note && (
                <Text size="sm" c="dimmed" fs="italic">
                  {entry.note}
                </Text>
              )}
              <Text size="sm" c="dimmed">
                {texts.contact(entry)}
              </Text>
              <Group gap="xs" wrap="nowrap">
                {entry.client_info.phone ? (
                  <Button
                    component="a"
                    href={`tel:${entry.client_info.phone}`}
                    h={44}
                    flex={1}
                    leftSection={<IconPhone size={16} />}
                  >
                    {t('waitlist.call')}
                  </Button>
                ) : (
                  <Text size="sm" c="dimmed" flex={1}>
                    {t('clients.noPhone')}
                  </Text>
                )}
                {!entry.is_expired && (
                  <Button
                    variant="default"
                    h={44}
                    flex={1}
                    aria-expanded={checked === entry.id}
                    onClick={() => onCheck(checked === entry.id ? null : entry.id)}
                  >
                    {t('waitlist.slots.short')}
                  </Button>
                )}
                <MoreButton
                  label={t('common.menu', { name: clientName(entry.client_info) })}
                  onClick={() => setOpen(entry)}
                  style={{ width: 44, height: 44 }}
                />
              </Group>
              {checked === entry.id && <EntrySlots entry={entry} isPhone onBook={onBook} />}
            </Stack>
          </Paper>
        ))}
      </Stack>
      <Drawer
        opened={open !== null}
        onClose={() => setOpen(null)}
        position="bottom"
        // Only as tall as its actions, from the bottom edge.
        styles={{ inner: { alignItems: 'flex-end' }, content: { height: 'auto' } }}
        title={open ? clientName(open.client_info) : ''}
      >
        <Stack gap={0}>
          {CALL_RESULTS.map((result) => (
            <Button key={result} {...item} onClick={act((entry) => actions.note(entry, result))}>
              {t(`waitlist.calls.${result}`)}
            </Button>
          ))}
          {open?.is_expired && (
            <Button {...item} onClick={act(actions.prolong)}>
              {t('waitlist.prolong')}
            </Button>
          )}
          <Button {...item} onClick={act(onEdit)}>
            {t('waitlist.edit')}
          </Button>
          <Button {...item} color="red" onClick={act(actions.remove)}>
            {t('waitlist.remove')}
          </Button>
        </Stack>
      </Drawer>
    </>
  )
}
