import { ActionIcon, Group, Menu } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { MoveDirectionEnum } from '../../../api/generated/model'
import type { MenuAction } from './menu'

export type Moves = { up: boolean; down: boolean; onMove: (direction: MoveDirectionEnum) => void }

/** ↑ and ↓ to reorder an item, and its ⋯ menu. */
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
        <>
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.up}
            onClick={() => moves.onMove('up')}
            aria-label={t('finance.categories.moveUp', { name })}
          >
            ↑
          </ActionIcon>
          <ActionIcon
            variant="subtle"
            color="gray"
            disabled={!moves.down}
            onClick={() => moves.onMove('down')}
            aria-label={t('finance.categories.moveDown', { name })}
          >
            ↓
          </ActionIcon>
        </>
      )}
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <ActionIcon
            variant="subtle"
            color="gray"
            aria-label={t('finance.categories.menu', { name })}
          >
            ⋯
          </ActionIcon>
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
