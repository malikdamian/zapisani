export type MenuAction = { label: string; onClick: () => void; color?: string }

export function archiveAction(
  t: (key: 'common.restore' | 'common.archive') => string,
  item: { is_archived?: boolean },
  setArchived: (archived: boolean) => void,
): MenuAction {
  return item.is_archived
    ? { label: t('common.restore'), onClick: () => setArchived(false) }
    : { label: t('common.archive'), onClick: () => setArchived(true), color: 'red' }
}
