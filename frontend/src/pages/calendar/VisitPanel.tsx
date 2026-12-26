import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  CloseButton,
  Group,
  Menu,
  Paper,
  Radio,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconCash,
  IconHistory,
  IconPlus,
  IconRepeat,
  IconWorld,
} from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import {
  useBookingsHistoryList,
  useBookingsStatusCreate,
} from '../../api/generated/bookings/bookings'
import type {
  Booking,
  BookingSale,
  BookingStatusEnum,
  CancelReasonEnum,
} from '../../api/generated/model'
import { usePackagesFittingList } from '../../api/generated/packages/packages'
import { useSalesVoidCreate } from '../../api/generated/sales/sales'
import { useServicesAddOnsList, useServicesList } from '../../api/generated/services/services'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useStationsUnitsList } from '../../api/generated/stations/stations'
import { readsClients, seesVisitDetails } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { HistoryDrawer } from '../../components/HistoryDrawer'
import { MoreButton } from '../../components/MoreButton'
import {
  APP_TIME_ZONE,
  formatMoney,
  formatPhone,
  formatPrice,
  formatTimeRange,
} from '../../lib/format'
import { ClientLink } from '../clients/ClientLink'
import { clientName } from '../clients/clients'
import { PackageHint } from '../packages/PackageHint'
import { noShowOffers } from '../packages/outlook'
import { CheckoutModal } from '../sales/CheckoutModal'
import { offeredAddOns, rowAddOns } from './addOns'
import { isActive, staffName, statusColor, visitItems, visitPrice } from './calendar'
import { BookAgainDialog } from './BookAgain'
import { VisitForms } from './forms/VisitForms'
import { ItemPrice } from './ItemPrice'
import { NoShowForm } from './NoShowForm'
import { DuplicateLink } from './online/DuplicateLink'
import { useSeenWhenOpened } from './online/useOnlineNews'
import { PreviousTreatments } from './PreviousTreatments'
import { PromotionConsent } from './PromotionConsent'
import { readsVisits } from './refresh'
import { VisitTreatment } from './treatment/VisitTreatment'
import { canBook } from './visitForm'
import { VisitCareSection } from './VisitCareSection'
import { VisitMessages } from './VisitMessages'
import type { VisitDraft } from './VisitModal'
import { draftAfterCancelling, type FreedTime, freedTimes } from './waitlist/freed'
import { FreedMatches } from './waitlist/FreedMatches'
import type { WaitlistDraft } from './waitlist/waitlist'
import { WaitlistModal } from './waitlist/WaitlistModal'
import {
  ACTION_STATUS,
  actionLayout,
  CANCEL_REASONS,
  cancelStatus,
  mayChange,
  mayChangePrice,
  type VisitAction,
  visitStart,
  visitWhen,
} from './visitActions'

type Props = {
  booking: Booking
  onClose: () => void
  onEdit: (booking: Booking) => void
  /** "Przenieś": the visit's form with its free times (UXR-3). */
  onMove: (booking: Booking) => void
  /** "Umów ponownie" (CAL-11): a new visit like this one on the chosen day (YYYY-MM-DD). */
  onAgain?: (booking: Booking, day: string) => void
  /** The time the visit left when it was moved (WL-3). */
  freed?: readonly FreedTime[]
  /** "Umów" for a client from the waitlist. */
  onBook: (draft: VisitDraft) => void
}

/** The visit panel (CAL-4): details, status changes and history (mockup "Kalendarz"). */
export function VisitPanel({
  booking,
  onClose,
  onEdit,
  onMove,
  onAgain,
  freed = [],
  onBook,
}: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const staff = useStaffMembersList()
  const details = seesVisitDetails(me)
  useSeenWhenOpened(booking)
  const services = useServicesList({ query: { enabled: details } })
  const units = useStationsUnitsList({ query: { enabled: details } })
  const [cancelling, setCancelling] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [missing, setMissing] = useState(false)
  const [checkoutOpened, setCheckoutOpened] = useState(false)
  const [againOpened, setAgainOpened] = useState(false)
  const [waitlist, setWaitlist] = useState<WaitlistDraft | null>(null)
  const [correcting, setCorrecting] = useState(false)
  const [voidReason, setVoidReason] = useState('')
  const [reason, setReason] = useState<CancelReasonEnum | null>(null)
  const [note, setNote] = useState('')
  // "Powiadom klientkę": ticked by default when the salon cancels (DECISIONS.md).
  const [notify, setNotify] = useState(true)
  const [error, setError] = useState<string>()
  const [historyOpened, historyState] = useDisclosure()
  const history = useBookingsHistoryList(booking.id, { query: { enabled: historyOpened } })
  const status = useBookingsStatusCreate({ mutation: { meta: { errorHandledInline: true } } })
  const voidSale = useSalesVoidCreate({ mutation: { meta: { errorHandledInline: true } } })
  const client = booking.client_info
  const items = visitItems(booking)
  const total = visitPrice(booking)
  const mayAgain = Boolean(onAgain) && canBook(me)
  const layout = actionLayout(booking, me, mayAgain)
  const againInMenu = mayAgain && layout.primary !== 'again'
  const pricing = mayChangePrice(booking, me)
  // Without the status badge a visit that does not take place is crossed out, as on its tile.
  const crossed = details || isActive(booking.status) ? undefined : 'line-through'
  const hasMenu = details || layout.menu.length > 0 || againInMenu
  const open = booking.status === 'scheduled' || booking.status === 'confirmed'
  const addOns = useServicesAddOnsList({ query: { enabled: details } })
  const mayAddMore =
    open &&
    mayChange(booking, me) &&
    items.some((item) =>
      offeredAddOns({ ...item, minutes: null, addOns: rowAddOns(item) }, addOns.data ?? []).some(
        (addOn) => !addOn.ticked,
      ),
    )

  // The salon cancels when it cannot work then, so nobody is offered that time.
  const freedNow = booking.status === 'cancelled_client' ? freedTimes(booking) : freed
  const cancelled = booking.status === 'cancelled_client' || booking.status === 'cancelled_salon'

  const start = visitStart(booking)
  const karnety = usePackagesFittingList(
    { client: client.id, date: dayjs(start).tz(APP_TIME_ZONE).format('YYYY-MM-DD') },
    {
      query: {
        enabled: me.permissions.includes('close_visits') && start !== null && !booking.sale,
        meta: { errorHandledInline: true },
      },
    },
  )

  const busy = cancelling || deleting || correcting || missing

  const refresh = () => queryClient.invalidateQueries({ predicate: readsVisits })
  const change = (
    next: BookingStatusEnum,
    cancelReason: CancelReasonEnum | '' = '',
    packageItems: number[] = [],
  ) => {
    setError(undefined)
    status.mutate(
      {
        id: booking.id,
        data: {
          version: booking.version,
          status: next,
          cancel_reason: cancelReason,
          cancel_note: cancelReason ? note : '',
          notify_client: next === 'cancelled_salon' && notify,
          package_items: packageItems,
        },
      },
      {
        onSuccess: (saved) => {
          setCancelling(false)
          setDeleting(false)
          setMissing(false)
          setReason(null)
          setNote('')
          notifications.show({
            color: 'green',
            message: [
              t('visitPanel.changed', { status: t(`visitStatus.${next}`) }),
              ...(saved.no_show_packages.length ? [t('visitPanel.noShow.taken')] : []),
              ...(booking.no_show_packages.length ? [t('visitPanel.noShow.givenBack')] : []),
            ].join(' '),
          })
          void refresh()
          if (next === 'deleted') onClose()
        },
        onError: (problem) => {
          if (problem instanceof ApiError && problem.status === 409) {
            setError(t('visitPanel.changedMeanwhile'))
            void refresh()
            return
          }
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
          void refresh()
        },
      },
    )
  }
  const mayTakeOff = karnety.isLoading || noShowOffers(items, karnety.data ?? [], []).length > 0
  const run = (action: VisitAction) => {
    if (action === 'edit') onEdit(booking)
    else if (action === 'move') onMove(booking)
    else if (action === 'cancel') setCancelling(true)
    else if (action === 'delete') setDeleting(true)
    else if (action === 'noShow' && mayTakeOff) setMissing(true)
    else if (action === 'checkout') setCheckoutOpened(true)
    else if (action === 'correctSale') setCorrecting(true)
    else change(ACTION_STATUS[action])
  }
  /** Voids the sale and opens the checkout again, so the visit is closed anew. */
  const correct = (sale: BookingSale) => {
    setError(undefined)
    voidSale.mutate(
      { id: sale.id, data: { reason: voidReason.trim() } },
      {
        onSuccess: () => {
          setCorrecting(false)
          setVoidReason('')
          void refresh()
          setCheckoutOpened(true)
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  const buttons = layout.buttons.map((action) => (
    <Button
      key={action}
      variant="default"
      c={action === 'cancel' ? 'red.8' : undefined}
      loading={status.isPending && status.variables?.data.status === statusOf(action)}
      onClick={() => run(action)}
    >
      {t(`visitPanel.actions.${action}`)}
    </Button>
  ))

  const statusLabel = booking.cancel_reason
    ? t(`visitPanel.cancelled.${booking.cancel_reason}`)
    : t(`visitStatus.${booking.status}`)

  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={2}>
          <Text size="sm" c="dimmed">
            {visitWhen(booking)}
          </Text>
          <ClientLink data-touch id={client.id} fw={700} size="lg" td={crossed}>
            {clientName(client)}
          </ClientLink>
          {client.phone && (
            <Anchor href={`tel:${client.phone}`} size="sm">
              {formatPhone(client.phone)}
            </Anchor>
          )}
          {details && booking.source === 'online' && (
            <Group gap={4} wrap="nowrap">
              <IconWorld size={14} color="var(--mantine-color-indigo-8)" aria-hidden />
              <Text size="sm">{t('onlineNews.booked')}</Text>
            </Group>
          )}
          <DuplicateLink booking={booking} />
        </Stack>
        <CloseButton aria-label={t('common.close')} onClick={onClose} />
      </Group>

      {client.alert && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
          <Text size="sm">
            <strong>{t('visit.alert')}</strong> {client.alert}
          </Text>
        </Alert>
      )}

      {booking.form_state && <VisitForms booking={booking} />}

      {me.permissions.includes('treatment_records') && <VisitTreatment booking={booking} />}

      <Stack gap={8} pt={8} style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}>
        {items.map((item, index) => {
          const person = staff.data?.find((entry) => entry.id === item.staff_member)
          const station = units.data?.find((entry) => entry.id === item.resource)
          const service = services.data?.find((entry) => entry.id === item.service)
          return (
            <Group key={item.id} gap={8} wrap="nowrap" align="stretch">
              <div
                style={{
                  width: 4,
                  flex: 'none',
                  borderRadius: 2,
                  background: person?.color ?? 'var(--mantine-color-gray-3)',
                }}
              />
              <Stack gap={4} style={{ flex: 1, minWidth: 0 }}>
                <Group gap={8} wrap="nowrap" justify="space-between" align="flex-start">
                  <Stack gap={0} style={{ minWidth: 0 }}>
                    <Text size="sm" fw={600} td={crossed}>
                      {item.service_name}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {[
                        formatTimeRange(item.starts_at, item.ends_at),
                        person ? staffName(person) : '',
                        station?.name ?? '',
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </Text>
                    {open &&
                      items.findIndex((other) => other.service === item.service) === index && (
                        <PackageHint
                          client={client.id}
                          day={dayjs(item.starts_at).tz(APP_TIME_ZONE).format('YYYY-MM-DD')}
                          service={item.service}
                        />
                      )}
                  </Stack>
                  <ItemPrice booking={booking} item={item} service={service} editable={pricing} />
                </Group>
                {item.add_ons.map((addOn) => (
                  <Group key={addOn.id} gap={8} wrap="nowrap" justify="space-between">
                    <Text size="sm" td={crossed}>
                      + {addOn.name}
                    </Text>
                    <ItemPrice
                      booking={booking}
                      item={item}
                      service={service}
                      addOn={addOn}
                      editable={pricing}
                    />
                  </Group>
                ))}
              </Stack>
            </Group>
          )
        })}
      </Stack>
      {mayAddMore && (
        <Button
          variant="default"
          leftSection={<IconPlus size={16} />}
          style={{ alignSelf: 'flex-start' }}
          onClick={() => onEdit(booking)}
        >
          {t('visitAddOns.add')}
        </Button>
      )}
      {details && (items.length > 1 || items.some((item) => item.add_ons.length > 0)) && (
        <Group
          justify="space-between"
          pt={8}
          style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}
        >
          <Text size="sm" fw={700}>
            {t('visitPanel.total')}
          </Text>
          <Text size="sm" fw={700}>
            {formatPrice(total.price, total.priceMax)}
          </Text>
        </Group>
      )}
      {details && (
        <Detail label={t('visitPanel.status')}>
          <Badge color={statusColor(booking.status)} variant="light">
            {statusLabel}
          </Badge>
        </Detail>
      )}
      {booking.note && (
        <Detail label={t(booking.source === 'online' ? 'onlineNews.note' : 'visitPanel.note')}>
          {booking.note}
        </Detail>
      )}
      {booking.cancel_note && (
        <Detail label={t('visitPanel.cancelNote')}>{booking.cancel_note}</Detail>
      )}
      {/* Whoever opens the client card reads them there. */}
      {details && !readsClients(me) && <PreviousTreatments booking={booking.id} />}

      {booking.sale && <SaleSummary sale={booking.sale} />}
      {booking.no_show_packages.length > 0 && (
        <Detail label={t('visitPanel.noShow.takenFrom')}>
          {booking.no_show_packages.map(({ name, left, treatments }, index) => (
            <div key={index}>
              {t('visitPanel.noShow.now', {
                name,
                left: t('packages.left', { left, count: treatments }),
              })}
            </div>
          ))}
        </Detail>
      )}
      <PromotionConsent booking={booking} />

      {canBook(me) &&
        booking.status !== 'cancelled_salon' &&
        freedNow.map((time) => (
          <FreedMatches
            key={`${time.person}-${time.start}`}
            time={time}
            moved={!cancelled}
            onBook={onBook}
          />
        ))}

      {!busy && layout.primary && (
        // The next step is one large button (FIX-2).
        <Button
          size="md"
          fullWidth
          leftSection={
            layout.primary === 'checkout' ? (
              <IconCash size={18} />
            ) : layout.primary === 'again' ? (
              <IconRepeat size={18} />
            ) : undefined
          }
          loading={status.isPending && status.variables?.data.status === statusOf(layout.primary)}
          onClick={() => {
            if (layout.primary === 'again') setAgainOpened(true)
            else if (layout.primary) run(layout.primary)
          }}
        >
          {layout.primary === 'again'
            ? t('again.button')
            : t(`visitPanel.actions.${layout.primary}`)}
        </Button>
      )}
      {!busy && open && buttons.length > 0 && (
        <SimpleGrid cols={2} spacing="xs" verticalSpacing="xs">
          {buttons}
        </SimpleGrid>
      )}
      {!busy && (
        <Group gap="xs" justify={open ? 'flex-end' : undefined}>
          {!open && buttons}
          {cancelled && canBook(me) && (
            <Button
              variant="default"
              onClick={() => setWaitlist(draftAfterCancelling(booking, services.data ?? []))}
            >
              {t('waitlist.fromVisit')}
            </Button>
          )}
          {hasMenu && (
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <MoreButton label={t('visitPanel.more', { name: clientName(client) })} />
              </Menu.Target>
              <Menu.Dropdown>
                {layout.menu.map((action) => (
                  <Menu.Item
                    key={action}
                    color={action === 'delete' ? 'red' : undefined}
                    onClick={() => run(action)}
                  >
                    {t(`visitPanel.actions.${action}`)}
                  </Menu.Item>
                ))}
                {againInMenu && (
                  <Menu.Item
                    leftSection={<IconRepeat size={16} />}
                    onClick={() => setAgainOpened(true)}
                  >
                    {t('again.button')}
                  </Menu.Item>
                )}
                {details && (layout.menu.length > 0 || againInMenu) && <Menu.Divider />}
                {details && (
                  <Menu.Item leftSection={<IconHistory size={16} />} onClick={historyState.open}>
                    {t('history.title')}
                  </Menu.Item>
                )}
              </Menu.Dropdown>
            </Menu>
          )}
        </Group>
      )}

      {cancelling && (
        <Stack
          gap="xs"
          p="sm"
          style={{ border: '1px solid var(--mantine-color-red-3)', borderRadius: 8 }}
        >
          <Text size="sm" fw={600} c="red.8">
            {t('visitPanel.cancelTitle')}
          </Text>
          <Radio.Group value={reason} onChange={(value) => setReason(value as CancelReasonEnum)}>
            <Stack gap={6}>
              {CANCEL_REASONS.map((value) => (
                <Radio key={value} value={value} label={t(`visitPanel.reasons.${value}`)} />
              ))}
            </Stack>
          </Radio.Group>
          <TextInput
            aria-label={t('visitPanel.cancelNote')}
            placeholder={t('visitPanel.cancelNotePlaceholder')}
            value={note}
            onChange={(event) => setNote(event.currentTarget.value)}
          />
          {reason === 'salon' && isAhead(booking) && (
            <Checkbox
              label={t('visitPanel.notifyClient')}
              description={t('visitPanel.notifyClientHint')}
              checked={notify}
              onChange={(event) => setNotify(event.currentTarget.checked)}
            />
          )}
          <Group gap="xs">
            <Button
              size="xs"
              color="red"
              disabled={!reason}
              loading={status.isPending}
              onClick={() => reason && change(cancelStatus(reason), reason)}
            >
              {t('visitPanel.cancelConfirm')}
            </Button>
            <Button size="xs" variant="default" onClick={() => setCancelling(false)}>
              {t('visitPanel.cancelBack')}
            </Button>
          </Group>
        </Stack>
      )}

      {missing && (
        <NoShowForm
          items={items}
          packages={karnety.isLoading ? undefined : (karnety.data ?? [])}
          loading={status.isPending}
          onConfirm={(taken) => change('no_show', '', taken)}
          onCancel={() => setMissing(false)}
        />
      )}

      {deleting && (
        <Alert color="red" variant="light">
          <Stack gap="xs">
            <Text size="sm">{t('visitPanel.deleteQuestion')}</Text>
            <Group gap="xs">
              <Button
                size="xs"
                color="red"
                loading={status.isPending}
                onClick={() => change('deleted')}
              >
                {t('visitPanel.actions.delete')}
              </Button>
              <Button size="xs" variant="default" onClick={() => setDeleting(false)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Alert>
      )}

      {correcting && booking.sale && (
        <Stack
          gap="xs"
          p="sm"
          style={{ border: '1px solid var(--mantine-color-orange-3)', borderRadius: 8 }}
        >
          <Text size="sm" fw={600}>
            {t('visitPanel.correctTitle')}
          </Text>
          <Text size="sm" c="dimmed">
            {t('visitPanel.correctHint')}
          </Text>
          <TextInput
            aria-label={t('visitPanel.correctReason')}
            placeholder={t('visitPanel.correctReason')}
            value={voidReason}
            onChange={(event) => setVoidReason(event.currentTarget.value)}
          />
          <Group gap="xs">
            <Button
              size="xs"
              color="orange"
              disabled={!voidReason.trim()}
              loading={voidSale.isPending}
              onClick={() => correct(booking.sale as BookingSale)}
            >
              {t('visitPanel.correctConfirm')}
            </Button>
            <Button size="xs" variant="default" onClick={() => setCorrecting(false)}>
              {t('common.cancel')}
            </Button>
          </Group>
        </Stack>
      )}

      {error && <Alert color="red">{error}</Alert>}

      {details && <VisitCareSection booking={booking} />}
      {details && <VisitMessages booking={booking} />}
      <WaitlistModal draft={waitlist} onClose={() => setWaitlist(null)} />

      {onAgain && (
        <BookAgainDialog
          booking={againOpened ? booking : null}
          onClose={() => setAgainOpened(false)}
          onPick={(visit, day) => {
            setAgainOpened(false)
            onAgain(visit, day)
          }}
        />
      )}
      <CheckoutModal
        opened={checkoutOpened}
        onClose={() => setCheckoutOpened(false)}
        booking={booking}
      />

      <HistoryDrawer
        opened={historyOpened}
        onClose={historyState.close}
        subject={clientName(client)}
        history={history}
      />
    </Stack>
  )
}

function isAhead(booking: Booking): boolean {
  const start = visitStart(booking)
  return start !== null && start > new Date()
}

function statusOf(action: VisitAction | 'again'): BookingStatusEnum | undefined {
  return action === 'again' ||
    action === 'cancel' ||
    action === 'edit' ||
    action === 'move' ||
    action === 'checkout' ||
    action === 'correctSale'
    ? undefined
    : ACTION_STATUS[action]
}

/** "Rozliczona": the total, how it was paid and who took the money. */
function SaleSummary({ sale }: { sale: BookingSale }) {
  const { t } = useTranslation()
  const methods = sale.payments
    .map((payment) => `${t(`checkout.methods.${payment.method}`)} ${formatMoney(payment.amount)}`)
    .join(' · ')
  const cash = sale.payments.find((payment) => payment.cash_received)
  const karnety = new Map(
    sale.payments.flatMap(({ package: karnet }) => (karnet ? [[karnet.name, karnet]] : [])),
  )
  return (
    <Paper withBorder p="sm" radius="md" bg="green.0">
      <Group justify="space-between" align="baseline">
        <Badge color="green" variant="light">
          {t('visitPanel.closed')}
        </Badge>
        <Text fw={700}>{formatMoney(sale.total)}</Text>
      </Group>
      {methods && (
        <Text size="sm" mt={4}>
          {methods}
        </Text>
      )}
      {[...karnety.values()].map(({ name, left, treatments }) => (
        <Text key={name} size="sm" fw={600} c="brand.8">
          {left === 0
            ? t('checkout.karnet.usedUp', { name })
            : t('packages.hint.leftOf', { name, count: left, treatments })}
        </Text>
      ))}
      {cash?.cash_received && (
        <Text size="xs" c="dimmed">
          {t('sales.cashGiven', {
            received: formatMoney(cash.cash_received),
            change: formatMoney(cash.change ?? '0'),
          })}
        </Text>
      )}
      {sale.received_by_name && (
        <Text size="xs" c="dimmed">
          {t('visitPanel.receivedBy', { name: sale.received_by_name })}
        </Text>
      )}
    </Paper>
  )
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm" component="div">
        {children}
      </Text>
    </div>
  )
}
