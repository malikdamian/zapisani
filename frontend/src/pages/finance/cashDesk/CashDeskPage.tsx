import {
  Alert,
  Badge,
  Button,
  Center,
  Group,
  Loader,
  Menu,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import {
  IconLock,
  IconPaperclip,
  IconPlus,
  IconReceipt,
  IconShoppingBag,
} from '@tabler/icons-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import {
  useFinanceCashDeskDayRetrieve,
  useFinanceCashDeskExpensesPartialUpdate,
  useFinanceCashDeskFormOptionsRetrieve,
  useFinanceCashDeskPaymentsPartialUpdate,
} from '../../../api/generated/finance/finance'
import type { CashDeskDay, CashDeskExpense, CashDeskPayment } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { MoreButton } from '../../../components/MoreButton'
import { formatDayTitle, formatMoney, formatTime } from '../../../lib/format'
import { CheckoutModal } from '../../sales/CheckoutModal'
import { SaleLink } from '../../sales/SaleLink'
import { today } from '../recurring/schedule'
import { CashExpenseModal } from './CashExpenseModal'
import { CloseDayModal } from './CloseDayModal'
import { ClosedDay, ClosesHistory } from './DayClose'
import { PaymentModal } from './PaymentModal'
import { useRefreshCashDesk } from './queries'

type Editing =
  { kind: 'payment'; entry?: CashDeskPayment } | { kind: 'expense'; entry?: CashDeskExpense }

/** The front desk's notebook: the day's payments and the expenses paid from the cash box. */
export function CashDeskPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  // Without view_finance the cash desk shows only today.
  const canPickDay = me.permissions.includes('view_finance')
  const canReopen = me.permissions.includes('manage_finance')
  const [params, setParams] = useSearchParams()
  const chosenDay = (canPickDay && params.get('day')) || undefined
  const day = useFinanceCashDeskDayRetrieve(chosenDay ? { date: chosenDay } : undefined)
  const options = useFinanceCashDeskFormOptionsRetrieve()
  const [editing, setEditing] = useState<Editing>()
  const [closing, setClosing] = useState(false)
  const [selling, setSelling] = useState(false)
  const refresh = useRefreshCashDesk()
  const removed = {
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('finance.cashDesk.removed') })
      void refresh()
    },
  }
  const removePayment = useFinanceCashDeskPaymentsPartialUpdate({ mutation: removed })
  const removeExpense = useFinanceCashDeskExpensesPartialUpdate({ mutation: removed })

  const setDay = (value: string | null) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value && value !== today()) next.set('day', value)
        else next.delete('day')
        return next
      },
      { replace: true },
    )

  const data = day.data
  const editable = Boolean(data?.editable && options.data)
  const entryDate = chosenDay
  // Next to the other actions on a phone, apart from them on a wide screen.
  const closeDay = {
    size: 'md',
    variant: 'default',
    leftSection: <IconLock size={16} />,
    onClick: () => {
      // The page may be open since the morning, and visits were checked out elsewhere.
      void day.refetch()
      setClosing(true)
    },
    children: t('finance.cashDesk.closeDay'),
  } as const

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-start">
        <Stack gap={4}>
          <Title order={1} size="h2">
            {t('modules.cashDesk')}
          </Title>
          <Title order={2} fz="h4">
            {data && formatDayTitle(data.date)}
          </Title>
          <Text c="dimmed" size="sm" maw={620}>
            {t('finance.cashDesk.description')}
          </Text>
        </Stack>
        {canPickDay && (
          <Group gap="xs" align="flex-end">
            <DatePickerInput
              aria-label={t('finance.cashDesk.day')}
              valueFormat="DD.MM.YYYY"
              value={chosenDay ?? today()}
              onChange={setDay}
              maxDate={today()}
              w={140}
            />
            <Button variant="default" onClick={() => setDay(null)} disabled={!chosenDay}>
              {t('finance.cashDesk.today')}
            </Button>
          </Group>
        )}
      </Group>

      {data?.close ? (
        <ClosedDay close={data.close} canReopen={canReopen} />
      ) : (
        data && !data.editable && <Alert color="gray">{t('finance.cashDesk.readOnly')}</Alert>
      )}

      {editable && (
        <Group justify="space-between" gap="xs">
          <SimpleGrid
            cols={{ base: 2, sm: 3 }}
            spacing="xs"
            w={{ base: '100%', sm: 'fit-content' }}
          >
            <Button
              size="md"
              px="xs"
              leftSection={<IconPlus size={16} />}
              onClick={() => setEditing({ kind: 'payment' })}
            >
              {t('finance.cashDesk.addPayment')}
            </Button>
            <Button
              size="md"
              px="xs"
              variant="outline"
              leftSection={<IconReceipt size={16} />}
              onClick={() => setEditing({ kind: 'expense' })}
            >
              {t('finance.cashDesk.addExpense')}
            </Button>
            <Button
              size="md"
              px="xs"
              variant="outline"
              leftSection={<IconShoppingBag size={16} />}
              onClick={() => setSelling(true)}
            >
              {t('sales.newSale')}
            </Button>
            <Button {...closeDay} px="xs" hiddenFrom="sm" />
          </SimpleGrid>
          <Button {...closeDay} visibleFrom="sm" />
        </Group>
      )}

      {day.isError ? (
        <Alert color="red">
          <Group justify="space-between">
            {t('finance.cashDesk.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void day.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      ) : !data ? (
        <Center py="xl">
          <Loader />
        </Center>
      ) : (
        <>
          <DayTotals data={data} />
          <Section title={t('finance.cashDesk.payments.title')}>
            {data.payments.length === 0 ? (
              <EmptyText>{t('finance.cashDesk.payments.empty')}</EmptyText>
            ) : (
              data.payments.map((payment, index) => (
                <EntryRow
                  key={payment.id}
                  divider={index > 0}
                  time={payment.created_at}
                  title={payment.source_name}
                  details={[
                    payment.note,
                    payment.staff_member_name,
                    payment.payment_method === 'cash' && payment.sale_info?.cash_received
                      ? t('sales.cashGiven', {
                          received: formatMoney(payment.sale_info.cash_received),
                          change: formatMoney(payment.sale_info.cash_change ?? '0'),
                        })
                      : null,
                  ]}
                  link={payment.sale_info && <SaleLink sale={payment.sale_info} />}
                  amount={payment.gross_amount}
                  badge={
                    payment.payment_method
                      ? t(`finance.expenses.paymentMethods.${payment.payment_method}`)
                      : t('finance.cashDesk.payments.noMethod')
                  }
                  menu={
                    editable &&
                    !payment.sale_info && (
                      <EntryMenu
                        name={payment.source_name}
                        onEdit={() => setEditing({ kind: 'payment', entry: payment })}
                        onRemove={() =>
                          removePayment.mutate({ id: payment.id, data: { is_archived: true } })
                        }
                      />
                    )
                  }
                />
              ))
            )}
          </Section>
          <Section title={t('finance.cashDesk.expenses.title')}>
            {data.expenses.length === 0 ? (
              <EmptyText>{t('finance.cashDesk.expenses.empty')}</EmptyText>
            ) : (
              data.expenses.map((expense, index) => (
                <EntryRow
                  key={expense.id}
                  divider={index > 0}
                  time={expense.created_at}
                  title={expense.supplier || expense.category_name}
                  details={[
                    expense.supplier ? expense.category_name : '',
                    expense.description,
                    expense.staff_member_name,
                  ]}
                  amount={`-${expense.gross_amount}`}
                  icon={
                    expense.attachment_count > 0 && (
                      <IconPaperclip
                        size={14}
                        role="img"
                        aria-label={t('finance.cashDesk.expenses.receipt')}
                      />
                    )
                  }
                  menu={
                    editable && (
                      <EntryMenu
                        name={expense.supplier || expense.category_name}
                        onEdit={() => setEditing({ kind: 'expense', entry: expense })}
                        onRemove={() =>
                          removeExpense.mutate({ id: expense.id, data: { is_archived: true } })
                        }
                      />
                    )
                  }
                />
              ))
            )}
          </Section>
          {canPickDay && <ClosesHistory day={data.date} onPick={setDay} />}
        </>
      )}

      <CheckoutModal opened={selling} onClose={() => setSelling(false)} />

      {options.data && (
        <>
          {data && (
            <CloseDayModal
              key={`close-${closing}`}
              opened={closing}
              day={data}
              options={options.data}
              date={entryDate}
              onClose={() => setClosing(false)}
            />
          )}
          <PaymentModal
            // A new key gives every opening a fresh form.
            key={`payment-${editing?.kind === 'payment' ? (editing.entry?.id ?? 'new') : ''}`}
            opened={editing?.kind === 'payment'}
            payment={editing?.kind === 'payment' ? editing.entry : undefined}
            options={options.data}
            date={entryDate}
            onClose={() => setEditing(undefined)}
          />
          <CashExpenseModal
            key={`expense-${editing?.kind === 'expense' ? (editing.entry?.id ?? 'new') : ''}`}
            opened={editing?.kind === 'expense'}
            expense={editing?.kind === 'expense' ? editing.entry : undefined}
            options={options.data}
            date={entryDate}
            onClose={() => setEditing(undefined)}
          />
        </>
      )}
    </Stack>
  )
}

function DayTotals({ data }: { data: CashDeskDay }) {
  const { t } = useTranslation()
  return (
    <Stack gap="xs">
      <SimpleGrid cols={{ base: 2, md: 4 }} spacing={{ base: 'xs', sm: 'sm' }}>
        {/* The morning's cash first, so a difference at closing can be explained (FIX-7). */}
        <Tile
          label={t('finance.cashDesk.totals.opening')}
          amount={data.opening_cash}
          hint={t(
            data.opening_cash === null
              ? 'finance.cashDesk.totals.openingUnknownHint'
              : 'finance.cashDesk.totals.openingHint',
          )}
        />
        <Tile
          label={t('finance.cashDesk.totals.payments')}
          amount={data.payments_total}
          hint={t('finance.cashDesk.totals.count', { count: data.payments.length })}
        />
        <Tile
          label={t('finance.cashDesk.totals.expenses')}
          amount={data.expenses_total}
          hint={t('finance.cashDesk.totals.count', { count: data.expenses.length })}
        />
        {data.expected_cash === null ? (
          <Tile
            label={t('finance.cashDesk.totals.cashChange')}
            amount={data.cash_change}
            hint={t('finance.cashDesk.totals.cashChangeHint')}
            highlighted
          />
        ) : (
          <Tile
            label={t('finance.cashDesk.totals.expectedCash')}
            amount={data.expected_cash}
            hint={t('finance.cashDesk.totals.expectedCashHint', {
              opening: formatMoney(data.opening_cash ?? '0'),
              change: formatMoney(data.cash_change, { signed: true }),
            })}
            highlighted
          />
        )}
      </SimpleGrid>
      {data.payment_methods.length > 0 && (
        <Group gap="md">
          <Text size="sm" c="dimmed">
            {t('finance.cashDesk.totals.byMethod')}
          </Text>
          {data.payment_methods.map((row) => (
            <Text key={row.payment_method} size="sm">
              {t(`finance.expenses.paymentMethods.${row.payment_method}`)}{' '}
              <Text span fw={600}>
                {formatMoney(row.gross_total)}
              </Text>
            </Text>
          ))}
        </Group>
      )}
    </Stack>
  )
}

function Tile({
  label,
  amount,
  hint,
  highlighted = false,
}: {
  label: string
  /** Null when it is not known yet. */
  amount: string | null
  hint: string
  highlighted?: boolean
}) {
  return (
    <Paper
      withBorder
      p="sm"
      radius="md"
      bg={highlighted ? 'var(--mantine-color-default-hover)' : undefined}
    >
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text fw={700} size="lg">
        {amount === null ? '–' : formatMoney(amount)}
      </Text>
      <Text size="xs" c="dimmed">
        {hint}
      </Text>
    </Paper>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack gap="xs">
      <Title order={4} fz="md">
        {title}
      </Title>
      <Paper withBorder radius="md" px="md" py={4}>
        {children}
      </Paper>
    </Stack>
  )
}

function EmptyText({ children }: { children: ReactNode }) {
  return (
    <Text size="sm" c="dimmed" py="xs">
      {children}
    </Text>
  )
}

type EntryRowProps = {
  divider: boolean
  time: string
  title: string
  details: (string | null | undefined)[]
  amount: string
  badge?: string
  icon?: ReactNode
  menu: ReactNode
  link?: ReactNode
}

function EntryRow({
  divider,
  time,
  title,
  details,
  amount,
  badge,
  icon,
  menu,
  link,
}: EntryRowProps) {
  const subtitle = details.filter(Boolean).join(' · ')
  return (
    <Group
      justify="space-between"
      wrap="nowrap"
      py={8}
      style={divider ? { borderTop: '1px solid var(--mantine-color-default-border)' } : undefined}
    >
      <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
        <Text size="sm" c="dimmed" w={40}>
          {formatTime(time)}
        </Text>
        <Stack gap={0} style={{ minWidth: 0 }}>
          <Group gap={6} wrap="nowrap">
            <Text size="sm" fw={500} truncate>
              {title}
            </Text>
            {icon}
          </Group>
          {subtitle && (
            <Text size="xs" c="dimmed" lineClamp={2}>
              {subtitle}
            </Text>
          )}
          {link}
        </Stack>
      </Group>
      <Group gap="xs" wrap="nowrap">
        {badge && (
          <Badge variant="light" color="gray" visibleFrom="xs">
            {badge}
          </Badge>
        )}
        <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
          {formatMoney(amount)}
        </Text>
        {menu}
      </Group>
    </Group>
  )
}

function EntryMenu({
  name,
  onEdit,
  onRemove,
}: {
  name: string
  onEdit: () => void
  onRemove: () => void
}) {
  const { t } = useTranslation()
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <MoreButton label={t('finance.cashDesk.menu', { name })} />
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Item onClick={onEdit}>{t('finance.cashDesk.edit')}</Menu.Item>
        <Menu.Item color="red" onClick={onRemove}>
          {t('finance.cashDesk.remove')}
        </Menu.Item>
      </Menu.Dropdown>
    </Menu>
  )
}
