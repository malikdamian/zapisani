import { Select, type SelectProps } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { InvitableRoleEnum, type PermissionEnum } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { canChangePermissions } from './permissions'
import { useRoleDefaults } from './queries'

type Props = Omit<SelectProps, 'data' | 'value' | 'onChange'> & {
  value: InvitableRoleEnum
  onChange: (role: InvitableRoleEnum) => void
  /** The person's permissions now; a role is offered only if the change to its defaults is allowed. */
  current: readonly PermissionEnum[]
}

export function RoleSelect({ value, onChange, current, description, ...props }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const defaults = useRoleDefaults()
  const options = Object.values(InvitableRoleEnum).map((role) => ({
    value: role,
    label: t(`roles.${role}`),
    disabled: !!defaults && !canChangePermissions(current, defaults[role], me.permissions),
  }))
  const unavailable = options.some((option) => option.disabled && option.value !== value)

  return (
    <Select
      {...props}
      data={options}
      value={value}
      onChange={(role) => {
        if (role) onChange(role as InvitableRoleEnum)
      }}
      allowDeselect={false}
      disabled={!defaults}
      description={[description, unavailable && t('team.roleHint')].filter(Boolean).join(' ')}
    />
  )
}
