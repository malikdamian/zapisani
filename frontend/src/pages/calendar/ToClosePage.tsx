import {
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Center,
  Checkbox,
  ColorSwatch,
  Group,
  Loader,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { DataTable } from 'mantine-datatable'
import { Fragment, type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../../api/client'
import type { BulkRefused, PaymentMethodEnum, ToClose } from '../../api/generated/model'
import {
  useSalesBulkCloseCreate,
  useSalesBulkNoShowCreate,
  useSalesSettingsRetrieve,
  useSalesToCloseList,
} from '../../api/generated/sales/sales'
import { useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { seesEveryone } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { formatDayHeading, formatMoney, formatPrice } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { clientName } from '../clients/clients'
import { CheckoutModal } from '../sales/CheckoutModal'
import { centsOf } from '../sales/checkout'
import { todayInApp } from '../vouchers/vouchers'
import { serviceList, staffName, visitPeople } from './calendar'
import { FormStateBadge } from './forms/FormStateBadge'
import { CalendarHeader } from './CalendarHeader'
import {
  addOnsPrice,
  allCovered,
  bulkVisits,
  groupByDay,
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
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const [person, setPerson] = useState<number | null>(null)
  const [before, setBefore] = useState<string | null>(() => todayInApp())
  const [selected, setSelected] = useState<ToClose[]>([])
  const [inputs, setInputs] = useState<Record<number, RowInput>>({})
  const [problems, setProblems] = useState<Record<number, string[]>>({})
  const [done, setDone] = useState<string>()
  const [checkout, setCheckout] = useState<ToClose | null>(null)
  const visits = useSalesToCloseList({
    staff_member: person ?? undefined,
    date_before: before ?? undefined,
  })
  const settings = useSalesSettingsRetrieve()
  const staff = useStaffMembersList()
  const services = useServicesList()
  const closeMany = useSalesBulkCloseCreate({ mutation: { meta: { errorHandledInline: true } } })
  const markMany = useSalesBulkNoShowCreate({ mutation: { meta: { errorHandledInline: true } } })

  const me = useCurrentUser()
  const method = settings.data?.bulk_payment_method ?? 'card'
  const today = todayInApp()
  const days = groupByDay(visits.data ?? [])
  const rows = days.flatMap((group) => group.bookings)
  // The heading of a day goes above its first visit.
  const headings = new Map(days.map((group) => [group.bookings[0].id, group]))
  const people = (staff.data ?? []).filter((entry) => entry.is_active !== false)
  const personOf = (id: number) => people.find((entry) => entry.id === id)
  const serviceOf = (id: number) => services.data?.find((entry) => entry.id === id)?.name ?? ''
  const chosen = selected.filter((booking) => rows.some((row) => row.id === booking.id))
  const prices = chosen.map((booking) => rowPrice(booking, inputs[booking.id]?.price))
  const isChosen = (booking: ToClose) => chosen.some((entry) => entry.id === booking.id)
  const selectable = rows.filter((booking) => !needsCheckout(booking))
  const missing = prices.some((price) => price === null)
  const total = prices.reduce<number>((sum, price) => sum + (price ?? 0), 0)

  const setInput = (id: number, changes: RowInput) =>
    setInputs((current) => ({ ...current, [id]: { ...current[id], ...changes } }))
  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => {
        const key = String(query.queryKey[0])
        return (
          key.startsWith('/api/sales/') ||
          key.startsWith('/api/bookings/') ||
          key.startsWith('/api/packages/') ||
          key.startsWith('/api/finance/')
        )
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
        onSuccess: (result) =>
          finished(
            [
              t('toClose.closed', {
                count: chosen.length,
                amount: formatMoney(fromCents(total)),
              }),
              result.with_package.length > 0
                ? t('toClose.closedWithKarnet', { count: result.with_package.length })
                : '',
            ]
              .filter(Boolean)
              .join(' '),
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

  const problemsOf = (booking: ToClose) => (
    <>
      {booking.form_state && booking.form_state !== 'signed' && (
        <Group gap={6}>
          <Text size="xs" c="dimmed">
            {t('visitForms.title')}:
          </Text>
          <FormStateBadge state={booking.form_state} />
        </Group>
      )}
      {problems[booking.id]?.map((message) => (
        <Text key={message} size="xs" c="red">
          {message}
        </Text>
      ))}
    </>
  )
  const peopleOf = (booking: ToClose) => (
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
  )
  const priceOf = (booking: ToClose) => {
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
      return (
        <Stack gap={0}>
          {!allCovered(booking) && (
            <Text size="sm">{formatMoney(fromCents(rowPrice(booking, null) ?? 0))}</Text>
          )}
          {booking.packages.map((planned) => (
            <Fragment key={planned.booking_item}>
              <Text size="sm" fw={600} c="brand.8">
                {t('checkout.karnet.fromKarnet')}
              </Text>
              <Text size="xs" c="dimmed">
                {t('packages.history.treatment', {
                  number: planned.number,
                  count: planned.treatments,
                })}
              </Text>
            </Fragment>
          ))}
        </Stack>
      )
    }
    const typed = inputs[booking.id]?.price
    const extras = addOnsPrice(booking)
    return (
      <NumberInput
        aria-label={t('toClose.columns.price')}
        description={
          extras > 0
            ? t('toClose.withAddOns', { price: formatPrice(fromCents(extras)) })
            : undefined
        }
        inputWrapperOrder={['label', 'input', 'description', 'error']}
        placeholder={formatPrice(item.price ?? '0', item.price_max)}
        value={typed === undefined || typed === null ? '' : typed / 100}
        onChange={(value) => setInput(booking.id, { price: centsOf(value) })}
        min={0}
        decimalScale={2}
        decimalSeparator=","
        hideControls
        size={isPhone ? 'sm' : 'xs'}
        w={isPhone ? '100%' : 110}
        styles={{ input: { textAlign: isPhone ? 'left' : 'right' } }}
        // Red only where it stops the closing: on a ticked visit (UX-5).
        error={(typed === undefined || typed === null) && isChosen(booking)}
      />
    )
  }
  const methodOf = (booking: ToClose) =>
    allCovered(booking) ? (
      <Text size="sm">{t('checkout.methods.package')}</Text>
    ) : (
      <Select
        aria-label={t('toClose.columns.method')}
        data={METHODS.map((value) => ({ value, label: t(`checkout.methods.${value}`) }))}
        value={inputs[booking.id]?.method ?? method}
        onChange={(value) => value && setInput(booking.id, { method: value as PaymentMethodEnum })}
        allowDeselect={false}
        size={isPhone ? 'sm' : 'xs'}
        w={isPhone ? '100%' : 120}
      />
    )
  const whenOf = (booking: ToClose) => <Text size="sm">{rowWhen(booking)}</Text>
  const headingOf = (booking: ToClose) => {
    const group = headings.get(booking.id)
    return (
      group && (
        <Text size="sm" fw={700} c={group.day < today ? 'orange.9' : undefined}>
          {formatDayHeading(group.day, today)}{' '}
          <Text span size="sm" c="dimmed">
            · {t('visit.clientVisits', { count: group.bookings.length })}
          </Text>
        </Text>
      )
    )
  }

  return (
    <Stack gap="sm">
      <CalendarHeader active="toClose" />
      <Group gap="md" align="flex-end" wrap="wrap">
        <Text c="dimmed" size="sm" style={{ flex: '1 1 320px' }}>
          {t('toClose.intro')}
        </Text>
        {seesEveryone(me) && (
          <Select
            aria-label={t('toClose.person')}
            placeholder={t('toClose.everyone')}
            data={people.map((entry) => ({ value: String(entry.id), label: staffName(entry) }))}
            value={person === null ? null : String(person)}
            onChange={(value) => setPerson(value ? Number(value) : null)}
            clearable
            w={{ base: '100%', xs: 200 }}
          />
        )}
        <DatePickerInput
          aria-label={t('toClose.until')}
          valueFormat="[do] DD.MM.YYYY"
          value={before}
          onChange={(value) => setBefore(value)}
          clearable
          w={{ base: '100%', xs: 170 }}
        />
      </Group>

      {chosen.length > 0 && (
        <Paper
          bg="teal.8"
          c="white"
          p="sm"
          radius="md"
          // In sight while the cards scroll.
          style={
            isPhone
              ? { position: 'sticky', top: 'calc(var(--app-shell-header-height) + 8px)', zIndex: 2 }
              : undefined
          }
        >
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

      {isPhone ? (
        <Stack gap="sm">
          {visits.isPending ? (
            <Center py="xl">
              <Loader />
            </Center>
          ) : (
            rows.length === 0 && (
              <Text c="dimmed" ta="center" py="xl">
                {t('toClose.empty')}
              </Text>
            )
          )}
          {selectable.length > 1 && (
            <Checkbox
              label={t('toClose.selectAll')}
              checked={selectable.every(isChosen)}
              indeterminate={chosen.length > 0 && !selectable.every(isChosen)}
              onChange={(event) => setSelected(event.currentTarget.checked ? selectable : [])}
            />
          )}
          {rows.map((booking) => (
            <Fragment key={booking.id}>
              {headingOf(booking)}
              <Paper withBorder p="sm" radius="md">
                <Stack gap={6}>
                  <Group justify="space-between" wrap="nowrap" align="flex-start">
                    {needsCheckout(booking) ? (
                      <Text fw={600}>{clientName(booking.client_info)}</Text>
                    ) : (
                      <Checkbox
                        label={clientName(booking.client_info)}
                        styles={{
                          label: { fontWeight: 600, fontSize: 'var(--mantine-font-size-md)' },
                        }}
                        checked={isChosen(booking)}
                        onChange={(event) =>
                          setSelected(
                            event.currentTarget.checked
                              ? [...chosen, booking]
                              : chosen.filter((entry) => entry.id !== booking.id),
                          )
                        }
                      />
                    )}
                    <Box style={{ flex: 'none' }}>{whenOf(booking)}</Box>
                  </Group>
                  <Text size="sm">{serviceList(booking, serviceOf)}</Text>
                  {problemsOf(booking)}
                  {peopleOf(booking)}
                  <SimpleGrid cols={2} spacing="xs">
                    <CardField label={t('toClose.columns.price')}>{priceOf(booking)}</CardField>
                    {!needsCheckout(booking) && (
                      <CardField label={t('toClose.columns.method')}>{methodOf(booking)}</CardField>
                    )}
                  </SimpleGrid>
                  <Button variant="default" h={44} onClick={() => setCheckout(booking)}>
                    {t('toClose.fullCheckout')}
                  </Button>
                </Stack>
              </Paper>
            </Fragment>
          ))}
        </Stack>
      ) : (
        <DataTable<ToClose>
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
          rowFactory={({ record, rowProps, children }) => (
            <Fragment key={record.id}>
              {headings.has(record.id) && (
                <Table.Tr bg="gray.0">
                  <Table.Td colSpan={8}>{headingOf(record)}</Table.Td>
                </Table.Tr>
              )}
              <Table.Tr {...rowProps}>{children}</Table.Tr>
            </Fragment>
          )}
          columns={[
            {
              accessor: 'when',
              title: t('toClose.columns.when'),
              noWrap: true,
              render: whenOf,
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
                  <Box hiddenFrom="lg">{peopleOf(booking)}</Box>
                  {problemsOf(booking)}
                </Stack>
              ),
            },
            {
              accessor: 'person',
              title: t('toClose.columns.person'),
              visibleMediaQuery: (theme) => `(min-width: ${theme.breakpoints.lg})`,
              render: peopleOf,
            },
            {
              accessor: 'price',
              title: t('toClose.columns.price'),
              textAlign: 'right',
              render: priceOf,
            },
            {
              accessor: 'method',
              title: t('toClose.columns.method'),
              render: methodOf,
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
      )}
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

function CardField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Stack gap={2}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Group mih={36}>{children}</Group>
    </Stack>
  )
}
