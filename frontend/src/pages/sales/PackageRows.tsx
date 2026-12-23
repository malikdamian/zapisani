import {
  Alert,
  Button,
  Checkbox,
  Group,
  NumberInput,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
} from '@mantine/core'
import { useTranslation } from 'react-i18next'

import { usePackageOffersList } from '../../api/generated/package-offers/package-offers'
import { formatDay, formatPrice } from '../../lib/format'
import { PackageDots } from '../packages/PackageDots'
import { MAX_TREATMENTS } from '../packages/packages'
import {
  centsOf,
  type CheckoutLine,
  karnetOfOffer,
  type OwnPackage,
  type PackageCover,
} from './checkout'

/** Under a service that a karnet can pay for (mockup "RozliczenieKarnet"). */
export function PackageCoverStrip({
  cover,
  onToggle,
}: {
  cover: PackageCover
  onToggle: (ticked: boolean) => void
}) {
  const { t } = useTranslation()
  const { ticked, name, number, treatments, left, validUntil } = cover
  const after =
    left === 0 ? t('checkout.karnet.lastOne') : t('checkout.karnet.after', { count: left })
  const until = validUntil && t('checkout.karnet.validUntil', { date: formatDay(validUntil) })
  return (
    <Paper withBorder p="xs" bg={ticked ? 'brand.0' : undefined}>
      <Group justify="space-between" gap="xs">
        <Checkbox
          checked={ticked}
          onChange={(event) => onToggle(event.currentTarget.checked)}
          label={
            <Text span size="sm" fw={600}>
              {ticked
                ? t('checkout.karnet.used', { name, number, count: treatments })
                : t('checkout.karnet.offer', { name, count: left + 1, treatments })}
            </Text>
          }
          description={
            ticked
              ? [after, until].filter(Boolean).join(' · ')
              : t('checkout.karnet.paysSeparately')
          }
        />
        <PackageDots treatments={treatments} left={ticked ? left : left + 1} current={ticked} />
      </Group>
    </Paper>
  )
}

/** "Do zapłaty za karnet zostało 300 zł". */
export function OwedPackage({ item, onAdd }: { item: OwnPackage; onAdd: () => void }) {
  const { t } = useTranslation()
  return (
    <Alert color="orange" variant="light" p="sm">
      <Group justify="space-between" gap="sm">
        <Text size="sm" fw={600}>
          {t('checkout.karnet.owed', { name: item.name, amount: formatPrice(item.owed) })}
        </Text>
        <Button size="xs" variant="default" onClick={onAdd}>
          {t('checkout.karnet.addInstalment')}
        </Button>
      </Group>
    </Alert>
  )
}

/** The first column of a karnet being sold, or of an instalment. */
export function KarnetFields({
  line,
  onChange,
}: {
  line: CheckoutLine
  onChange: (changes: Partial<CheckoutLine>) => void
}) {
  const { t } = useTranslation()
  const offers = usePackageOffersList({ query: { enabled: line.karnet?.id === null } })
  const { karnet } = line
  if (!karnet) return null
  if (karnet.id !== null) {
    return (
      <Stack gap={0}>
        <Text fw={600} size="sm">
          {t('checkout.karnet.instalment')}
        </Text>
        <Text size="xs" c="dimmed">
          {t('packages.nameWithCount', {
            name: karnet.name,
            treatments: t('packages.treatments', { count: karnet.treatments ?? 0 }),
          })}
        </Text>
      </Stack>
    )
  }
  const available = (offers.data ?? []).filter((offer) => !offer.is_archived)
  const setTerms = (changes: Partial<typeof karnet>) => ({ karnet: { ...karnet, ...changes } })
  return (
    <Stack gap={4}>
      <Select
        aria-label={t('packages.sell.offer')}
        placeholder={t('packages.sell.offer')}
        data={available.map((offer) => ({ value: String(offer.id), label: offer.name }))}
        nothingFoundMessage={t('packages.sell.noOffers')}
        value={karnet.offer === null ? null : String(karnet.offer)}
        onChange={(value) => {
          const offer = available.find((entry) => String(entry.id) === value)
          if (offer) onChange(karnetOfOffer(offer))
        }}
        searchable
        size="xs"
      />
      {karnet.offer !== null && (
        <SimpleGrid cols={2} spacing={6}>
          <NumberInput
            label={t('packages.sell.treatments')}
            value={karnet.treatments ?? ''}
            onChange={(value) =>
              onChange(setTerms({ treatments: value === '' ? null : Number(value) }))
            }
            min={1}
            max={MAX_TREATMENTS}
            allowDecimal={false}
            hideControls
            size="xs"
          />
          <NumberInput
            label={t('packages.sell.price')}
            value={karnet.dueCents === null ? '' : karnet.dueCents / 100}
            onChange={(value) => {
              const dueCents = centsOf(value)
              onChange({
                ...setTerms({ dueCents }),
                // Paid in full stays paid in full.
                ...(line.listCents === karnet.dueCents ? { listCents: dueCents } : {}),
              })
            }}
            min={0}
            decimalScale={2}
            decimalSeparator=","
            hideControls
            size="xs"
          />
        </SimpleGrid>
      )}
    </Stack>
  )
}
