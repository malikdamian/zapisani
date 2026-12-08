import { Button, Group, Modal, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import type { Membership } from '../../../api/generated/model'
import { useTeamMembershipsDeactivateCreate } from '../../../api/generated/team/team'
import { formatPersonName } from '../../../lib/format'
import { useRefreshTeam } from './queries'

type Props = { opened: boolean; member: Membership | undefined; onClose: () => void }

export function DeactivateMemberModal({ opened, member, onClose }: Props) {
  const { t } = useTranslation()
  const refreshTeam = useRefreshTeam()
  const deactivate = useTeamMembershipsDeactivateCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('team.notifications.deactivated') })
        void refreshTeam()
        onClose()
      },
    },
  })

  return (
    <Modal opened={opened} onClose={onClose} title={t('team.deactivateForm.title')}>
      <Stack>
        <Text>
          {t('team.deactivateForm.description', { name: member ? formatPersonName(member) : '' })}
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            color="red"
            loading={deactivate.isPending}
            onClick={() => member && deactivate.mutate({ id: member.id })}
          >
            {t('team.deactivateForm.submit')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
