import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Checkbox,
  Chip,
  Divider,
  Grid,
  Group,
  Loader,
  Modal,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconGift,
  IconLock,
  IconLockOpen,
  IconPlus,
  IconSearch,
  IconTrash,
} from '@tabler/icons-react'
import { keepPreviousData, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { Fragment, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../../api/client'
import {
  useFinanceCashDeskClosesReopenCreate,
  useFinanceCashDeskDayRetrieve,
} from '../../api/generated/finance/finance'
import type {
  Booking,
  Draft,
  Sale,
  SaleMethodEnum,
  Service,
  StaffMember,
} from '../../api/generated/model'
import { usePackagesList } from '../../api/generated/packages/packages'
import { useSalesCreate, useSalesDraftRetrieve } from '../../api/generated/sales/sales'
import { useServicesAddOnsList, useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useVouchersList, useVouchersLookupRetrieve } from '../../api/generated/vouchers/vouchers'
import { useCurrentUser } from '../../auth/useMe'
import { formatDay, formatMoney, formatPhone, formatPrice } from '../../lib/format'
import { fromCents } from '../../lib/money'
import { staffName } from '../calendar/calendar'
import { FormWarning } from '../calendar/forms/FormWarning'
import { visitWhen } from '../calendar/visitActions'
import { StickyFooter } from '../../components/StickyFooter'
import { UnsavedDialog } from '../../components/UnsavedDialog'
import { useCloseGuard, useReportChanges } from '../../components/useCloseGuard'
import { ClientLink } from '../clients/ClientLink'
import { clientName } from '../clients/clients'
import { useRefreshCashDesk } from '../finance/cashDesk/queries'
import { RecipientField } from '../vouchers/RecipientField'
import { useSoldNotice } from '../vouchers/useSoldNotice'
import { formatCode, normaliseCode } from '../vouchers/vouchers'
import { ClientPicker, type PickedClient } from './ClientPicker'
import { messageTime } from '../messages/messaging'
import {
  addOnChoices,
  centsOf,
  changeCents,
  CHECKOUT_METHODS,
  type CheckoutLine,
  checkoutTotals,
  type ClientDiscount,
  coveredCents,
  incompleteLines,
  insertAddOn,
  instalmentLine,
  leftAfter,
  lineDiscount,
  linePrice,
  linesFromDraft,
  newKarnetLine,
  offCatalog,
  owedPackages,
  type PackageCover,
  payableLines,
  type PaymentState,
  paymentParts,
  planPackages,
  productLine,
  saleRequest,
  sendAfterVisit,
  sendsCare,
  thanksTime,
  serviceLine,
  usableVouchers,
  type VoucherInfo,
  voucherCap,
  voucherLine,
} from './checkout'
import { KarnetFields, OwedPackage, PackageCoverStrip } from './PackageRows'

type Props = {
  opened: boolean
  onClose: () => void
  /** The visit to close; without one it is a front-desk sale. */
  booking?: Booking
  onSaved?: (sale: Sale) => void
}

const COLUMNS = 24

/** Rozlicz wizytę (CHK-2, mockup "Rozliczenie"): items, discounts, payment and who took it. */
export function CheckoutModal({ opened, onClose, booking, onSaved }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const guard = useCloseGuard(onClose)
  const done = (sale: Sale) => {
    onClose()
    onSaved?.(sale)
  }
  const form = { onChanged: guard.onChanged, onCancel: onClose, onDone: done }
  return (
    <>
      <Modal
        opened={opened}
        {...guard.modal}
        title={t(booking ? 'checkout.title' : 'checkout.frontDeskTitle')}
        size={960}
        fullScreen={isPhone}
      >
        {opened &&
          (booking ? <VisitCheckout booking={booking} {...form} /> : <CheckoutForm {...form} />)}
      </Modal>
      <UnsavedDialog {...guard.dialog} />
    </>
  )
}

type FormProps = {
  onChanged: (changed: boolean) => void
  onCancel: () => void
  onDone: (sale: Sale) => void
}

function VisitCheckout({ booking, ...props }: FormProps & { booking: Booking }) {
  const { t } = useTranslation()
  const draft = useSalesDraftRetrieve({ booking: booking.id }, { query: { gcTime: 0 } })
  if (draft.isPending) return <Loader size="sm" />
  if (draft.isError) return <Alert color="red">{t('checkout.loadFailed')}</Alert>
  return <CheckoutForm {...props} booking={booking} draft={draft.data} />
}

function CheckoutForm({
  booking,
  draft,
  onChanged,
  onCancel,
  onDone,
}: FormProps & { booking?: Booking; draft?: Draft }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const staff = useStaffMembersList()
  const services = useServicesList()
  const addOns = useServicesAddOnsList({ query: { enabled: Boolean(draft) } })
  const me = useCurrentUser()
  // Money taken now belongs to today, also for an earlier visit. Without the right to Kasa only
  // saving says that the day is closed.
  const today = useFinanceCashDeskDayRetrieve(undefined, {
    query: { enabled: me.permissions.includes('cash_desk'), meta: { errorHandledInline: true } },
  })
  const close = today.data?.close
  const showSold = useSoldNotice()
  const create = useSalesCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [lines, setLines] = useState<CheckoutLine[]>(() => (draft ? linesFromDraft(draft) : []))
  const servicePct = Number(draft?.service_discount_pct ?? 0)
  const productPct = Number(draft?.product_discount_pct ?? 0)
  const [discountOn, setDiscountOn] = useState(servicePct > 0 || productPct > 0)
  const [payment, setPayment] = useState<PaymentState>({
    method: 'card',
    split: false,
    second: 'cash',
    firstCents: null,
    receivedCents: null,
    voucher: null,
  })
  const [receivedBy, setReceivedBy] = useState<number | null>(draft?.received_by ?? null)
  const [errors, setErrors] = useState<string[]>([])
  const [warnings, setWarnings] = useState<string[]>([])
  const [accept, setAccept] = useState(false)
  // Shown only when the salon sends a message after visits; ticked by default.
  const [sendThanks, setSendThanks] = useState(true)
  const [sendCare, setSendCare] = useState(true)
  const thanks = draft && thanksTime(draft, sendCare)
  const [voucherCode, setVoucherCode] = useState('')
  const [buyer, setBuyer] = useState<PickedClient | null>(null)
  useReportChanges(
    [lines, discountOn, payment, receivedBy, sendThanks, sendCare, voucherCode, buyer?.id],
    onChanged,
  )
  const [voucherQuery] = useDebouncedValue(normaliseCode(voucherCode), 300)
  const paysWithVoucher = payment.method === 'voucher'
  const lookup = useVouchersLookupRetrieve(
    { code: voucherQuery },
    {
      query: {
        enabled: paysWithVoucher && voucherQuery.length >= 3,
        retry: false,
        meta: { errorHandledInline: true },
      },
    },
  )
  const voucher = paysWithVoucher && lookup.data?.code === voucherQuery ? lookup.data : null

  const discount: ClientDiscount = { on: discountOn, servicePct, productPct }
  const clientId = draft?.client.id ?? buyer?.id ?? null
  const buyerPackages = usePackagesList(
    { client: clientId ?? undefined, status: 'all' },
    {
      query: { enabled: !draft && clientId !== null, meta: { errorHandledInline: true } },
    },
  )
  // The one ending first pays first, as in the draft of a visit.
  const packages =
    draft?.packages ??
    (clientId === null ? [] : [...(buyerPackages.data ?? [])]).sort((a, b) =>
      a.valid_until.localeCompare(b.valid_until),
    )
  const covers = planPackages(lines, packages)
  const covered = coveredCents(covers)
  // What karnety pay for is not money taken now.
  const payable = payableLines(lines, covers)
  const totals = checkoutTotals(payable, discount)
  const cap = voucherCap(voucher, payable, discount)
  const paying: PaymentState = { ...payment, voucher }
  const parts = paymentParts(paying, totals.total, cap)
  const change = changeCents(paying, parts)
  const cashDue = parts.some((part) => part.method === 'cash')
  const incomplete = incompleteLines(payable)
  const theirVouchers = useVouchersList(
    { status: 'active', client: clientId ?? undefined },
    { query: { enabled: clientId !== null, meta: { errorHandledInline: true } } },
  )
  const offered = paysWithVoucher
    ? []
    : usableVouchers(theirVouchers.data ?? [], clientId, payable, discount)
  // On a phone the button is always in sight, so what stops the saving may not be.
  const problems = useRef<HTMLDivElement>(null)
  const problemCount = errors.length + warnings.length
  useEffect(() => {
    if (problemCount > 0) problems.current?.scrollIntoView({ block: 'center' })
  }, [problemCount])
  const people = useMemo(
    () => (staff.data ?? []).filter((person) => person.is_active),
    [staff.data],
  )
  const firstPerson = lines.find((line) => line.staffMember !== null)?.staffMember ?? null
  const discountLabel = [
    servicePct > 0 ? t('checkout.discountOnServices', { pct: servicePct }) : null,
    productPct > 0 ? t('checkout.discountOnProducts', { pct: productPct }) : null,
  ]
    .filter(Boolean)
    .join(', ')

  const update = (key: string, changes: Partial<CheckoutLine>) => {
    setWarnings([])
    setLines((current) =>
      current.map((line) => (line.key === key ? { ...line, ...changes } : line)),
    )
  }
  const chooseBuyer = (chosen: PickedClient | null) => {
    setBuyer(chosen)
    // An instalment belongs to the karnet of the client chosen before.
    setLines((current) => current.filter((line) => (line.karnet?.id ?? null) === null))
  }
  const remove = (key: string) => setLines((current) => current.filter((line) => line.key !== key))
  const choose = (method: SaleMethodEnum) =>
    setPart({
      method,
      second: secondMethods(method).includes(payment.second)
        ? payment.second
        : secondMethods(method)[0],
    })
  const payWith = (code: string) => {
    setVoucherCode(code)
    // The method chosen so far pays the rest.
    setPart({ method: 'voucher', split: false, second: payment.method })
  }
  const setPart = (changes: Partial<PaymentState>) =>
    setPayment((current) => ({ ...current, ...changes }))

  const refresh = () =>
    queryClient.invalidateQueries({
      predicate: (query) => {
        const key = String(query.queryKey[0])
        return (
          key.startsWith('/api/bookings/') ||
          key.startsWith('/api/sales/') ||
          key.startsWith('/api/packages/') ||
          key.startsWith('/api/finance/')
        )
      },
    })

  const save = () => {
    setErrors([])
    create.mutate(
      {
        data: saleRequest({
          lines,
          covers,
          discount,
          payment: paying,
          receivedBy,
          booking: draft ? { id: draft.booking, version: draft.version } : undefined,
          visitAddOns: draft?.items.flatMap((item) =>
            item.add_ons.map((addOn) => addOn.booking_add_on),
          ),
          client: buyer?.id ?? null,
          acceptWarnings: accept,
          sendAfterVisit: sendAfterVisit(draft, sendThanks),
          sendCare: sendsCare(draft, sendCare),
        }),
      },
      {
        onSuccess: (sale) => {
          notifications.show({
            color: 'green',
            message: [
              t('checkout.saved', { total: formatMoney(fromCents(totals.total)) }),
              ...leftAfter(covers).map(({ name, left }) =>
                left === 0
                  ? t('checkout.karnet.usedUp', { name })
                  : t('checkout.karnet.leftNow', { name, count: left }),
              ),
            ].join(' '),
          })
          void showSold(sale)
          void refresh()
          onDone(sale)
        },
        onError: (problem) => {
          if (problem instanceof ApiError && problem.status === 409) {
            setErrors([t('checkout.changedMeanwhile')])
            void refresh()
            return
          }
          const found = saleProblems(problem)
          setWarnings(found.warnings)
          setErrors(
            found.errors.length || found.warnings.length ? found.errors : [t('errors.generic')],
          )
        },
      },
    )
  }

  const client = draft?.client
  const ready =
    !close &&
    lines.length > 0 &&
    incomplete.length === 0 &&
    (totals.total === 0 || parts.length > 0) &&
    (!payment.split || paysWithVoucher || parts.length === 2) &&
    (warnings.length === 0 || accept)

  const saveButton = { onClick: save, disabled: !ready, loading: create.isPending }

  return (
    <Stack gap="md">
      {close && <DayClosedAlert close={close.id} />}
      {booking && client && (
        <Stack gap={4}>
          <Text size="sm" c="dimmed">
            {visitWhen(booking)} ·{' '}
            <ClientLink id={client.id} size="sm">
              {clientName(client)}
            </ClientLink>
            {client.phone && ` · ${formatPhone(client.phone)}`}
          </Text>
          {client.alert && (
            <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
              <Text size="sm">
                <strong>{t('visit.alert')}</strong> {client.alert}
              </Text>
            </Alert>
          )}
          <FormWarning state={booking.form_state} />
        </Stack>
      )}

      {!booking && <ClientPicker label={t('sales.client')} value={buyer} onChange={chooseBuyer} />}

      <Paper withBorder radius="md">
        <Grid columns={COLUMNS} gap="xs" px="sm" py={6} visibleFrom="sm">
          <Header span={8}>{t('checkout.columns.item')}</Header>
          <Header span={4}>{t('checkout.columns.person')}</Header>
          <Header span={4} right>
            {t('checkout.columns.listPrice')}
          </Header>
          <Header span={3} right>
            {t('checkout.columns.discount')}
          </Header>
          <Header span={3} right>
            {t('checkout.columns.price')}
          </Header>
          <Header span={2}>{t('checkout.columns.free')}</Header>
        </Grid>
        {lines.map((line, index) => {
          const item = draft?.items.find((entry) => entry.booking_item === line.bookingItem)
          const lastOfItem = item && lines[index + 1]?.bookingItem !== item.booking_item
          return (
            <Fragment key={line.key}>
              <LineRow
                line={line}
                cover={covers.get(line.key)}
                discount={discount}
                people={people}
                services={services.data ?? []}
                onChange={(changes) => update(line.key, changes)}
                onRemove={
                  line.bookingItem && line.kind === 'service' ? undefined : () => remove(line.key)
                }
              />
              {lastOfItem && (
                <AddOnsOfService
                  service={item.name}
                  choices={addOnChoices(item, lines, addOns.data ?? [])}
                  // Only a service with add-ons in the checkout needs to say who pays for them.
                  paidApart={
                    line.kind === 'addon' &&
                    covers.get(`item-${item.booking_item}`)?.ticked === true
                  }
                  onAdd={(added) => {
                    setWarnings([])
                    setLines((current) => insertAddOn(current, added))
                  }}
                />
              )}
            </Fragment>
          )
        })}
        {lines.length === 0 && (
          <Text size="sm" c="dimmed" p="sm">
            {t('checkout.empty')}
          </Text>
        )}
        <Group
          gap="xs"
          p="sm"
          style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
        >
          <Button
            size="xs"
            variant="default"
            leftSection={<IconPlus size={16} />}
            onClick={() => setLines((current) => [...current, newServiceLine(firstPerson)])}
          >
            {t('checkout.addService')}
          </Button>
          <Button
            size="xs"
            variant="default"
            leftSection={<IconPlus size={16} />}
            onClick={() => setLines((current) => [...current, productLine()])}
          >
            {t('checkout.addProduct')}
          </Button>
          <Button
            size="xs"
            variant="default"
            leftSection={<IconPlus size={16} />}
            onClick={() => setLines((current) => [...current, voucherLine()])}
          >
            {t('checkout.addVoucher')}
          </Button>
          <Button
            size="xs"
            variant="default"
            leftSection={<IconPlus size={16} />}
            onClick={() => setLines((current) => [...current, newKarnetLine()])}
          >
            {t('checkout.karnet.add')}
          </Button>
          {(servicePct > 0 || productPct > 0) && (
            <Checkbox
              ml="auto"
              size="sm"
              label={t('checkout.clientDiscount', {
                text: discountLabel,
              })}
              checked={discountOn}
              onChange={(event) => setDiscountOn(event.currentTarget.checked)}
            />
          )}
        </Group>
      </Paper>

      {owedPackages(packages, lines).map((item) => (
        <OwedPackage
          key={item.id}
          item={item}
          onAdd={() => setLines((current) => [...current, instalmentLine(item)])}
        />
      ))}

      <Group
        justify="flex-end"
        gap="lg"
        align="baseline"
        visibleFrom={totals.discounts > 0 || covered > 0 ? undefined : 'sm'}
      >
        {covered > 0 && (
          <Text size="sm" fw={600} c="brand.8">
            {t('checkout.karnet.covered', { amount: formatMoney(fromCents(covered)) })}
          </Text>
        )}
        <Text c="dimmed" size="sm">
          {t('checkout.discountTotal', { amount: formatMoney(fromCents(totals.discounts)) })}
        </Text>
        <Text fw={700} size="xl" visibleFrom="sm">
          {t('checkout.total', { amount: formatMoney(fromCents(totals.total)) })}
        </Text>
      </Group>

      {totals.total > 0 &&
        offered.map((item) => (
          <Paper key={item.id} p="sm" radius="md" bg="var(--mantine-primary-color-light)">
            <Group justify="space-between" wrap="nowrap" gap="sm">
              <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
                <IconGift size={16} style={{ flex: 'none' }} />
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={600}>
                    {item.kind === 'amount'
                      ? t('checkout.hasVoucher', { amount: formatMoney(item.balance) })
                      : t('checkout.hasServiceVoucher', { service: item.service_name ?? '' })}
                  </Text>
                  <Text size="sm">
                    {formatCode(item.code)},{' '}
                    {t('checkout.voucherValidUntil', { date: formatDay(item.valid_until) })}
                  </Text>
                </div>
              </Group>
              <Button style={{ flex: 'none' }} onClick={() => payWith(item.code)}>
                {t('checkout.useVoucher')}
              </Button>
            </Group>
          </Paper>
        ))}

      {totals.total > 0 && (
        <Stack gap="xs">
          <Text fw={600}>{t('checkout.payment')}</Text>
          <Group gap="xs">
            <Chip.Group
              value={payment.method}
              onChange={(value) => choose(value as SaleMethodEnum)}
            >
              <Group gap="xs" role="group" aria-label={t('checkout.payment')}>
                {CHECKOUT_METHODS.map((method) => (
                  <Chip key={method} value={method}>
                    {t(`checkout.methods.${method}`)}
                  </Chip>
                ))}
              </Group>
            </Chip.Group>
            {!paysWithVoucher && (
              <Button
                size="xs"
                variant="subtle"
                onClick={() => setPart({ split: !payment.split, firstCents: null })}
              >
                {t(payment.split ? 'checkout.oneMethod' : 'checkout.split')}
              </Button>
            )}
          </Group>
          {paysWithVoucher && (
            <VoucherField
              code={voucherCode}
              onCode={setVoucherCode}
              voucher={voucher}
              notFound={lookup.isError && voucherQuery.length >= 3}
              capCents={cap}
              client={clientId}
            />
          )}
          {(payment.split || parts.length === 2) && (
            <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
              <Paper withBorder p="sm" radius="md">
                {paysWithVoucher ? (
                  <Stack gap={2}>
                    <Text size="xs" c="dimmed">
                      {t('checkout.methods.voucher')}
                    </Text>
                    <Text fw={700} size="lg">
                      {formatMoney(fromCents(parts[0]?.cents ?? 0))}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {t('checkout.voucherPart')}
                    </Text>
                  </Stack>
                ) : (
                  <NumberInput
                    label={t(`checkout.methods.${payment.method}`)}
                    value={fromCentsInput(parts[0]?.cents ?? null)}
                    onChange={(value) => setPart({ firstCents: centsOf(value) })}
                    {...amountProps}
                  />
                )}
              </Paper>
              <Paper withBorder p="sm" radius="md">
                <Stack gap={6}>
                  <Chip.Group
                    value={payment.second}
                    onChange={(value) => setPart({ second: value as SaleMethodEnum })}
                  >
                    <Group gap={6} role="group" aria-label={t('checkout.secondMethod')}>
                      {secondMethods(payment.method).map((method) => (
                        <Chip key={method} value={method} size="xs">
                          {t(`checkout.methods.${method}`)}
                        </Chip>
                      ))}
                    </Group>
                  </Chip.Group>
                  <Text fw={700} size="lg">
                    {formatMoney(fromCents(parts[1]?.cents ?? 0))}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {t('checkout.rest')}
                  </Text>
                </Stack>
              </Paper>
            </SimpleGrid>
          )}
          {cashDue && (
            <Group gap="md" align="flex-end">
              <NumberInput
                label={t('checkout.cashReceived')}
                value={fromCentsInput(payment.receivedCents)}
                onChange={(value) => setPart({ receivedCents: centsOf(value) })}
                w={160}
                {...amountProps}
              />
              <Text pb={6}>
                {t('checkout.change')}{' '}
                <strong>{change === null ? '–' : formatMoney(fromCents(change))}</strong>
              </Text>
            </Group>
          )}
        </Stack>
      )}

      <div ref={problems} hidden={problemCount === 0} />
      {warnings.map((message) => (
        <Alert key={message} color="yellow" variant="light">
          <Text size="sm">{message}</Text>
        </Alert>
      ))}
      {warnings.length > 0 && (
        <Checkbox
          label={t('checkout.acceptWarnings')}
          checked={accept}
          onChange={(event) => setAccept(event.currentTarget.checked)}
        />
      )}
      {draft?.send_care && (
        <Checkbox
          label={t('checkout.sendCare')}
          description={
            draft.care_problem
              ? t('visitMessages.willSkip', { reason: draft.care_problem })
              : undefined
          }
          disabled={Boolean(draft.care_problem)}
          checked={sendCare && !draft.care_problem}
          onChange={(event) => setSendCare(event.currentTarget.checked)}
        />
      )}
      {draft?.send_after_visit && (
        <Checkbox
          label={t('checkout.sendThanks')}
          description={
            draft.after_visit_problem
              ? t('visitMessages.willSkip', { reason: draft.after_visit_problem })
              : thanks
                ? t(thanks.moved ? 'checkout.sendThanksMoved' : 'checkout.sendThanksAt', {
                    when: messageTime(dayjs(thanks.at)),
                  })
                : t('checkout.sendThanksHint')
          }
          disabled={Boolean(draft.after_visit_problem)}
          checked={sendThanks && !draft.after_visit_problem}
          onChange={(event) => setSendThanks(event.currentTarget.checked)}
        />
      )}
      {errors.map((message) => (
        <Alert key={message} color="red">
          <Text size="sm">{message}</Text>
        </Alert>
      ))}
      {incomplete.length > 0 && (
        <Text size="sm" c="orange.8">
          {t('checkout.incomplete')}
        </Text>
      )}

      <Divider />
      <Group gap="md" align="flex-end" wrap="wrap">
        <Select
          label={t('checkout.receivedBy')}
          data={people.map((person) => ({ value: String(person.id), label: staffName(person) }))}
          value={receivedBy === null ? null : String(receivedBy)}
          onChange={(value) => setReceivedBy(value ? Number(value) : null)}
          clearable
          w={{ base: '100%', sm: 220 }}
        />
        <Text size="sm" c="dimmed" style={{ flex: 1, minWidth: 200 }}>
          {t('checkout.revenueHint')}
        </Text>
        <Group gap="xs" wrap="nowrap" visibleFrom="sm">
          <Button variant="default" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
          <Button {...saveButton}>
            {t('checkout.save', { amount: formatMoney(fromCents(totals.total)) })}
          </Button>
        </Group>
      </Group>
      {/* The window's X cancels. */}
      <StickyFooter hiddenFrom="sm" justify="space-between" wrap="nowrap">
        <div>
          <Text size="xs" c="dimmed">
            {t('checkout.columns.price')}
          </Text>
          <Text fw={700} size="xl" lh={1.2}>
            {formatMoney(fromCents(totals.total))}
          </Text>
        </div>
        <Button {...saveButton} size="md" flex="0 1 190px">
          {t('checkout.saveShort')}
        </Button>
      </StickyFooter>
    </Stack>
  )

  function newServiceLine(person: number | null): CheckoutLine {
    return { ...productLine(), kind: 'service', staffMember: person, listCents: 0 }
  }
}

/** Today is closed in Kasa, so no sale can be saved until the day is opened again. */
function DayClosedAlert({ close }: { close: number }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const refresh = useRefreshCashDesk()
  const reopen = useFinanceCashDeskClosesReopenCreate({
    mutation: {
      onSuccess: () => {
        notifications.show({ color: 'green', message: t('finance.cashDesk.close.reopened') })
        void refresh()
      },
    },
  })
  const canReopen = me.permissions.includes('manage_finance')
  return (
    <Alert color="orange" variant="light" icon={<IconLock size={16} />}>
      <Stack gap="xs" align="flex-start">
        <Text size="sm">
          {t('checkout.dayClosed')} {!canReopen && t('checkout.dayClosedAsk')}
        </Text>
        {canReopen && (
          <Button
            size="xs"
            variant="default"
            leftSection={<IconLockOpen size={16} />}
            loading={reopen.isPending}
            onClick={() => reopen.mutate({ id: close })}
          >
            {t('finance.cashDesk.close.reopen')}
          </Button>
        )}
      </Stack>
    </Alert>
  )
}

/** Under a service of the visit (mockup "RozliczenieDodatki"): what the client also chose. */
function AddOnsOfService({
  service,
  choices,
  paidApart,
  onAdd,
}: {
  service: string
  choices: CheckoutLine[]
  /** A karnet covers the service, but not its add-ons. */
  paidApart: boolean
  onAdd: (line: CheckoutLine) => void
}) {
  const { t } = useTranslation()
  if (choices.length === 0 && !paidApart) return null
  return (
    <Stack gap={6} px="sm" pb="xs">
      {choices.length > 0 && (
        <Group gap={6}>
          <Text size="sm" c="dimmed">
            {t('checkout.addOns.add')}
          </Text>
          {choices.map((line) => (
            <Button
              key={line.key}
              size="xs"
              variant="default"
              leftSection={<IconPlus size={16} />}
              onClick={() => onAdd(line)}
            >
              {line.name}, {formatPrice(fromCents(line.listCents ?? 0))}
            </Button>
          ))}
        </Group>
      )}
      {paidApart && (
        <Text size="sm" c="brand.8">
          {t('checkout.addOns.paidApart', { service })}
        </Text>
      )}
    </Stack>
  )
}

type LineProps = {
  line: CheckoutLine
  /** The karnet that pays for the service, or could. */
  cover?: PackageCover
  discount: ClientDiscount
  people: StaffMember[]
  services: Service[]
  onChange: (changes: Partial<CheckoutLine>) => void
  onRemove?: () => void
}

function LineRow({ line, cover, discount, people, services, onChange, onRemove }: LineProps) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 47.99em)') ?? false
  const amountLabel = t(
    line.kind === 'package' ? 'checkout.karnet.paidNow' : 'checkout.columns.listPrice',
  )
  const overDue = Boolean(
    line.karnet?.dueCents && line.listCents !== null && line.listCents > line.karnet.dueCents,
  )
  // On a phone there is no header row, so every field has its own label.
  const label = (text: string) => (isPhone ? text : undefined)
  const covered = cover?.ticked === true
  // A voucher, a karnet and a service paid with one take no discount and are never free.
  const plain = line.kind === 'voucher' || line.kind === 'package' || covered
  const chooseService = line.kind === 'service' && line.bookingItem === null
  const sub =
    line.kind === 'addon'
      ? t(line.bookingAddOn === null ? 'checkout.addOns.added' : 'checkout.addOns.fromVisit', {
          vat: line.vatRate,
        })
      : line.bookingItem
        ? t('checkout.fromVisit', { vat: line.vatRate })
        : line.kind === 'service'
          ? t('checkout.addedService', { vat: line.vatRate })
          : line.kind === 'package'
            ? line.karnet?.id === null
              ? t('checkout.karnet.sold')
              : ''
            : t(line.kind === 'voucher' ? 'checkout.voucherSold' : 'checkout.product')
  return (
    <Grid
      columns={COLUMNS}
      gap="xs"
      px="sm"
      py="xs"
      align={isPhone ? 'flex-end' : 'center'}
      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Grid.Col span={{ base: COLUMNS, sm: 8 }}>
        {chooseService ? (
          <Select
            label={label(t('checkout.columns.item'))}
            aria-label={t('checkout.columns.item')}
            placeholder={t('checkout.chooseService')}
            data={services
              .filter((service) => !service.is_archived)
              .map((service) => ({ value: String(service.id), label: service.name }))}
            value={line.service === null ? null : String(line.service)}
            onChange={(value) => {
              const service = services.find((entry) => String(entry.id) === value)
              if (!service) return
              const next = serviceLine(service, line.staffMember)
              onChange({ ...next, key: line.key })
            }}
            searchable
            size="xs"
          />
        ) : line.kind === 'package' ? (
          <KarnetFields line={line} onChange={onChange} />
        ) : line.kind === 'voucher' ? (
          <Stack gap={4}>
            <Text fw={600} size="sm">
              {t('checkout.voucherName')}
            </Text>
            <RecipientField
              value={{ name: line.recipient, client: line.recipientClient }}
              onChange={(recipient) =>
                onChange({ recipient: recipient.name, recipientClient: recipient.client })
              }
              size="xs"
            />
          </Stack>
        ) : line.kind === 'product' ? (
          <Stack gap={4}>
            <TextInput
              label={label(t('checkout.productName'))}
              aria-label={t('checkout.productName')}
              placeholder={t('checkout.productName')}
              value={line.name}
              onChange={(event) => onChange({ name: event.currentTarget.value })}
              size="xs"
            />
            <NumberInput
              label={label(t('checkout.purchaseCost'))}
              aria-label={t('checkout.purchaseCost')}
              placeholder={t('checkout.purchaseCost')}
              value={fromCentsInput(line.purchaseCents)}
              onChange={(value) => onChange({ purchaseCents: centsOf(value) })}
              size="xs"
              {...amountProps}
            />
          </Stack>
        ) : (
          <Text fw={600} size="sm">
            {line.kind === 'addon' && '+ '}
            {line.name}
          </Text>
        )}
        <Text size="xs" c="dimmed">
          {sub}
          {line.range &&
            ` · ${t('checkout.range', {
              min: formatMoney(fromCents(line.range.min)),
              max: formatMoney(fromCents(line.range.max)),
            })}`}
        </Text>
        {!covered && offCatalog(line) && line.catalog && (
          <Text size="xs" c="orange.8">
            {t('checkout.catalog', {
              price: formatPrice(
                fromCents(line.catalog.min),
                line.catalog.max === null ? null : fromCents(line.catalog.max),
              ),
            })}
          </Text>
        )}
      </Grid.Col>
      <Grid.Col
        span={{ base: COLUMNS / 2, sm: 4 }}
        visibleFrom={line.kind === 'service' ? undefined : 'sm'}
      >
        {line.kind === 'service' ? (
          <Select
            label={label(t('checkout.columns.person'))}
            aria-label={t('checkout.columns.person')}
            data={people.map((person) => ({ value: String(person.id), label: staffName(person) }))}
            value={line.staffMember === null ? null : String(line.staffMember)}
            onChange={(value) => onChange({ staffMember: value ? Number(value) : null })}
            size="xs"
          />
        ) : (
          <Text size="sm" c="dimmed">
            –
          </Text>
        )}
      </Grid.Col>
      <Grid.Col
        span={{ base: line.kind === 'service' ? COLUMNS / 2 : COLUMNS, sm: 4 }}
        ta={{ sm: 'right' }}
        visibleFrom={covered ? 'sm' : undefined}
      >
        {covered ? (
          <Text size="sm" c="dimmed">
            –
          </Text>
        ) : (
          <NumberInput
            label={line.kind === 'package' ? amountLabel : label(amountLabel)}
            aria-label={amountLabel}
            value={fromCentsInput(line.listCents)}
            onChange={(value) => onChange({ listCents: centsOf(value) })}
            size="xs"
            styles={{ input: { textAlign: 'right' } }}
            error={overDue}
            {...amountProps}
          />
        )}
        {overDue && line.karnet?.dueCents && (
          <Text size="xs" c="red">
            {t('checkout.karnet.atMost', {
              amount: formatPrice(fromCents(line.karnet.dueCents)),
            })}
          </Text>
        )}
      </Grid.Col>
      <Grid.Col
        span={{ base: 8, sm: 3 }}
        ta={{ sm: 'right' }}
        visibleFrom={plain ? 'sm' : undefined}
      >
        {plain ? (
          <Text size="sm" c="dimmed">
            –
          </Text>
        ) : line.free ? (
          <PhoneLabel text={t('checkout.columns.discount')}>
            <Text size="sm" c="orange.8">
              {t('checkout.freeLabel')}
            </Text>
          </PhoneLabel>
        ) : (
          <NumberInput
            label={label(t('checkout.columns.discount'))}
            aria-label={t('checkout.columns.discount')}
            value={fromCentsInput(lineDiscount(line, discount) || null)}
            onChange={(value) => onChange({ discountCents: centsOf(value) ?? 0 })}
            size="xs"
            styles={{ input: { textAlign: 'right' } }}
            {...amountProps}
          />
        )}
      </Grid.Col>
      <Grid.Col span={{ base: 8, sm: 3 }} ta={{ sm: 'right' }}>
        <PhoneLabel text={t('checkout.columns.price')}>
          <Text fw={700} size="sm">
            {covered
              ? t('checkout.karnet.fromKarnet')
              : formatMoney(fromCents(linePrice(line, discount)))}
          </Text>
        </PhoneLabel>
      </Grid.Col>
      <Grid.Col span={{ base: 8, sm: 2 }} visibleFrom={plain && !onRemove ? 'sm' : undefined}>
        <Group gap={4} wrap="nowrap" mih={{ base: 30, sm: 0 }}>
          {!plain && (
            <Checkbox
              label={label(t('checkout.columns.free'))}
              aria-label={t('checkout.columns.free')}
              checked={line.free}
              onChange={(event) => onChange({ free: event.currentTarget.checked })}
            />
          )}
          {onRemove && (
            <ActionIcon
              variant="subtle"
              color="red"
              aria-label={t('checkout.removeLine')}
              onClick={onRemove}
            >
              <IconTrash size={16} />
            </ActionIcon>
          )}
        </Group>
      </Grid.Col>
      {cover && (
        <Grid.Col span={COLUMNS}>
          <PackageCoverStrip cover={cover} onToggle={(usePackage) => onChange({ usePackage })} />
        </Grid.Col>
      )}
    </Grid>
  )
}

/** A value with the label its column header gives it on a wide screen. */
function PhoneLabel({ text, children }: { text: string; children: ReactNode }) {
  return (
    <>
      <Text size="xs" c="dimmed" hiddenFrom="sm">
        {text}
      </Text>
      <Group mih={{ base: 30, sm: 0 }} justify="flex-start" display={{ base: 'flex', sm: 'block' }}>
        {children}
      </Group>
    </>
  )
}

function Header({ span, right, children }: { span: number; right?: boolean; children: ReactNode }) {
  return (
    <Grid.Col span={span} ta={right ? 'right' : undefined}>
      <Text size="xs" c="dimmed">
        {children}
      </Text>
    </Grid.Col>
  )
}

const amountProps = {
  min: 0,
  decimalScale: 2,
  decimalSeparator: ',',
  thousandSeparator: ' ',
  hideControls: true,
} as const

function fromCentsInput(cents: number | null): number | string {
  return cents === null ? '' : cents / 100
}

/** The methods for the rest of the total; a voucher pays only the first part. */
function secondMethods(first: SaleMethodEnum): SaleMethodEnum[] {
  return CHECKOUT_METHODS.filter((method) => method !== first && method !== 'voucher')
}

/** The API's 400 answer split into errors and warnings that can be accepted. */
function saleProblems(problem: unknown): { errors: string[]; warnings: string[] } {
  const result = { errors: [] as string[], warnings: [] as string[] }
  if (!(problem instanceof ApiError) || typeof problem.data !== 'object' || !problem.data) {
    return result
  }
  for (const [key, value] of Object.entries(problem.data)) {
    const messages = (Array.isArray(value) ? value : [value]).filter(
      (message): message is string => typeof message === 'string',
    )
    if (key === 'warnings') result.warnings.push(...messages)
    else result.errors.push(...messages)
  }
  return result
}

type VoucherFieldProps = {
  code: string
  onCode: (code: string) => void
  voucher: VoucherInfo | null
  notFound: boolean
  capCents: number
  /** The sale's client: her vouchers are listed first. */
  client: number | null
}

const VOUCHER_ROWS = 6

/** The voucher that pays (mockup "Rozliczenie"): picked from the active ones by name, or by a
 * typed code for paper vouchers (FIX-4); then what it is worth here. */
function VoucherField({ code, onCode, voucher, notFound, capCents, client }: VoucherFieldProps) {
  const { t } = useTranslation()
  const [search] = useDebouncedValue(code.trim(), 250)
  const list = useVouchersList(
    { status: 'active', ...(client ? { client } : {}), ...(search ? { q: search } : {}) },
    { query: { enabled: voucher === null, placeholderData: keepPreviousData } },
  )
  const rows = (list.data ?? []).slice(0, VOUCHER_ROWS)
  const what = (item: VoucherInfo) =>
    item.kind === 'amount'
      ? t('checkout.voucherAmount', {
          value: formatMoney(item.value),
          balance: formatMoney(item.balance),
        })
      : t('checkout.voucherService', { service: item.service_name ?? '' })
  return (
    <Paper withBorder p="sm" radius="md" bg="gray.0">
      {voucher === null && (
        <Stack gap={6} mb="xs">
          <TextInput
            aria-label={t('checkout.voucherSearch')}
            placeholder={t('checkout.voucherSearch')}
            leftSection={<IconSearch size={16} />}
            value={code}
            onChange={(event) => onCode(event.currentTarget.value)}
            data-autofocus
          />
          {list.isSuccess && rows.length === 0 && !notFound && (
            <Text size="sm" c="dimmed">
              {t('checkout.voucherNone')}
            </Text>
          )}
          {rows.length > 0 && (
            <Stack gap={2} role="list" aria-label={t('checkout.voucherPick')}>
              {rows.map((row) => (
                <UnstyledButton
                  key={row.id}
                  role="listitem"
                  onClick={() => onCode(row.code)}
                  px="xs"
                  py={6}
                  style={{ borderRadius: 6, background: 'var(--mantine-color-body)' }}
                >
                  <Group justify="space-between" wrap="nowrap" gap="sm">
                    <Stack gap={0} style={{ minWidth: 0 }}>
                      <Group gap={6} wrap="nowrap">
                        <Text size="sm" fw={600} truncate>
                          {row.recipient_name || formatCode(row.code)}
                        </Text>
                        {client !== null && (row.buyer === client || row.recipient === client) && (
                          <Badge size="xs" variant="light">
                            {t('checkout.voucherTheirs')}
                          </Badge>
                        )}
                      </Group>
                      <Text size="xs" c="dimmed" truncate>
                        {[
                          row.buyer_name ? t('checkout.voucherBy', { name: row.buyer_name }) : '',
                          what(row),
                          t('checkout.voucherValidUntil', { date: formatDay(row.valid_until) }),
                        ]
                          .filter(Boolean)
                          .join(' · ')}
                      </Text>
                    </Stack>
                    <Text size="sm" fw={700} style={{ letterSpacing: 1, flex: 'none' }}>
                      {formatCode(row.code)}
                    </Text>
                  </Group>
                </UnstyledButton>
              ))}
            </Stack>
          )}
        </Stack>
      )}
      <Group gap="sm" align="center" wrap="wrap">
        {voucher && (
          <Button size="xs" variant="default" onClick={() => onCode('')}>
            {t('checkout.voucherChange')}
          </Button>
        )}
        {voucher && (
          <Text size="sm">
            {formatCode(voucher.code)} · {what(voucher)} ·{' '}
            {t('checkout.voucherValidUntil', { date: formatDay(voucher.valid_until) })}
          </Text>
        )}
        {voucher && voucher.status !== 'active' && (
          <Text size="sm" c="red">
            {t(`checkout.voucherStatus.${voucher.status}`)}
          </Text>
        )}
        {voucher && voucher.status === 'active' && capCents === 0 && (
          <Text size="sm" c="red">
            {t('checkout.voucherNoMatch')}
          </Text>
        )}
        {notFound && rows.length === 0 && (
          <Text size="sm" c="red">
            {t('checkout.voucherNotFound')}
          </Text>
        )}
      </Group>
    </Paper>
  )
}
