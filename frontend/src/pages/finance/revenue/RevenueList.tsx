import { Badge, Box, Card, Group, Menu, Stack, Text } from '@mantine/core'
import { DataTable } from 'mantine-datatable'
import { useTranslation } from 'react-i18next'

import type { Revenue } from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'
import { revenueDate } from './revenue'
import { MoreButton } from '../../../components/MoreButton'
import { SaleLink } from '../../sales/SaleLink'

export type RevenueActions = {
  open: (revenue: Revenue) => void
  setArchived: (revenue: Revenue, archived: boolean) => void
  showHistory: (revenue: Revenue) => void
}

type Props = {
  records: readonly Revenue[]
  sourceNames: Map<number, string>
  fetching: boolean
  canManage: boolean
  actions: RevenueActions
}

export function RevenueList({ records, sourceNames, fetching, canManage, actions }: Props) {
  const { t } = useTranslation()
  const sourceName = (revenue: Revenue) => sourceNames.get(revenue.source) ?? ''
  const menu = (revenue: Revenue) => (
    <RowMenu
      revenue={revenue}
      name={`${sourceName(revenue)}, ${revenueDate(revenue)}`}
      canManage={canManage}
      actions={actions}
    />
  )
  const period = (revenue: Revenue) => (
    <Group gap={6}>
      <Text size="sm">{revenueDate(revenue)}</Text>
      {revenue.is_whole_month && (
        <Badge variant="light" size="sm">
          {t('finance.revenue.wholeMonth')}
        </Badge>
      )}
      {revenue.is_archived && (
        <Badge variant="light" color="gray" size="sm">
          {t('finance.revenue.archived')}
        </Badge>
      )}
    </Group>
  )
  const amount = (revenue: Revenue) => (
    <Stack gap={0} align="flex-end">
      <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
        {formatMoney(revenue.gross_amount)}
      </Text>
      {revenue.margin !== null && (
        <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
          {t('finance.revenue.margin', { amount: formatMoney(revenue.margin) })}
        </Text>
      )}
    </Stack>
  )

  return (
    <>
      <Box visibleFrom="sm">
        <DataTable<Revenue>
          records={[...records]}
          fetching={fetching}
          minHeight={records.length ? undefined : 160}
          noRecordsText={t('finance.revenue.empty')}
          withTableBorder
          borderRadius="md"
          highlightOnHover
          verticalSpacing="sm"
          onRowClick={({ record }) => !record.sale_info && actions.open(record)}
          rowStyle={(revenue) => (revenue.is_archived ? { opacity: 0.6 } : undefined)}
          columns={[
            {
              accessor: 'date',
              title: t('finance.revenue.columns.date'),
              render: period,
            },
            {
              accessor: 'source',
              title: t('finance.revenue.columns.source'),
              render: (revenue) => (
                <Stack gap={0}>
                  <Text size="sm">{sourceName(revenue)}</Text>
                  {revenue.sale_info && <SaleLink sale={revenue.sale_info} />}
                  {revenue.note && (
                    <Text size="xs" c="dimmed" lineClamp={1}>
                      {revenue.note}
                    </Text>
                  )}
                </Stack>
              ),
            },
            {
              accessor: 'payment_method',
              title: t('finance.revenue.columns.paymentMethod'),
              visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.md})`,
              render: (revenue) =>
                revenue.payment_method
                  ? t(`finance.expenses.paymentMethods.${revenue.payment_method}`)
                  : '',
            },
            {
              accessor: 'gross_amount',
              title: t('finance.revenue.columns.amount'),
              textAlign: 'right',
              render: amount,
            },
            {
              accessor: 'actions',
              title: '',
              textAlign: 'right',
              width: 50,
              render: menu,
            },
          ]}
        />
      </Box>

      <Stack hiddenFrom="sm" gap="xs">
        {!fetching && records.length === 0 && <Text c="dimmed">{t('finance.revenue.empty')}</Text>}
        {records.map((revenue) => (
          <Card
            key={revenue.id}
            withBorder
            padding="sm"
            radius="md"
            onClick={() => !revenue.sale_info && actions.open(revenue)}
            style={revenue.is_archived ? { opacity: 0.6 } : undefined}
          >
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Stack gap={2}>
                <Text fw={500}>{sourceName(revenue)}</Text>
                {period(revenue)}
                {revenue.sale_info && <SaleLink sale={revenue.sale_info} />}
                {revenue.note && (
                  <Text size="sm" c="dimmed" lineClamp={2}>
                    {revenue.note}
                  </Text>
                )}
              </Stack>
              <Group gap="xs" wrap="nowrap" align="flex-start">
                {amount(revenue)}
                {menu(revenue)}
              </Group>
            </Group>
          </Card>
        ))}
      </Stack>
    </>
  )
}

function RowMenu({
  revenue,
  name,
  canManage,
  actions,
}: {
  revenue: Revenue
  name: string
  canManage: boolean
  actions: RevenueActions
}) {
  const { t } = useTranslation()
  // Checkout's entries change only with their sale (ADR 009).
  const fromSale = revenue.sale_info !== null
  return (
    // The row opens the revenue on click; the menu must not.
    <Box onClick={(event) => event.stopPropagation()}>
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <MoreButton label={t('finance.revenue.menu', { name })} />
        </Menu.Target>
        <Menu.Dropdown>
          {!fromSale && (
            <Menu.Item onClick={() => actions.open(revenue)}>
              {canManage ? t('finance.revenue.actions.edit') : t('finance.revenue.actions.details')}
            </Menu.Item>
          )}
          {canManage && !fromSale && (
            <Menu.Item
              color={revenue.is_archived ? undefined : 'red'}
              onClick={() => actions.setArchived(revenue, !revenue.is_archived)}
            >
              {revenue.is_archived
                ? t('finance.revenue.actions.restore')
                : t('finance.revenue.actions.archive')}
            </Menu.Item>
          )}
          <Menu.Item onClick={() => actions.showHistory(revenue)}>
            {t('finance.revenue.actions.history')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
    </Box>
  )
}
