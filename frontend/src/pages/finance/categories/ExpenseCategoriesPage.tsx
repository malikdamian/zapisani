import {
  Alert,
  Badge,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  Stack,
  Switch,
  Text,
  Title,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconPlus } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  useFinanceExpenseCategoriesMoveCreate,
  useFinanceExpenseCategoriesPartialUpdate,
  useFinanceExpenseGroupsList,
  useFinanceExpenseGroupsMoveCreate,
  useFinanceExpenseGroupsPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { ExpenseCategory, ExpenseGroup, MoveDirectionEnum } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { CategoryNameModal } from './CategoryNameModal'
import { GroupNameModal } from './GroupNameModal'
import { CategoryHistoryDrawer, GroupHistoryDrawer } from './HistoryDrawers'
import { ItemControls } from '../../../components/ordering/ItemControls'
import { ReorderButton } from '../../../components/ordering/ReorderButton'
import { ReorderContext } from '../../../components/ordering/reorder'
import { archiveAction, type MenuAction } from '../../../components/ordering/menu'
import { canMove, visibleItems } from '../../../components/ordering/ordering'
import { RevenueSourcesSection } from './RevenueSourcesSection'
import { useRefreshExpenseGroups } from './queries'

type Dialog =
  | { kind: 'group'; group?: ExpenseGroup }
  | { kind: 'category'; group: ExpenseGroup; category?: ExpenseCategory }
  | { kind: 'groupHistory'; group: ExpenseGroup }
  | { kind: 'categoryHistory'; category: ExpenseCategory }

type Actions = {
  open: (dialog: Dialog) => void
  moveGroup: (group: ExpenseGroup, direction: MoveDirectionEnum) => void
  moveCategory: (category: ExpenseCategory, direction: MoveDirectionEnum) => void
  archiveGroup: (group: ExpenseGroup, archived: boolean) => void
  archiveCategory: (category: ExpenseCategory, archived: boolean) => void
  setAtCashDesk: (category: ExpenseCategory, value: boolean) => void
}

export function ExpenseCategoriesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_finance')
  const groups = useFinanceExpenseGroupsList()
  const refresh = useRefreshExpenseGroups()
  const [showArchived, setShowArchived] = useState(false)
  const [reordering, setReordering] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()

  const archived = (item: { name: string; is_archived?: boolean }) => {
    const key = item.is_archived ? 'archived' : 'restored'
    notifications.show({
      color: 'green',
      message: t(`finance.categories.notifications.${key}`, { name: item.name }),
    })
    void refresh()
  }
  const moveGroup = useFinanceExpenseGroupsMoveCreate({ mutation: { onSuccess: refresh } })
  const moveCategory = useFinanceExpenseCategoriesMoveCreate({ mutation: { onSuccess: refresh } })
  const updateGroup = useFinanceExpenseGroupsPartialUpdate({ mutation: { onSuccess: archived } })
  const updateCategory = useFinanceExpenseCategoriesPartialUpdate({
    mutation: { onSuccess: archived },
  })
  const cashDeskCategory = useFinanceExpenseCategoriesPartialUpdate({
    mutation: {
      onSuccess: (category) => {
        const key = category.at_cash_desk ? 'openedAtCashDesk' : 'closedAtCashDesk'
        notifications.show({
          color: 'green',
          message: t(`finance.categories.notifications.${key}`, { name: category.name }),
        })
        void refresh()
      },
    },
  })

  const actions: Actions = {
    open: (next) => {
      setDialog(next)
      dialogState.open()
    },
    moveGroup: (group, direction) => moveGroup.mutate({ id: group.id, data: { direction } }),
    moveCategory: (category, direction) =>
      moveCategory.mutate({ id: category.id, data: { direction } }),
    archiveGroup: (group, value) =>
      updateGroup.mutate({ id: group.id, data: { is_archived: value } }),
    archiveCategory: (category, value) =>
      updateCategory.mutate({ id: category.id, data: { is_archived: value } }),
    setAtCashDesk: (category, value) =>
      cashDeskCategory.mutate({ id: category.id, data: { at_cash_desk: value } }),
  }

  return (
    <ReorderContext value={reordering}>
      <Stack gap="xl">
        <Group justify="space-between">
          <Text c="dimmed">{t('finance.categories.description')}</Text>
          <Group gap="md">
            {canManage && <ReorderButton on={reordering} onChange={setReordering} />}
            <Switch
              label={t('finance.categories.showArchived')}
              checked={showArchived}
              onChange={(event) => setShowArchived(event.currentTarget.checked)}
            />
          </Group>
        </Group>

        <RevenueSourcesSection showArchived={showArchived} canManage={canManage} />

        <Stack gap="sm">
          <Group justify="space-between">
            <Title order={2} size="h4">
              {t('finance.categories.expensesTitle')}
            </Title>
            {canManage && (
              <Button variant="default" onClick={() => actions.open({ kind: 'group' })}>
                {t('finance.categories.addGroup')}
              </Button>
            )}
          </Group>

          {groups.isPending && (
            <Center p="xl">
              <Loader />
            </Center>
          )}
          {groups.isError && (
            <Alert color="red">
              <Group justify="space-between">
                {t('finance.categories.loadFailed')}
                <Button variant="white" color="red" size="xs" onClick={() => void groups.refetch()}>
                  {t('common.retry')}
                </Button>
              </Group>
            </Alert>
          )}
          {groups.data &&
            visibleItems(groups.data, showArchived).map((group) => (
              <GroupCard
                key={group.id}
                group={group}
                groups={groups.data}
                showArchived={showArchived}
                canManage={canManage}
                actions={actions}
              />
            ))}
        </Stack>

        <GroupNameModal
          opened={dialogOpened && dialog?.kind === 'group'}
          group={dialog?.kind === 'group' ? dialog.group : undefined}
          onClose={dialogState.close}
        />
        <CategoryNameModal
          opened={dialogOpened && dialog?.kind === 'category'}
          group={dialog?.kind === 'category' ? dialog.group : undefined}
          category={dialog?.kind === 'category' ? dialog.category : undefined}
          onClose={dialogState.close}
        />
        <GroupHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'groupHistory'}
          item={dialog?.kind === 'groupHistory' ? dialog.group : undefined}
          onClose={dialogState.close}
        />
        <CategoryHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'categoryHistory'}
          item={dialog?.kind === 'categoryHistory' ? dialog.category : undefined}
          onClose={dialogState.close}
        />
      </Stack>
    </ReorderContext>
  )
}

type GroupCardProps = {
  group: ExpenseGroup
  groups: ExpenseGroup[]
  showArchived: boolean
  canManage: boolean
  actions: Actions
}

function GroupCard({ group, groups, showArchived, canManage, actions }: GroupCardProps) {
  const { t } = useTranslation()
  const categories = visibleItems(group.categories, showArchived)
  // The app fills the system group, and an archived group takes no new categories.
  const editable = canManage && !group.is_system
  const menu: MenuAction[] = [
    ...(canManage
      ? [
          {
            label: t('finance.categories.rename'),
            onClick: () => actions.open({ kind: 'group', group }),
          },
        ]
      : []),
    ...(editable && !group.is_archived
      ? [
          {
            label: t('finance.categories.addCategory'),
            onClick: () => actions.open({ kind: 'category', group }),
          },
        ]
      : []),
    ...(editable ? [archiveAction(t, group, (value) => actions.archiveGroup(group, value))] : []),
    {
      label: t('finance.categories.history'),
      onClick: () => actions.open({ kind: 'groupHistory', group }),
    },
  ]

  return (
    <Paper withBorder p="md">
      <Group justify="space-between" wrap="nowrap">
        <Group gap="xs">
          <Text fw={600} size="lg" c={group.is_archived ? 'dimmed' : undefined}>
            {group.name}
          </Text>
          {group.is_archived && (
            <Badge color="gray" variant="light">
              {t('finance.categories.archived')}
            </Badge>
          )}
          {group.is_system && <Badge variant="light">{t('finance.categories.system')}</Badge>}
        </Group>
        <ItemControls
          name={group.name}
          moves={
            canManage
              ? {
                  up: canMove(groups, group, 'up'),
                  down: canMove(groups, group, 'down'),
                  onMove: (direction) => actions.moveGroup(group, direction),
                }
              : undefined
          }
          menu={menu}
        />
      </Group>

      {group.is_system ? (
        <Text size="sm" c="dimmed" mt="xs">
          {t('finance.categories.systemHint')}
        </Text>
      ) : (
        categories.length === 0 && (
          <Text size="sm" c="dimmed" mt="xs">
            {t('finance.categories.empty')}
          </Text>
        )
      )}
      <Stack gap={0} mt="xs">
        {categories.map((category) => (
          <CategoryRow
            key={category.id}
            category={category}
            categories={group.categories}
            editable={editable}
            actions={actions}
            group={group}
          />
        ))}
      </Stack>
      {editable && !group.is_archived && (
        <Button
          variant="subtle"
          size="compact-sm"
          mt="xs"
          leftSection={<IconPlus size={16} />}
          onClick={() => actions.open({ kind: 'category', group })}
        >
          {t('finance.categories.addCategory')}
        </Button>
      )}
    </Paper>
  )
}

type CategoryRowProps = {
  category: ExpenseCategory
  categories: readonly ExpenseCategory[]
  group: ExpenseGroup
  editable: boolean
  actions: Actions
}

function CategoryRow({ category, categories, group, editable, actions }: CategoryRowProps) {
  const { t } = useTranslation()
  const menu: MenuAction[] = [
    ...(editable
      ? [
          {
            label: t('finance.categories.rename'),
            onClick: () => actions.open({ kind: 'category', group, category }),
          },
          {
            label: category.at_cash_desk
              ? t('finance.categories.closeAtCashDesk')
              : t('finance.categories.openAtCashDesk'),
            onClick: () => actions.setAtCashDesk(category, !category.at_cash_desk),
          },
          archiveAction(t, category, (value) => actions.archiveCategory(category, value)),
        ]
      : []),
    {
      label: t('finance.categories.history'),
      onClick: () => actions.open({ kind: 'categoryHistory', category }),
    },
  ]

  return (
    <Group
      justify="space-between"
      wrap="nowrap"
      py={6}

      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Group gap="xs">
        <Text c={category.is_archived ? 'dimmed' : undefined}>{category.name}</Text>
        {category.at_cash_desk && !category.is_archived && (
          <Badge variant="light" size="sm" title={t('finance.categories.atCashDeskHint')}>
            {t('finance.categories.atCashDesk')}
          </Badge>
        )}
        {category.is_archived && (
          <Badge color="gray" variant="light" size="sm">
            {t('finance.categories.archived')}
          </Badge>
        )}
      </Group>
      <ItemControls
        name={category.name}
        moves={
          editable
            ? {
                up: canMove(categories, category, 'up'),
                down: canMove(categories, category, 'down'),
                onMove: (direction) => actions.moveCategory(category, direction),
              }
            : undefined
        }
        menu={menu}
      />
    </Group>
  )
}
