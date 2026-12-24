import {
  Alert,
  Button,
  Group,
  Modal,
  MultiSelect,
  NumberInput,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { PackageDetail } from '../../api/generated/model'
import { usePackageOffersList } from '../../api/generated/package-offers/package-offers'
import { usePackagesCreate } from '../../api/generated/packages/packages'
import { useServicesList } from '../../api/generated/services/services'
import { fromCents, toCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { ClientPicker, type PickedClient } from '../sales/ClientPicker'
import { todayInApp } from '../vouchers/vouchers'
import { type EarlierField, earlierProblems, MAX_TREATMENTS, OTHER_KIND } from './packages'
import { useRefreshPackages } from './queries'

type Props = { opened: boolean; onClose: () => void; onAdded: (karnet: PackageDetail) => void }

/** "Dodaj wcześniejszy karnet": one sold before the switch-over, with no sale and no revenue. */
export function EarlierPackageModal({ opened, onClose, onAdded }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 47.99em)')
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t('packages.earlier.title')}
      size="lg"
      fullScreen={isPhone}
    >
      {opened && <EarlierForm onCancel={onClose} onAdded={onAdded} />}
    </Modal>
  )
}

type FormProps = { onCancel: () => void; onAdded: (karnet: PackageDetail) => void }

function EarlierForm({ onCancel, onAdded }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshPackages()
  const offers = usePackageOffersList()
  const services = useServicesList()
  const create = usePackagesCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [client, setClient] = useState<PickedClient | null>(null)
  const [kind, setKind] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const [treatments, setTreatments] = useState<number | null>(null)
  const [used, setUsed] = useState<number | null>(0)
  const [price, setPrice] = useState<number | null>(null)
  const [owed, setOwed] = useState<number | null>(0)
  const [validUntil, setValidUntil] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState<string[]>([])
  // Nothing is wrong yet while the form is being filled in the first time.
  const [tried, setTried] = useState(false)

  const choose = (value: string | null) => {
    setKind(value)
    const offer = offers.data?.find((entry) => String(entry.id) === value)
    if (!offer) return
    setTreatments(offer.treatments)
    setPrice(toCents(offer.price))
  }
  const problems = earlierProblems({
    client,
    kind,
    name,
    services: chosen,
    treatments,
    used,
    priceCents: price,
    owedCents: owed,
    validUntil,
  })
  const error = (field: EarlierField) =>
    tried && problems.includes(field) ? t(`packages.earlier.problems.${field}`) : undefined

  const save = () => {
    setTried(true)
    if (problems.length > 0) return
    if (!client || !validUntil || !treatments || !price || used === null || owed === null) return
    setErrors([])
    create.mutate(
      {
        data: {
          client: client.id,
          ...(kind === OTHER_KIND
            ? { name: name.trim(), services: chosen.map(Number) }
            : { offer: Number(kind) }),
          treatments,
          used,
          price: fromCents(price),
          owed: fromCents(owed),
          valid_until: validUntil,
          note: note.trim(),
        },
      },
      {
        onSuccess: (karnet) => {
          notifications.show({ color: 'green', message: t('packages.earlier.saved') })
          void refresh()
          onAdded(karnet)
        },
        onError: (failure) => {
          const messages = apiErrorMessages(failure)
          const all = [messages.message, ...Object.values(messages.fields)].filter(
            (message): message is string => Boolean(message),
          )
          setErrors(all.length ? all : [t('errors.generic')])
        },
      },
    )
  }

  const money = {
    min: 0,
    decimalScale: 2,
    decimalSeparator: ',',
    rightSection: 'zł',
    hideControls: true,
  } as const
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {t('packages.earlier.intro')}
      </Text>
      <ClientPicker
        label={t('packages.columns.client')}
        value={client}
        onChange={setClient}
        required
        error={error('client')}
      />
      <Select
        label={t('packages.sell.offer')}
        data={[
          ...(offers.data ?? [])
            .filter((offer) => !offer.is_archived)
            .map((offer) => ({ value: String(offer.id), label: offer.name })),
          { value: OTHER_KIND, label: t('packages.earlier.other') },
        ]}
        value={kind}
        onChange={choose}
        withAsterisk
        error={error('kind')}
        allowDeselect={false}
      />
      {kind === OTHER_KIND && (
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          <TextInput
            label={t('packages.offers.name')}
            maxLength={200}
            value={name}
            onChange={(event) => setName(event.currentTarget.value)}
            withAsterisk
            error={error('name')}
          />
          <MultiSelect
            label={t('packages.offers.services')}
            searchable
            data={(services.data ?? [])
              .filter((service) => !service.is_archived)
              .map((service) => ({ value: String(service.id), label: service.name }))}
            value={chosen}
            onChange={setChosen}
            withAsterisk
            error={error('services')}
          />
        </SimpleGrid>
      )}
      <SimpleGrid cols={2} spacing="sm">
        <NumberInput
          label={t('packages.earlier.treatments')}
          value={treatments ?? ''}
          onChange={(value) => setTreatments(value === '' ? null : Number(value))}
          min={1}
          max={MAX_TREATMENTS}
          clampBehavior="none"
          allowDecimal={false}
          withAsterisk
          error={error('treatments')}
        />
        <NumberInput
          label={t('packages.earlier.used')}
          value={used ?? ''}
          onChange={(value) => setUsed(value === '' ? null : Number(value))}
          min={0}
          max={MAX_TREATMENTS}
          clampBehavior="none"
          allowDecimal={false}
          withAsterisk
          error={error('used')}
        />
        <NumberInput
          label={t('packages.sell.price')}
          value={price === null ? '' : price / 100}
          onChange={(value) => setPrice(centsOf(value))}
          withAsterisk
          error={error('price')}
          {...money}
        />
        <NumberInput
          label={t('packages.earlier.owed')}
          value={owed === null ? '' : owed / 100}
          onChange={(value) => setOwed(centsOf(value))}
          withAsterisk
          error={error('owed')}
          {...money}
        />
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
        <DatePickerInput
          label={t('packages.columns.validUntil')}
          valueFormat="DD.MM.YYYY"
          minDate={todayInApp()}
          value={validUntil}
          onChange={setValidUntil}
          withAsterisk
          error={error('validUntil')}
        />
        <TextInput
          label={t('packages.earlier.note')}
          value={note}
          onChange={(event) => setNote(event.currentTarget.value)}
        />
      </SimpleGrid>
      {errors.map((message) => (
        <Alert key={message} color="red">
          {message}
        </Alert>
      ))}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button onClick={save} loading={create.isPending}>
          {t('packages.earlier.save')}
        </Button>
      </Group>
    </Stack>
  )
}
