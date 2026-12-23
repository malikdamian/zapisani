import { Button, Checkbox, Group, Loader, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { BookingItem, FittingPackage } from '../../api/generated/model'
import { noShowOffers } from '../packages/outlook'

type Props = {
  items: readonly BookingItem[]
  /** Her karnety valid on the day of the visit; undefined while they load. */
  packages: readonly FittingPackage[] | undefined
  loading: boolean
  /** With the services for which a treatment is taken off. */
  onConfirm: (items: number[]) => void
  onCancel: () => void
}

/** "Nie przyszła" for a client with a karnet (PKG-5): it takes nothing unless someone ticks it. */
export function NoShowForm({ items, packages, loading, onConfirm, onCancel }: Props) {
  const { t } = useTranslation()
  const [chosen, setChosen] = useState<readonly number[]>([])
  const offers = noShowOffers(items, packages ?? [], chosen)
  return (
    <Stack
      gap="xs"
      p="sm"
      style={{ border: '1px solid var(--mantine-color-red-3)', borderRadius: 8 }}
    >
      <Text size="sm" fw={600} c="red.8">
        {t('visitPanel.noShow.title')}
      </Text>
      {!packages && <Loader size="sm" />}
      {offers.map((offer) => (
        <Checkbox
          key={offer.item}
          label={
            offers.length > 1
              ? t('visitPanel.noShow.takeFor', { service: offer.service })
              : t('visitPanel.noShow.take')
          }
          description={t('visitPanel.noShow.after', {
            name: offer.name,
            left: t('packages.left', { left: offer.left, count: offer.treatments }),
          })}
          checked={chosen.includes(offer.item)}
          onChange={(event) =>
            setChosen(
              event.currentTarget.checked
                ? [...chosen, offer.item]
                : chosen.filter((item) => item !== offer.item),
            )
          }
        />
      ))}
      <Group gap="xs">
        <Button
          size="xs"
          color="red"
          disabled={!packages}
          loading={loading}
          onClick={() =>
            onConfirm(offers.map((offer) => offer.item).filter((item) => chosen.includes(item)))
          }
        >
          {t('visitPanel.actions.noShow')}
        </Button>
        <Button size="xs" variant="default" onClick={onCancel}>
          {t('visitPanel.cancelBack')}
        </Button>
      </Group>
    </Stack>
  )
}
