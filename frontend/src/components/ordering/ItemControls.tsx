import { ActionIcon, Group, Menu } from '@mantine/core'
import { useContext } from 'react'
import { useTranslation } from 'react-i18next'

import type { MoveDirectionEnum } from '../../api/generated/model'
import type { MenuAction } from './menu'
import { MoreButton } from '../MoreButton'
import { IconArrowDown, IconArrowUp } from '@tabler/icons-react'
import { ReorderContext } from './reorder'

export type Moves = { up: boolean; down: boolean; onMove: (direction: MoveDirectionEnum) => void }

/** Buttons that move an item up or down (in "Zmień kolejność" mode), and its menu. */
export function ItemControls({
  name,
  moves,
  menu,
}: {
  name: string
  moves?: Moves
  menu: MenuAction[]
}) {
  const { t } = useTranslation()
  const reordering = useContext(ReorderContext)

  return (
    <Group gap={4} wrap="nowrap">
      {moves && reordering && (
        <Group gap={4} wrap="nowrap">
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.up}
            onClick={() => moves.onMove('up')}
            aria-label={t('common.moveUp', { name })}
          >
            <IconArrowUp size={16} />
          </ActionIcon>
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.down}
            onClick={() => moves.onMove('down')}
            aria-label={t('common.moveDown', { name })}
          >
            <IconArrowDown size={16} />
          </ActionIcon>
        </Group>
      )}
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <MoreButton label={t('common.menu', { name })} />
        </Menu.Target>
        <Menu.Dropdown>
          {menu.map((action) => (
            <Menu.Item key={action.label} color={action.color} onClick={action.onClick}>
              {action.label}
            </Menu.Item>
          ))}
        </Menu.Dropdown>
      </Menu>
    </Group>
  )
}
