import { Alert, Button, Group, Stack, Switch, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import {
  useFinanceRevenueHistoryList,
  getFinanceRevenueExportRetrieveUrl,
  useFinanceRevenueList,
  useFinanceRevenuePartialUpdate,
  useFinanceRevenueSourcesList,
  useFinanceRevenueSummaryRetrieve,
} from '../../../api/generated/finance/finance'
import type { Revenue } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { monthFromParams } from '../month'
import { ExportMenu } from '../ExportMenu'
import { MonthSwitcher } from '../MonthSwitcher'
import { today } from '../recurring/schedule'
import { useRefreshRevenue } from './queries'
import { defaultDate, monthParams, revenueDate } from './revenue'
import { RevenueList } from './RevenueList'
import { RevenueModal } from './RevenueModal'
import { RevenueTotals } from './RevenueTotals'

type Dialog = { kind: 'revenue'; revenue?: Revenue } | { kind: 'history'; revenue: Revenue }

export function RevenuePage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_finance')
  const canExport = me.permissions.includes('export_data')
  const [params, setParams] = useSearchParams()
  const month = monthFromParams(params)
  const [showArchived, setShowArchived] = useState(false)
  const revenue = useFinanceRevenueList(monthParams(month, showArchived))
  const summary = useFinanceRevenueSummaryRetrieve(monthParams(month))
  const sources = useFinanceRevenueSourcesList()
  const sourceNames = useMemo(
    () => new Map((sources.data ?? []).map((source) => [source.id, source.name])),
    [sources.data],
  )
  const refresh = useRefreshRevenue()
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const archive = useFinanceRevenuePartialUpdate({
    mutation: {
      onSuccess: (changed) => {
        const key = changed.is_archived ? 'archived' : 'restored'
        notifications.show({ color: 'green', message: t(`finance.revenue.notifications.${key}`) })
        void refresh()
      },
    },
  })
  const failed = revenue.isError || summary.isError || sources.isError

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-start">
        <Text c="dimmed" maw={720}>
          {t('finance.revenue.description')}
        </Text>
        <Group gap="xs">
          {canExport && (
            <ExportMenu
              url={(file_type) =>
                getFinanceRevenueExportRetrieveUrl({ ...monthParams(month), file_type })
              }
              disabled={summary.data?.count === 0}
            />
          )}
          {canManage && (
            <Button onClick={() => open({ kind: 'revenue' })} disabled={!sources.isSuccess}>
              {t('finance.revenue.add')}
            </Button>
          )}
        </Group>
      </Group>

      <Group justify="space-between">
        <MonthSwitcher month={month} onChange={(next) => setParams({ month: next })} />
        <Switch
          label={t('finance.revenue.showArchived')}
          checked={showArchived}
          onChange={(event) => setShowArchived(event.currentTarget.checked)}
        />
      </Group>

      {failed ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.revenue.loadFailed')}
            <Button
              variant="white"
              color="red"
              size="xs"
              onClick={() =>
                void Promise.all([revenue.refetch(), summary.refetch(), sources.refetch()])
              }
            >
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : (
        <>
          <RevenueTotals sources={sources.data ?? []} summary={summary.data} />
          <RevenueList
            records={revenue.data ?? []}
            sourceNames={sourceNames}
            fetching={revenue.isPending || sources.isPending}
            canManage={canManage}
            actions={{
              open: (item) => open({ kind: 'revenue', revenue: item }),
              setArchived: (item, archived) =>
                archive.mutate({ id: item.id, data: { is_archived: archived } }),
              showHistory: (item) => open({ kind: 'history', revenue: item }),
            }}
          />
        </>
      )}

      <RevenueModal
        opened={dialogOpened && dialog?.kind === 'revenue'}
        revenue={dialog?.kind === 'revenue' ? dialog.revenue : undefined}
        sources={sources.data ?? []}
        initialDate={defaultDate(month, today())}
        readOnly={!canManage}
        onClose={dialogState.close}
      />
      <RevenueHistoryDrawer
        opened={dialogOpened && dialog?.kind === 'history'}
        revenue={dialog?.kind === 'history' ? dialog.revenue : undefined}
        subject={
          dialog?.kind === 'history'
            ? `${sourceNames.get(dialog.revenue.source) ?? ''}, ${revenueDate(dialog.revenue)}`
            : undefined
        }
        onClose={dialogState.close}
      />
    </Stack>
  )
}

function RevenueHistoryDrawer({
  opened,
  revenue,
  subject,
  onClose,
}: {
  opened: boolean
  revenue: Revenue | undefined
  subject: string | undefined
  onClose: () => void
}) {
  const history = useFinanceRevenueHistoryList(revenue?.id ?? 0, {
    query: { enabled: opened && revenue !== undefined },
  })
  return <HistoryDrawer opened={opened} onClose={onClose} subject={subject} history={history} />
}
