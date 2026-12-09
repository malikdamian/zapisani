import type { useTranslation } from 'react-i18next'

export type MenuAction = { label: string; onClick: () => void; color?: string }

export function archiveAction(
  t: ReturnType<typeof useTranslation>['t'],
  item: { is_archived?: boolean },
  setArchived: (archived: boolean) => void,
): MenuAction {
  return item.is_archived
    ? { label: t('finance.categories.restore'), onClick: () => setArchived(false) }
    : { label: t('finance.categories.archive'), onClick: () => setArchived(true), color: 'red' }
}
