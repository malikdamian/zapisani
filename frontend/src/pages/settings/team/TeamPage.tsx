import {
  Alert,
  Anchor,
  Badge,
  Button,
  Center,
  Group,
  Loader,
  Menu,
  Paper,
  Stack,
  Table,
  Text,
  VisuallyHidden,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { Fragment, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'

import type { Membership, MembershipStatusEnum } from '../../../api/generated/model'
import {
  useTeamMembershipsActivateCreate,
  useTeamMembershipsList,
  useTeamMembershipsResendInvitationCreate,
} from '../../../api/generated/team/team'
import { useCurrentUser } from '../../../auth/useMe'
import { formatPersonName } from '../../../lib/format'
import { DeactivateMemberModal } from './DeactivateMemberModal'
import { EditMemberModal } from './EditMemberModal'
import { InviteMemberModal } from './InviteMemberModal'
import { MemberHistoryDrawer } from './MemberHistoryDrawer'
import { type MemberAction, memberActions } from './permissions'
import { useRefreshTeam } from './queries'
import { MoreButton } from '../../../components/MoreButton'

const STATUS_COLORS: Record<MembershipStatusEnum, string> = {
  invited: 'blue',
  active: 'green',
  inactive: 'gray',
}

type Dialog = { action: 'edit' | 'deactivate' | 'history'; member: Membership }

export function TeamPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const team = useTeamMembershipsList()
  const refreshTeam = useRefreshTeam()
  const navigate = useNavigate()
  const [inviteOpened, invite] = useDisclosure()
  // The member stays set while a dialog closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()

  const activate = useTeamMembershipsActivateCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('team.notifications.activated') })
        void refreshTeam()
      },
    },
  })
  const resendInvitation = useTeamMembershipsResendInvitationCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('team.notifications.invitationResent') })
      },
    },
  })

  function run(action: MemberAction, member: Membership) {
    if (action === 'staffProfile') void navigate(`/staff/people?person=${member.staff_member}`)
    else if (action === 'activate') activate.mutate({ id: member.id })
    else if (action === 'resendInvitation') resendInvitation.mutate({ id: member.id })
    else {
      setDialog({ action, member })
      dialogState.open()
    }
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <Stack gap={4} style={{ flex: 1 }}>
          <Text c="dimmed">{t('team.description')}</Text>
          <Text size="sm" c="dimmed">
            {t('team.staffHint')}{' '}
            <Anchor component={Link} to="/staff/people" size="sm">
              {t('team.openStaff')}
            </Anchor>
          </Text>
        </Stack>
        <Button variant="outline" onClick={invite.open}>
          {t('team.invite')}
        </Button>
      </Group>

      {team.isPending && (
        <Center p="xl">
          <Loader />
        </Center>
      )}
      {team.isError && (
        <Alert color="red">
          <Group justify="space-between">
            {t('team.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void team.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      )}
      {team.data && (
        <Paper withBorder>
          <Table verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('team.columns.person')}</Table.Th>
                <Table.Th visibleFrom="lg">{t('team.columns.role')}</Table.Th>
                <Table.Th visibleFrom="lg">{t('team.columns.status')}</Table.Th>
                <Table.Th w={60}>
                  <VisuallyHidden>{t('team.columns.actions')}</VisuallyHidden>
                </Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {team.data.map((member) => (
                <MemberRow
                  key={member.id}
                  member={member}
                  actions={memberActions(member, me)}
                  onAction={(action) => run(action, member)}
                />
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}

      <InviteMemberModal opened={inviteOpened} onClose={invite.close} />
      <EditMemberModal
        opened={dialogOpened && dialog?.action === 'edit'}
        member={dialog?.member}
        onClose={dialogState.close}
      />
      <DeactivateMemberModal
        opened={dialogOpened && dialog?.action === 'deactivate'}
        member={dialog?.member}
        onClose={dialogState.close}
      />
      <MemberHistoryDrawer
        opened={dialogOpened && dialog?.action === 'history'}
        member={dialog?.member}
        onClose={dialogState.close}
      />
    </Stack>
  )
}

type RowProps = {
  member: Membership
  actions: MemberAction[]
  onAction: (action: MemberAction) => void
}

function MemberRow({ member, actions, onAction }: RowProps) {
  const { t } = useTranslation()
  const name = formatPersonName(member)
  const role = t(`roles.${member.role}`)
  const status = (
    <Badge color={STATUS_COLORS[member.status]} variant="light">
      {t(`team.status.${member.status}`)}
    </Badge>
  )

  return (
    <Table.Tr>
      <Table.Td>
        <Text fw={500} style={{ overflowWrap: 'anywhere' }}>
          {name}
        </Text>
        {name !== member.email && (
          <Text size="sm" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
            {member.email}
          </Text>
        )}
        {/* Phones and tablets have no room for the role and status columns. */}
        <Group gap="xs" mt={4} hiddenFrom="lg">
          <Text size="sm">{role}</Text>
          {status}
        </Group>
      </Table.Td>
      <Table.Td visibleFrom="lg">{role}</Table.Td>
      <Table.Td visibleFrom="lg">{status}</Table.Td>
      <Table.Td>
        {actions.length > 0 && (
          <Menu position="bottom-end" withinPortal>
            <Menu.Target>
              <MoreButton label={t('team.actions.menu', { name })} />
            </Menu.Target>
            <Menu.Dropdown>
              {actions.map((action, index) => (
                <Fragment key={action}>
                  {action === 'history' && index > 0 && <Menu.Divider />}
                  <Menu.Item
                    color={action === 'deactivate' ? 'red' : undefined}
                    onClick={() => onAction(action)}
                  >
                    {t(`team.actions.${action}`)}
                  </Menu.Item>
                </Fragment>
              ))}
            </Menu.Dropdown>
          </Menu>
        )}
      </Table.Td>
    </Table.Tr>
  )
}
