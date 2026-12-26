import {
  Alert,
  Badge,
  Box,
  Button,
  ColorSwatch,
  Group,
  Menu,
  Stack,
  Switch,
  Text,
  VisuallyHidden,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconArrowDown, IconArrowUp } from '@tabler/icons-react'
import { DataTable } from 'mantine-datatable'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import type { StaffMember } from '../../../api/generated/model'
import {
  useStaffMembersHistoryList,
  useStaffMembersList,
  useStaffMembersMoveCreate,
  useStaffMembersPartialUpdate,
} from '../../../api/generated/staff/staff'
import { useTeamMembershipsList } from '../../../api/generated/team/team'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { useRefreshStaff } from './queries'
import { StaffMemberModal } from './StaffMemberModal'
import { MoreButton } from '../../../components/MoreButton'

type Dialog = { kind: 'person'; person?: StaffMember } | { kind: 'history'; person: StaffMember }

const fullName = (person: StaffMember) => `${person.first_name} ${person.last_name}`.trim()

export function StaffPeoplePage() {
  const { t } = useTranslation()
  const people = useStaffMembersList()
  const accounts = useTeamMembershipsList()
  const refresh = useRefreshStaff()
  const [showInactive, setShowInactive] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const accountsById = useMemo(
    () => new Map((accounts.data ?? []).map((account) => [account.id, account])),
    [accounts.data],
  )
  const shown = (people.data ?? []).filter((person) => showInactive || person.is_active)
  // People move among those of the same status, as the backend orders them.
  const sameStatus = (person: StaffMember) =>
    (people.data ?? []).filter((other) => other.is_active === person.is_active)
  const canMove = (person: StaffMember, step: -1 | 1) => {
    const group = sameStatus(person)
    const index = group.findIndex((other) => other.id === person.id) + step
    return index >= 0 && index < group.length
  }
  const move = useStaffMembersMoveCreate({ mutation: { onSuccess: refresh } })

  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  // Ustawienia › Zespół links to a person's profile with ?person=<id>.
  const [searchParams, setSearchParams] = useSearchParams()
  const linkedId = Number(searchParams.get('person'))
  const linkedPerson = people.data?.find((person) => person.id === linkedId)
  const current: Dialog | undefined = linkedPerson
    ? { kind: 'person', person: linkedPerson }
    : dialog
  const currentOpened = linkedPerson !== undefined || dialogOpened
  const close = () => {
    if (linkedPerson) {
      // Kept as the dialog, so the form stays filled while it closes.
      setDialog({ kind: 'person', person: linkedPerson })
      setSearchParams(
        (params) => {
          params.delete('person')
          return params
        },
        { replace: true },
      )
    }
    dialogState.close()
  }
  const setActive = useStaffMembersPartialUpdate({
    mutation: {
      onSuccess: (person) => {
        const key = person.is_active ? 'activated' : 'deactivated'
        notifications.show({
          color: 'green',
          message: t(`staff.people.notifications.${key}`, { name: fullName(person) }),
        })
        void refresh()
      },
    },
  })

  return (
    <Stack>
      <Group justify="space-between">
        <Text c="dimmed">{t('staff.people.description')}</Text>
        <Group>
          <Switch
            label={t('staff.people.showInactive')}
            checked={showInactive}
            onChange={(event) => setShowInactive(event.currentTarget.checked)}
          />
          <Button onClick={() => open({ kind: 'person' })}>{t('staff.people.add')}</Button>
        </Group>
      </Group>

      {people.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('staff.people.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void people.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        <DataTable<StaffMember>
          records={shown}
          fetching={people.isPending}
          minHeight={shown.length ? undefined : 160}
          noRecordsText={t('staff.people.empty')}
          withTableBorder
          borderRadius="md"
          highlightOnHover
          verticalSpacing="sm"
          onRowClick={({ record }) => open({ kind: 'person', person: record })}
          rowStyle={(person) => (person.is_active ? undefined : { opacity: 0.6 })}
          columns={[
            {
              accessor: 'name',
              title: t('staff.people.columns.name'),
              render: (person) => (
                <Group gap="xs" wrap="nowrap">
                  <ColorSwatch color={person.color ?? 'transparent'} size={14} />
                  <Text size="sm">{fullName(person)}</Text>
                  {!person.is_active && (
                    <Badge variant="light" color="gray" size="sm">
                      {t('staff.people.status.inactive')}
                    </Badge>
                  )}
                  {person.takes_bookings === false && (
                    <Badge variant="light" color="gray" size="sm">
                      {t('staff.people.noBookings')}
                    </Badge>
                  )}
                  {person.is_active && person.takes_bookings && person.bookable_online && (
                    <Badge variant="light" size="sm">
                      {t('staff.people.online')}
                    </Badge>
                  )}
                </Group>
              ),
            },
            {
              accessor: 'services',
              title: t('staff.people.columns.services'),
              visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
              render: (person) => (
                <Text size="sm" c={person.services?.length ? undefined : 'dimmed'}>
                  {t('staff.people.servicesCount', { count: person.services?.length ?? 0 })}
                </Text>
              ),
            },
            {
              accessor: 'membership',
              title: t('staff.people.columns.role'),
              visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.sm})`,
              render: (person) => {
                const account = person.membership ? accountsById.get(person.membership) : undefined
                if (!account) {
                  return (
                    <Text size="sm" c="dimmed">
                      {t('staff.people.noAccount')}
                    </Text>
                  )
                }
                return (
                  <Text size="sm" title={account.email}>
                    {t(`roles.${account.role}`)}
                    {account.status !== 'active' && (
                      <Text span size="sm" c="dimmed">
                        {' · '}
                        {t(`staff.people.accountStatus.${account.status}`)}
                      </Text>
                    )}
                  </Text>
                )
              },
            },
            {
              accessor: 'actions',
              title: <VisuallyHidden>{t('staff.people.columns.actions')}</VisuallyHidden>,
              textAlign: 'right',
              render: (person) => (
                // The row opens the person on click; the menu must not.
                <Box onClick={(event) => event.stopPropagation()}>
                  <Menu position="bottom-end" withinPortal>
                    <Menu.Target>
                      <MoreButton label={t('staff.people.menu', { name: fullName(person) })} />
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item onClick={() => open({ kind: 'person', person })}>
                        {t('staff.people.actions.edit')}
                      </Menu.Item>
                      <Menu.Item
                        leftSection={<IconArrowUp size={16} />}
                        disabled={!canMove(person, -1)}
                        onClick={() => move.mutate({ id: person.id, data: { direction: 'up' } })}
                      >
                        {t('staff.people.actions.moveUp')}
                      </Menu.Item>
                      <Menu.Item
                        leftSection={<IconArrowDown size={16} />}
                        disabled={!canMove(person, 1)}
                        onClick={() => move.mutate({ id: person.id, data: { direction: 'down' } })}
                      >
                        {t('staff.people.actions.moveDown')}
                      </Menu.Item>
                      <Menu.Item
                        color={person.is_active ? 'red' : undefined}
                        onClick={() =>
                          setActive.mutate({
                            id: person.id,
                            data: { is_active: !person.is_active },
                          })
                        }
                      >
                        {person.is_active
                          ? t('staff.people.actions.deactivate')
                          : t('staff.people.actions.activate')}
                      </Menu.Item>
                      <Menu.Item onClick={() => open({ kind: 'history', person })}>
                        {t('staff.people.actions.history')}
                      </Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Box>
              ),
            },
          ]}
        />
      )}

      <StaffMemberModal
        opened={currentOpened && current?.kind === 'person'}
        person={current?.kind === 'person' ? current.person : undefined}
        people={people.data ?? []}
        accounts={accounts.data ?? []}
        onClose={close}
      />
      <StaffMemberHistoryDrawer
        opened={currentOpened && current?.kind === 'history'}
        person={current?.kind === 'history' ? current.person : undefined}
        onClose={close}
      />
    </Stack>
  )
}

function StaffMemberHistoryDrawer({
  opened,
  person,
  onClose,
}: {
  opened: boolean
  person: StaffMember | undefined
  onClose: () => void
}) {
  const history = useStaffMembersHistoryList(person?.id ?? 0, {
    query: { enabled: opened && person !== undefined },
  })
  return (
    <HistoryDrawer
      opened={opened}
      onClose={onClose}
      subject={person && fullName(person)}
      history={history}
    />
  )
}
