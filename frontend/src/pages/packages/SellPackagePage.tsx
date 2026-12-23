import {
  Alert,
  Anchor,
  Box,
  Button,
  Group,
  Loader,
  NumberInput,
  Paper,
  Radio,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconChevronLeft } from '@tabler/icons-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { apiErrorMessages } from '../../api/client'
import { useClientsRetrieve } from '../../api/generated/clients/clients'
import type { PackageOffer, PaymentMethodEnum } from '../../api/generated/model'
import { usePackageOffersList } from '../../api/generated/package-offers/package-offers'
import { useSalesCreate } from '../../api/generated/sales/sales'
import { useStaffMembersList } from '../../api/generated/staff/staff'
import { useCurrentUser } from '../../auth/useMe'
import { formatPrice } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { staffName } from '../calendar/calendar'
import { centsOf } from '../sales/checkout'
import { ClientPicker, type PickedClient } from '../sales/ClientPicker'
import { servicesTabs } from '../services/tabs'
import { vouchersTabs } from '../vouchers/tabs'
import { defaultValidUntil, todayInApp } from '../vouchers/vouchers'
import { MAX_TREATMENTS, termsProblem, treatmentCents } from './packages'
import { PaymentMethodChips } from './PaymentMethodChips'
import { useRefreshPackages } from './queries'

/** Sprzedaj karnet (PKG-3, mockup "SprzedajKarnet"): a sale with one new karnet. */
export function SellPackagePage() {
  const { t } = useTranslation()
  const offers = usePackageOffersList()
  // From the client card, with the client filled in.
  const [params] = useSearchParams()
  const clientId = Number(params.get('client')) || 0
  const client = useClientsRetrieve(clientId, { query: { enabled: clientId > 0 } })

  return (
    <Stack>
      <div>
        <Anchor component={Link} to={vouchersTabs.packages.path} size="sm">
          <Group gap={4} component="span">
            <IconChevronLeft size={14} />
            {t('vouchers.tabs.packages')}
          </Group>
        </Anchor>
        <Title order={2} size="h3">
          {t('packages.sell.title')}
        </Title>
      </div>
      {offers.isPending || (clientId > 0 && client.isPending) ? (
        <Loader />
      ) : offers.isError ? (
        <Alert color="red">{t('packages.sell.loadFailed')}</Alert>
      ) : (
        <SellForm
          offers={offers.data.filter((offer) => !offer.is_archived)}
          buyer={client.data ?? null}
        />
      )}
    </Stack>
  )
}

function SellForm({ offers, buyer }: { offers: PackageOffer[]; buyer: PickedClient | null }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const navigate = useNavigate()
  const refresh = useRefreshPackages()
  const staff = useStaffMembersList()
  const create = useSalesCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [client, setClient] = useState<PickedClient | null>(buyer)
  const [offer, setOffer] = useState<PackageOffer | null>(null)
  const [treatments, setTreatments] = useState<number | null>(null)
  const [price, setPrice] = useState<number | null>(null)
  const [validUntil, setValidUntil] = useState<string | null>(null)
  const [instalments, setInstalments] = useState(false)
  const [first, setFirst] = useState<number | null>(null)
  const [method, setMethod] = useState<PaymentMethodEnum>('card')
  const [receivedBy, setReceivedBy] = useState<number | null>(me.staff_member)
  const [error, setError] = useState<string>()

  const choose = (id: string) => {
    const chosen = offers.find((entry) => String(entry.id) === id)
    if (!chosen) return
    setOffer(chosen)
    setTreatments(chosen.treatments)
    setPrice(toCents(chosen.price))
    setValidUntil(defaultValidUntil(todayInApp(), chosen.validity_months ?? 18))
    setFirst(Math.round(toCents(chosen.price) / 2))
  }
  const terms = { treatments, priceCents: price, firstCents: first, instalments }
  const problem = offer && termsProblem(terms)
  const now = instalments ? first : price
  const unit = treatmentCents(price, treatments)
  const rest = !problem && price && now ? price - now : 0
  const ready = Boolean(client && offer && !problem && validUntil && now)

  const sell = () => {
    if (!client || !offer || !treatments || !price || !now || !validUntil) return
    setError(undefined)
    create.mutate(
      {
        data: {
          client: client.id,
          received_by: receivedBy,
          items: [
            {
              kind: 'package',
              package_offer: offer.id,
              treatments,
              package_price: fromCents(price),
              list_price: fromCents(now),
              valid_until: validUntil,
            },
          ],
          payments: [{ method, amount: fromCents(now) }],
        },
      },
      {
        onSuccess: (sale) => {
          notifications.show({
            color: 'green',
            message: t('packages.sell.sold', { name: offer.name }),
          })
          void refresh()
          const [sold] = sale.items
          void navigate(`${vouchersTabs.packages.path}?id=${sold.package}`)
        },
        onError: (failure) => {
          const messages = apiErrorMessages(failure)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  if (offers.length === 0) {
    return (
      <Paper withBorder p="xl">
        <Text c="dimmed">{t('packages.sell.noOffers')}</Text>
        {me.permissions.includes('manage_services') && (
          <Anchor component={Link} to={servicesTabs.packages.path}>
            {t('packages.sell.addOffer')}
          </Anchor>
        )}
      </Paper>
    )
  }

  return (
    <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg" style={{ alignItems: 'start' }}>
      <Stack gap="lg">
        <ClientPicker label={t('packages.columns.client')} value={client} onChange={setClient} />
        <Radio.Group
          label={t('packages.sell.offer')}
          value={offer ? String(offer.id) : null}
          onChange={choose}
        >
          <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs" mt={6}>
            {offers.map((entry) => {
              const chosen = entry.id === offer?.id
              return (
                <Radio.Card
                  key={entry.id}
                  value={String(entry.id)}
                  p="sm"
                  radius="md"
                  bg={chosen ? 'brand.0' : 'white'}
                  style={chosen ? { borderColor: 'var(--mantine-color-brand-filled)' } : undefined}
                >
                  <Text fw={600} size="sm">
                    {entry.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {[
                      t('packages.treatments', { count: entry.treatments }),
                      formatPrice(entry.price),
                      t('packages.validFor', { count: entry.validity_months ?? 18 }),
                    ].join(' · ')}
                  </Text>
                </Radio.Card>
              )
            })}
          </SimpleGrid>
        </Radio.Group>
        {offer && (
          <>
            <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="sm">
              <NumberInput
                label={t('packages.sell.treatments')}
                value={treatments ?? ''}
                onChange={(value) => setTreatments(value === '' ? null : Number(value))}
                min={1}
                max={MAX_TREATMENTS}
                allowDecimal={false}
              />
              <NumberInput
                label={t('packages.sell.price')}
                value={price === null ? '' : price / 100}
                onChange={(value) => setPrice(centsOf(value))}
                min={0}
                decimalScale={2}
                decimalSeparator=","
                rightSection="zł"
                hideControls
              />
              <DatePickerInput
                label={t('packages.columns.validUntil')}
                valueFormat="DD.MM.YYYY"
                minDate={todayInApp()}
                value={validUntil}
                onChange={setValidUntil}
              />
            </SimpleGrid>
            <Stack gap={6}>
              <Text size="sm" fw={500}>
                {t('packages.sell.paysNow')}
              </Text>
              <Group gap="sm">
                <SegmentedControl
                  value={instalments ? 'first' : 'whole'}
                  onChange={(value) => setInstalments(value === 'first')}
                  data={[
                    { value: 'whole', label: t('packages.sell.whole') },
                    { value: 'first', label: t('packages.sell.first') },
                  ]}
                />
                {instalments && (
                  <NumberInput
                    aria-label={t('packages.sell.firstAmount')}
                    placeholder={t('packages.sell.firstAmount')}
                    value={first === null ? '' : first / 100}
                    onChange={(value) => setFirst(centsOf(value))}
                    min={0}
                    decimalScale={2}
                    decimalSeparator=","
                    rightSection="zł"
                    hideControls
                    w={150}
                    data-autofocus
                  />
                )}
              </Group>
            </Stack>
            <PaymentMethodChips value={method} onChange={setMethod} />
            <Select
              label={t('checkout.receivedBy')}
              data={(staff.data ?? [])
                .filter((person) => person.is_active)
                .map((person) => ({ value: String(person.id), label: staffName(person) }))}
              value={receivedBy === null ? null : String(receivedBy)}
              onChange={(value) => setReceivedBy(value ? Number(value) : null)}
              clearable
            />
          </>
        )}
      </Stack>
      {offer && (
        <Paper withBorder p="md" radius="md" maw={{ md: 420 }}>
          <Stack gap="sm">
            <Text fw={700}>
              {treatments
                ? t('packages.nameWithCount', {
                    name: offer.name,
                    treatments: t('packages.treatments', { count: treatments }),
                  })
                : offer.name}
            </Text>
            <Line label={t('packages.details.oneTreatment')}>
              {unit ? formatPrice(fromCents(unit)) : '–'}
            </Line>
            <Line label={t('packages.sell.price')}>
              {price ? formatPrice(fromCents(price)) : '–'}
            </Line>
            {rest > 0 && (
              <Box c="orange.9" fw={600}>
                <Line label={t('packages.sell.rest')}>{formatPrice(fromCents(rest))}</Line>
              </Box>
            )}
            <Box fz="xl" fw={700}>
              <Line label={t('packages.sell.now')}>{now ? formatPrice(fromCents(now)) : '–'}</Line>
            </Box>
            {(error || problem) && (
              <Alert color="red" role="alert">
                {error ?? (problem && t(`packages.sell.problems.${problem}`))}
              </Alert>
            )}
            {!client && (
              <Text size="sm" c="dimmed">
                {t('packages.sell.chooseClient')}
              </Text>
            )}
            <Button size="md" onClick={sell} disabled={!ready} loading={create.isPending}>
              {t('packages.sell.title')}
            </Button>
            <Text size="xs" c="dimmed">
              {t('packages.sell.commissionHint')}
            </Text>
          </Stack>
        </Paper>
      )}
    </SimpleGrid>
  )
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Group justify="space-between" wrap="nowrap">
      <span>{label}</span>
      <span>{children}</span>
    </Group>
  )
}
