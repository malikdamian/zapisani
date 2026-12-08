import type { Membership } from '../../../api/generated/model'
import { useTeamMembershipsHistoryList } from '../../../api/generated/team/team'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { formatPersonName } from '../../../lib/format'

type Props = { opened: boolean; member: Membership | undefined; onClose: () => void }

export function MemberHistoryDrawer({ opened, member, onClose }: Props) {
  const history = useTeamMembershipsHistoryList(member?.id ?? 0, {
    query: { enabled: opened && member !== undefined },
  })

  return (
    <HistoryDrawer
      opened={opened}
      onClose={onClose}
      subject={member && formatPersonName(member)}
      history={history}
    />
  )
}
