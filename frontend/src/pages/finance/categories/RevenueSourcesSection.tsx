import { Alert, Badge, Button, Group, Paper, Stack, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import {
  useFinanceRevenueSourcesHistoryList,
  useFinanceRevenueSourcesList,
  useFinanceRevenueSourcesMoveCreate,
  useFinanceRevenueSourcesPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { RevenueSource } from '../../../api/generated/model'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { useRefreshRevenue } from '../revenue/queries'
import { ItemControls } from '../../../components/ordering/ItemControls'
import controls from '../../../components/ordering/ItemControls.module.css'
import { archiveAction, type MenuAction } from '../../../components/ordering/menu'
import { canMove, visibleItems } from '../../../components/ordering/ordering'
import { RevenueSourceModal } from './RevenueSourceModal'

type Dialog =
  { kind: 'source'; source?: RevenueSource } | { kind: 'history'; source: RevenueSource }

type Props = { showArchived: boolean; canManage: boolean }

export function RevenueSourcesSection({ showArchived, canManage }: Props) {
  const { t } = useTranslation()
  const sources = useFinanceRevenueSourcesList()
  const refresh = useRefreshRevenue()
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const move = useFinanceRevenueSourcesMoveCreate({ mutation: { onSuccess: refresh } })
  const update = useFinanceRevenueSourcesPartialUpdate({
    mutation: {
      onSuccess: (source) => {
        const key = source.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`finance.revenueSources.notifications.${key}`, { name: source.name }),
        })
        void refresh()
      },
    },
  })
  const all = sources.data ?? []
  const shown = visibleItems(all, showArchived)

  const menu = (source: RevenueSource): MenuAction[] => [
    ...(canManage
      ? [
          {
            label: t('finance.revenueSources.edit'),
            onClick: () => open({ kind: 'source', source }),
          },
          // Checkout writes to the system sources (ADR 009), so they stay active.
          ...(source.is_system
            ? []
            : [
                archiveAction(t, source, (archived) =>
                  update.mutate({ id: source.id, data: { is_archived: archived } }),
                ),
              ]),
        ]
      : []),
    {
      label: t('finance.categories.history'),
      onClick: () => open({ kind: 'history', source }),
    },
  ]

  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Title order={2} size="h4">
          {t('finance.revenueSources.title')}
        </Title>
        {canManage && (
          <Button variant="default" onClick={() => open({ kind: 'source' })}>
            {t('finance.revenueSources.add')}
          </Button>
        )}
      </Group>

      {sources.isError && (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.revenueSources.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void sources.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      )}
      {sources.isSuccess && (
        <Paper withBorder px="md" py={4}>
          {shown.length === 0 && (
            <Text size="sm" c="dimmed" py="xs">
              {t('finance.revenueSources.empty')}
            </Text>
          )}
          {shown.map((source, index) => (
            <Group
              key={source.id}
              justify="space-between"
              wrap="nowrap"
              py={6}
              className={controls.row}
              style={
                index ? { borderTop: '1px solid var(--mantine-color-default-border)' } : undefined
              }
            >
              <Group gap="xs">
                <Text c={source.is_archived ? 'dimmed' : undefined}>{source.name}</Text>
                {source.is_system && (
                  <Badge variant="light" size="sm">
                    {t('finance.revenueSources.system')}
                  </Badge>
                )}
                {source.tracks_purchase_cost && (
                  <Badge variant="light" size="sm">
                    {t('finance.revenueSources.purchaseCost')}
                  </Badge>
                )}
                {source.is_archived && (
                  <Badge color="gray" variant="light" size="sm">
                    {t('finance.revenueSources.archived')}
                  </Badge>
                )}
              </Group>
              <ItemControls
                name={source.name}
                moves={
                  canManage
                    ? {
                        up: canMove(all, source, 'up'),
                        down: canMove(all, source, 'down'),
                        onMove: (direction) => move.mutate({ id: source.id, data: { direction } }),
                      }
                    : undefined
                }
                menu={menu(source)}
              />
            </Group>
          ))}
        </Paper>
      )}

      <RevenueSourceModal
        opened={dialogOpened && dialog?.kind === 'source'}
        source={dialog?.kind === 'source' ? dialog.source : undefined}
        onClose={dialogState.close}
      />
      <SourceHistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        source={dialog?.kind === 'history' ? dialog.source : undefined}
        onClose={dialogState.close}
      />
    </Stack>
  )
}

function SourceHistoryDrawer({
  opened,
  source,
  onClose,
}: {
  opened: boolean
  source: RevenueSource | undefined
  onClose: () => void
}) {
  const history = useFinanceRevenueSourcesHistoryList(source?.id ?? 0, {
    query: { enabled: opened && source !== undefined },
  })
  return (
    <HistoryDrawer opened={opened} onClose={onClose} subject={source?.name} history={history} />
  )
}
