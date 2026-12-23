import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Modal,
  MultiSelect,
  NumberInput,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type { PackageOffer } from '../../../api/generated/model'
import {
  usePackageOffersCreate,
  usePackageOffersPartialUpdate,
} from '../../../api/generated/package-offers/package-offers'
import { useServicesList } from '../../../api/generated/services/services'
import { StickyFooter } from '../../../components/StickyFooter'
import { formatPrice } from '../../../lib/format'
import { amountInputValue, fromCents, parseAmount, toCents } from '../../../lib/money'
import { MAX_TREATMENTS, treatmentCents } from '../../packages/packages'

const NAME_MAX_LENGTH = 200
const MAX_MONTHS = 120
const DEFAULT_MONTHS = 18

type Props = {
  opened: boolean
  /** Undefined: a new kind. */
  offer: PackageOffer | undefined
  onSaved: () => unknown
  onClose: () => void
}

/** Adding and changing a kind of karnet; karnety already sold keep their terms. */
export function PackageOfferModal({ opened, offer, onSaved, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={offer ? t('packages.offers.editTitle') : t('packages.offers.addTitle')}
      size="lg"
      fullScreen={isPhone}
    >
      <OfferForm key={offer?.id ?? 'new'} offer={offer} onSaved={onSaved} onDone={onClose} />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const whole = (max: number) =>
      z
        .string()
        .refine(
          (value) => Number.isInteger(Number(value)) && Number(value) >= 1 && Number(value) <= max,
          t('packages.offers.numberInvalid', { max }),
        )
    return z.object({
      name: z
        .string()
        .trim()
        .min(1, t('validation.required'))
        .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
      services: z.array(z.string()).min(1, t('packages.offers.servicesRequired')),
      treatments: whole(MAX_TREATMENTS),
      price: z
        .string()
        .refine((value) => Number(parseAmount(value) ?? 0) > 0, t('services.form.priceInvalid')),
      validity_months: whole(MAX_MONTHS),
    })
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

const FIELDS = ['name', 'services', 'treatments', 'price', 'validity_months'] as const

type FormProps = { offer: PackageOffer | undefined; onSaved: () => unknown; onDone: () => void }

function OfferForm({ offer, onSaved, onDone }: FormProps) {
  const { t } = useTranslation()
  const services = useServicesList()
  const form = useForm<FormValues>({
    resolver: zodResolver(useSchema()),
    defaultValues: {
      name: offer?.name ?? '',
      services: offer?.services.map(String) ?? [],
      treatments: offer ? String(offer.treatments) : '',
      price: amountInputValue(offer?.price),
      validity_months: String(offer?.validity_months ?? DEFAULT_MONTHS),
    },
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (saved: PackageOffer) => {
      notifications.show({
        color: 'green',
        message: t('packages.offers.saved', { name: saved.name }),
      })
      void onSaved()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      const known = FIELDS.filter((field) => messages.fields[field])
      known.forEach((field) => form.setError(field, { message: messages.fields[field] }))
      setFormError(messages.message ?? (known.length ? undefined : t('errors.generic')))
    },
  }
  const create = usePackageOffersCreate({ mutation })
  const update = usePackageOffersPartialUpdate({ mutation })
  const { errors } = form.formState
  const [price, treatments] = useWatch({ control: form.control, name: ['price', 'treatments'] })
  const amount = parseAmount(price)
  const unit = treatmentCents(
    amount && toCents(amount) ? toCents(amount) : null,
    Number(treatments),
  )
  // An archived service stays only in the kind that has it.
  const options = (services.data ?? [])
    .filter((service) => !service.is_archived || offer?.services.includes(service.id))
    .map((service) => ({ value: String(service.id), label: service.name }))

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((values) => {
        setFormError(undefined)
        const data = {
          name: values.name.trim(),
          services: values.services.map(Number),
          treatments: Number(values.treatments),
          price: parseAmount(values.price)!,
          validity_months: Number(values.validity_months),
        }
        if (offer) update.mutate({ id: offer.id, data })
        else create.mutate({ data })
      })}
    >
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('packages.offers.name')}
          placeholder={t('packages.offers.namePlaceholder')}
          required
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={errors.name?.message}
        />
        <Controller
          control={form.control}
          name="services"
          render={({ field }) => (
            <MultiSelect
              label={t('packages.offers.services')}
              description={t('packages.offers.servicesHint')}
              data={options}
              searchable
              required
              value={field.value}
              onChange={field.onChange}
              onBlur={field.onBlur}
              error={errors.services?.message}
            />
          )}
        />
        <SimpleGrid cols={{ base: 1, xs: 3 }}>
          <Controller
            control={form.control}
            name="treatments"
            render={({ field }) => (
              <NumberInput
                label={t('packages.offers.treatments')}
                required
                min={1}
                max={MAX_TREATMENTS}
                allowDecimal={false}
                value={field.value}
                onChange={(value) => field.onChange(String(value))}
                onBlur={field.onBlur}
                error={errors.treatments?.message}
              />
            )}
          />
          <TextInput
            label={t('packages.offers.price')}
            inputMode="decimal"
            autoComplete="off"
            rightSection="zł"
            required
            {...form.register('price')}
            error={errors.price?.message}
          />
          <Controller
            control={form.control}
            name="validity_months"
            render={({ field }) => (
              <NumberInput
                label={t('packages.offers.validityMonths')}
                required
                min={1}
                max={MAX_MONTHS}
                allowDecimal={false}
                value={field.value}
                onChange={(value) => field.onChange(String(value))}
                onBlur={field.onBlur}
                error={errors.validity_months?.message}
              />
            )}
          />
        </SimpleGrid>
        <Text size="sm" c="dimmed" aria-live="polite">
          {unit
            ? t('packages.offers.perTreatment', { amount: formatPrice(fromCents(unit)) })
            : t('packages.offers.perTreatmentEmpty')}
        </Text>
        {offer && (
          <Text size="sm" c="dimmed">
            {t('packages.offers.soldKeepTerms')}
          </Text>
        )}
        <StickyFooter justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {offer ? t('common.save') : t('common.add')}
          </Button>
        </StickyFooter>
      </Stack>
    </form>
  )
}
