import { ActionIcon, Anchor, Box, Group, Paper, Progress, Stack, Text, Title } from '@mantine/core'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { DashboardGroup, DashboardSummary } from '../../../api/generated/model'
import { formatMoney, formatPercent } from '../../../lib/format'
import { financeTabs } from '../tabs'
import type { Period } from '../period'
import { expensesLink } from './period'
import { IconChevronRight } from '@tabler/icons-react'

type Props = { summary: DashboardSummary; period: Period }

/** Expenses by group, each opening the Koszty list; its categories (or people) show on request. */
export function ExpenseBreakdown({ summary, period }: Props) {
  const { t } = useTranslation()
  const total = Number(summary.totals.expenses)

  return (
    <BreakdownCard title={t('finance.dashboard.expenses.title')}>
      {summary.expense_groups.length === 0 && (
        <Text size="sm" c="dimmed">
          {t('finance.dashboard.expenses.empty')}
        </Text>
      )}
      {summary.expense_groups.map((group) => (
        <GroupRow key={group.id} group={group} total={total} period={period} />
      ))}
    </BreakdownCard>
  )
}

function GroupRow({
  group,
  total,
  period,
}: {
  group: DashboardGroup
  total: number
  period: Period
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  // Staff costs have their own tab, which shows one month at a time.
  const link = group.is_system
    ? period.kind === 'month'
      ? `${financeTabs.staffCosts.path}?month=${period.start}`
      : null
    : expensesLink(period, `g:${group.id}`)
  // The staff costs group lists people instead of categories.
  const rows = group.is_system ? 'People' : 'Categories'
  const toggleLabel = t(`finance.dashboard.expenses.${open ? 'hide' : 'show'}${rows}`, {
    name: group.name,
  })

  return (
    <Stack gap={4}>
      <AmountRow
        name={group.name}
        link={link}
        amount={group.total}
        total={total}
        color="red.5"
        prefix={
          group.categories.length > 0 ? (
            <ActionIcon
              variant="subtle"
              color="gray"
              size="sm"
              onClick={() => setOpen(!open)}
              aria-label={toggleLabel}
              aria-expanded={open}
            >
              <IconChevronRight
                size={14}
                style={{
                  transform: open ? 'rotate(90deg)' : undefined,
                  transition: 'transform 150ms',
                }}
              />
            </ActionIcon>
          ) : (
            <Box w={22} />
          )
        }
      />
      {open && (
        <Stack gap={4} pl={30}>
          {group.categories.map((category) => (
            <AmountRow
              key={category.id}
              name={category.name}
              link={group.is_system ? null : expensesLink(period, `c:${category.id}`)}
              amount={category.total}
              total={total}
              color="red.3"
              size="xs"
            />
          ))}
        </Stack>
      )}
    </Stack>
  )
}

export function RevenueBreakdown({ summary }: { summary: DashboardSummary }) {
  const { t } = useTranslation()
  const total = Number(summary.totals.revenue)

  return (
    <BreakdownCard title={t('finance.dashboard.revenue.title')}>
      {summary.revenue_sources.length === 0 && (
        <Text size="sm" c="dimmed">
          {t('finance.dashboard.revenue.empty')}
        </Text>
      )}
      {summary.revenue_sources.map((source) => (
        <AmountRow
          key={source.id}
          name={source.name}
          amount={source.total}
          total={total}
          color="teal.6"
        />
      ))}
    </BreakdownCard>
  )
}

function BreakdownCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Paper withBorder p="md" radius="md">
      <Title order={2} size="h4" mb="sm">
        {title}
      </Title>
      <Stack gap="sm">{children}</Stack>
    </Paper>
  )
}

type AmountRowProps = {
  name: string
  link?: string | null
  amount: string
  total: number
  color: string
  size?: 'sm' | 'xs'
  prefix?: ReactNode
}

/** A name with its amount, its share of the total and a bar of that share. */
function AmountRow({ name, link, amount, total, color, size = 'sm', prefix }: AmountRowProps) {
  const share = total > 0 ? (Number(amount) / total) * 100 : 0

  return (
    <Stack gap={2}>
      <Group justify="space-between" wrap="nowrap" gap="xs">
        <Group gap={4} wrap="nowrap" miw={0}>
          {prefix}
          {link ? (
            <Anchor component={Link} to={link} size={size} truncate>
              {name}
            </Anchor>
          ) : (
            <Text size={size} truncate>
              {name}
            </Text>
          )}
        </Group>
        <Group gap="xs" wrap="nowrap">
          <Text size="xs" c="dimmed">
            {formatPercent(share)}
          </Text>
          <Text size={size} fw={600} style={{ whiteSpace: 'nowrap' }}>
            {formatMoney(amount)}
          </Text>
        </Group>
      </Group>
      <Progress
        value={share}
        color={color}
        size={size === 'sm' ? 'sm' : 'xs'}
        ml={prefix ? 26 : 0}
      />
    </Stack>
  )
}
