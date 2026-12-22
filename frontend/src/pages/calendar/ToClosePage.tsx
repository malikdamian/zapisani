import {
  Alert,
  Anchor,
  Badge,
  Button,
  ColorSwatch,
  Group,
  NumberInput,
  Paper,
  Select,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { DataTable } from 'mantine-datatable'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../../api/client'
import type { Booking, BulkRefused, PaymentMethodEnum } from '../../api/generated/model'
import {
  useSalesBulkCloseCreate,
  useSalesBulkNoShowCreate,
  useSalesSettingsRetrieve,
  useSalesToCloseList,
} from '../../api/generated/sales/sales'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { formatMoney, formatPrice } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { clientName } from '../clients/clients'
import { CheckoutModal } from '../sales/CheckoutModal'
import { centsOf } from '../sales/checkout'
import { todayInApp } from '../vouchers/vouchers'
import { serviceList, staffName, visitPeople } from './calendar'
import { CalendarTabs } from './CalendarTabs'
import {
  bulkVisits,
  fromEarlierDay,
  hasRange,
  needsCheckout,
  type RowInput,
  rowPrice,
  rowWhen,
} from './toClose'

const METHODS: readonly PaymentMethodEnum[] = ['card', 'cash', 'blik', 'transfer']

/** Kalendarz › Do rozliczenia (CHK-4): past visits closed or marked as no-show at once. */
export function ToClosePage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [person, setPerson] = useState<number | null>(null)
  const [before, setBefore] = useState<string | null>(() => todayInApp())
  const [selected, setSelected] = useState<Booking[]>([])
  const [inputs, setInputs] = useState<Record<number, RowInput>>({})
  const [problems, setProblems] = useState<Record<number, string[]>>({})
  const [done, setDone] = useState<string>()
  const [checkout, setCheckout] = useState<Booking | null>(null)
  const visits = useSalesToCloseList({
    staff_member: person ?? undefined,
    date_before: before ?? undefined,
  })
  const settings = useSalesSettingsRetrieve()
  const staff = useStaffMembersList()
  const services = useServicesList()
  const closeMany = useSalesBulkCloseCreate({ mutation: { meta: { errorHandledInline: true } } })
  const markMany = useSalesBulkNoShowCreate({ mutation: { meta: { errorHandledInline: true } } })

  const method = settings.data?.bulk_payment_method ?? 'card'
  const rows = visits.data ?? []
  const today = todayInApp()
  const people = (staff.data ?? []).filter((entry) => entry.is_active !== false)
  const personOf = (id: number) => people.find((entry) => entry.id === id)
  const serviceOf = (id: number) => services.data?.find((entry) => entry.id === id)?.name ?? ''
  const chosen = selected.filter((booking) => rows.some((row) => row.id === booking.id))
  const prices = chosen.map((booking) => rowPrice(booking, inputs[booking.id]?.price))
  const missing = prices.some((price) => price === null)
  const total = prices.reduce<number>((sum, price) => sum + (price ?? 0), 0)

  const setInput = (id: number, changes: RowInput) =>
    setInputs((current) => ({ ...current, [id]: { ...current[id], ...changes } }))
  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => {
        const key = String(query.queryKey[0])
        return key.startsWith('/api/sales/') || key.startsWith('/api/bookings/')
      },
    })
  const finished = (message: string) => {
    setDone(message)
    setSelected([])
    setProblems({})
    notifications.show({ color: 'green', message })
    void refresh()
  }
  const refused = (problem: unknown) => {
    const body = problem instanceof ApiError ? (problem.data as BulkRefused | undefined) : undefined
    if (body?.visits) {
      setProblems(Object.fromEntries(body.visits.map((entry) => [entry.booking, entry.messages])))
    } else {
      setProblems({})
      notifications.show({ color: 'red', message: t('errors.generic') })
    }
    void refresh()
  }
  const closeChosen = () =>
    closeMany.mutate(
      { data: { visits: bulkVisits(chosen, inputs, method) } },
      {
        onSuccess: () =>
          finished(
            t('toClose.closed', {
              count: chosen.length,
              amount: formatMoney(fromCents(total)),
            }),
          ),
        onError: refused,
      },
    )
  const markChosen = () =>
    markMany.mutate(
      { data: { visits: bulkVisits(chosen, {}, method) } },
      {
        onSuccess: () => finished(t('toClose.markedNoShow', { count: chosen.length })),
        onError: refused,
      },
    )

  return (
    <Stack>
      <Title order={1} size="h2">
        {t('modules.calendar')}
      </Title>
      <CalendarTabs active="toClose" />
      <Group gap="md" align="flex-end" wrap="wrap">
        <Text c="dimmed" size="sm" style={{ flex: '1 1 320px' }}>
          {t('toClose.intro')}
        </Text>
        <Select
          aria-label={t('toClose.person')}
          placeholder={t('toClose.everyone')}
          data={people.map((entry) => ({ value: String(entry.id), label: staffName(entry) }))}
          value={person === null ? null : String(person)}
          onChange={(value) => setPerson(value ? Number(value) : null)}
          clearable
          w={200}
        />
        <DatePickerInput
          aria-label={t('toClose.until')}
          valueFormat="[do] DD.MM.YYYY"
          value={before}
          onChange={(value) => setBefore(value)}
          clearable
          w={170}
        />
      </Group>

      {chosen.length > 0 && (
        <Paper bg="teal.8" c="white" p="sm" radius="md">
          <Group gap="sm" wrap="wrap">
            <Text fw={700}>
              {t('toClose.selected', {
                count: chosen.length,
                amount: formatMoney(fromCents(total)),
              })}
            </Text>
            <span style={{ flex: 1 }} />
            {missing && (
              <Badge color="yellow" variant="filled" c="dark">
                {t('toClose.missingPrice')}
              </Badge>
            )}
            <Button
              variant="white"
              color="teal"
              disabled={missing}
              loading={closeMany.isPending}
              onClick={closeChosen}
            >
              {t('toClose.closeSelected')}
            </Button>
            <Button
              variant="outline"
              color="white"
              loading={markMany.isPending}
              onClick={markChosen}
            >
              {t('toClose.noShow')}
            </Button>
          </Group>
        </Paper>
      )}
      {done && chosen.length === 0 && (
        <Alert color="green" withCloseButton onClose={() => setDone(undefined)}>
          {done}
        </Alert>
      )}
      {Object.keys(problems).length > 0 && <Alert color="red">{t('toClose.nothingSaved')}</Alert>}

      <DataTable<Booking>
        records={rows}
        fetching={visits.isPending}
        minHeight={rows.length ? undefined : 120}
        noRecordsText={t('toClose.empty')}
        withTableBorder
        borderRadius="md"
        verticalSpacing="xs"
        selectedRecords={chosen}
        onSelectedRecordsChange={setSelected}
        isRecordSelectable={(booking) => !needsCheckout(booking)}
        columns={[
          {
            accessor: 'when',
            title: t('toClose.columns.when'),
            noWrap: true,
            render: (booking) => (
              <Text size="sm" c={fromEarlierDay(booking, today) ? 'orange.9' : undefined}>
                {rowWhen(booking)}
              </Text>
            ),
          },
          {
            accessor: 'client',
            title: t('toClose.columns.client'),
            render: (booking) => (
              <Text size="sm" fw={600}>
                {clientName(booking.client_info)}
              </Text>
            ),
          },
          {
            accessor: 'service',
            title: t('toClose.columns.service'),
            render: (booking) => (
              <Stack gap={2}>
                <Text size="sm">{serviceList(booking, serviceOf)}</Text>
                {problems[booking.id]?.map((message) => (
                  <Text key={message} size="xs" c="red">
                    {message}
                  </Text>
                ))}
              </Stack>
            ),
          },
          {
            accessor: 'person',
            title: t('toClose.columns.person'),
            render: (booking) => (
              <Stack gap={2}>
                {visitPeople(booking).map((id) => {
                  const who = personOf(id)
                  return (
                    <Group key={id} gap={6} wrap="nowrap">
                      <ColorSwatch color={who?.color ?? 'transparent'} size={10} />
                      <Text size="sm">{who ? staffName(who) : '–'}</Text>
                    </Group>
                  )
                })}
              </Stack>
            ),
          },
          {
            accessor: 'price',
            title: t('toClose.columns.price'),
            textAlign: 'right',
            render: (booking) => {
              // A price is typed only for a visit of one service with a range.
              const [item] = booking.items
              if (needsCheckout(booking) || !item) {
                return (
                  <Text size="xs" c="dimmed">
                    {t('toClose.separately')}
                  </Text>
                )
              }
              if (!hasRange(booking)) {
                return <Text size="sm">{formatMoney(fromCents(rowPrice(booking, null) ?? 0))}</Text>
              }
              const typed = inputs[booking.id]?.price
              return (
                <NumberInput
                  aria-label={t('toClose.columns.price')}
                  placeholder={formatPrice(item.price, item.price_max)}
                  value={typed === undefined || typed === null ? '' : typed / 100}
                  onChange={(value) => setInput(booking.id, { price: centsOf(value) })}
                  min={0}
                  decimalScale={2}
                  decimalSeparator=","
                  hideControls
                  size="xs"
                  w={110}
                  styles={{ input: { textAlign: 'right' } }}
                  // Red only where it stops the closing: on a ticked visit (UX-5).
                  error={
                    (typed === undefined || typed === null) &&
                    chosen.some((entry) => entry.id === booking.id)
                  }
                />
              )
            },
          },
          {
            accessor: 'method',
            title: t('toClose.columns.method'),
            render: (booking) => (
              <Select
                aria-label={t('toClose.columns.method')}
                data={METHODS.map((value) => ({ value, label: t(`checkout.methods.${value}`) }))}
                value={inputs[booking.id]?.method ?? method}
                onChange={(value) =>
                  value && setInput(booking.id, { method: value as PaymentMethodEnum })
                }
                allowDeselect={false}
                size="xs"
                w={120}
              />
            ),
          },
          {
            accessor: 'actions',
            title: '',
            textAlign: 'right',
            render: (booking) => (
              <Anchor component="button" size="sm" fw={600} onClick={() => setCheckout(booking)}>
                {t('toClose.fullCheckout')}
              </Anchor>
            ),
          },
        ]}
      />
      <Text size="xs" c="dimmed">
        {t('toClose.note')}
      </Text>
      <CheckoutModal
        opened={checkout !== null}
        onClose={() => setCheckout(null)}
        booking={checkout ?? undefined}
        onSaved={() => void refresh()}
      />
    </Stack>
  )
}
