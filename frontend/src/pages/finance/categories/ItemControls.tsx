import { ActionIcon, Group, Menu } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { MoveDirectionEnum } from '../../../api/generated/model'
import type { MenuAction } from './menu'
import { MoreButton } from '../../../components/MoreButton'
import { IconArrowDown, IconArrowUp } from '@tabler/icons-react'
import classes from './ItemControls.module.css'

export type Moves = { up: boolean; down: boolean; onMove: (direction: MoveDirectionEnum) => void }

/** Buttons that move an item up or down, and its menu. Its row needs `classes.row`. */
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

  return (
    <Group gap={4} wrap="nowrap">
      {moves && (
        <Group gap={4} wrap="nowrap" className={classes.moves}>
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.up}
            onClick={() => moves.onMove('up')}
            aria-label={t('finance.categories.moveUp', { name })}
          >
            <IconArrowUp size={16} />
          </ActionIcon>
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.down}
            onClick={() => moves.onMove('down')}
            aria-label={t('finance.categories.moveDown', { name })}
          >
            <IconArrowDown size={16} />
          </ActionIcon>
        </Group>
      )}
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <MoreButton label={t('finance.categories.menu', { name })} />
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
