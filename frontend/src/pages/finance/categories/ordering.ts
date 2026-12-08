import type { MoveDirectionEnum } from '../../../api/generated/model'

type Item = { id: number; is_archived?: boolean }

export function visibleItems<T extends Item>(items: readonly T[], showArchived: boolean): T[] {
  return showArchived ? [...items] : items.filter((item) => !item.is_archived)
}

/** As on the backend: an item moves past its nearest neighbour of the same archive status. */
export function canMove(items: readonly Item[], item: Item, direction: MoveDirectionEnum): boolean {
  const sameStatus = items.filter((other) => !!other.is_archived === !!item.is_archived)
  const index = sameStatus.findIndex((other) => other.id === item.id)
  return direction === 'up' ? index > 0 : index >= 0 && index < sameStatus.length - 1
}
