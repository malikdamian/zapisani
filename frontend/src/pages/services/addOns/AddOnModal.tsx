import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Input,
  Modal,
  NumberInput,
  SegmentedControl,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type { AddOn } from '../../../api/generated/model'
import {
  useServicesAddOnsCreate,
  useServicesAddOnsPartialUpdate,
} from '../../../api/generated/services/services'
import { StickyFooter } from '../../../components/StickyFooter'
import { amountInputValue, parseAmount } from '../../../lib/money'
import { ServicePicker } from '../ServicePicker'

// As on the backend.
const NAME_MAX_LENGTH = 200
const MINUTES_STEP = 5
const MAX_MINUTES = 600
const VAT_RATES = ['23', '8'] as const
const NONE_TAKEN: ReadonlyMap<number, string> = new Map()

type Props = {
  opened: boolean
  /** Undefined: a new add-on. */
  addOn: AddOn | undefined
  onSaved: () => unknown
  onClose: () => void
}

/** Adding and changing an add-on; visits already booked keep its name, price and minutes. */
export function AddOnModal({ opened, addOn, onSaved, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t(addOn ? 'addOns.editTitle' : 'addOns.addTitle')}
      fullScreen={isPhone}
    >
      <AddOnForm key={addOn?.id ?? 'new'} addOn={addOn} onSaved={onSaved} onDone={onClose} />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(
    () =>
      z.object({
        name: z
          .string()
          .trim()
          .min(1, t('validation.required'))
          .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
        price: z
          .string()
          .refine((value) => parseAmount(value) !== null, t('services.form.priceInvalid')),
        extra_minutes: z.string().refine((value) => {
          const minutes = Number(value)
          return minutes >= 0 && minutes <= MAX_MINUTES && minutes % MINUTES_STEP === 0
        }, t('addOns.minutesInvalid')),
        vat_rate: z.enum(VAT_RATES),
        services: z.array(z.number()).min(1, t('addOns.servicesRequired')),
      }),
    [t],
  )
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

const FIELDS = ['name', 'price', 'extra_minutes', 'vat_rate', 'services'] as const

type FormProps = { addOn: AddOn | undefined; onSaved: () => unknown; onDone: () => void }

function AddOnForm({ addOn, onSaved, onDone }: FormProps) {
  const { t } = useTranslation()
  const form = useForm<FormValues>({
    resolver: zodResolver(useSchema()),
    defaultValues: {
      name: addOn?.name ?? '',
      price: amountInputValue(addOn?.price),
      extra_minutes: String(addOn?.extra_minutes ?? 0),
      vat_rate: addOn?.vat_rate === '8' ? '8' : '23',
      services: addOn?.services ?? [],
    },
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (saved: AddOn) => {
      notifications.show({ color: 'green', message: t('addOns.saved', { name: saved.name }) })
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
  const create = useServicesAddOnsCreate({ mutation })
  const update = useServicesAddOnsPartialUpdate({ mutation })
  const { errors } = form.formState

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((values) => {
        setFormError(undefined)
        const data = {
          ...values,
          price: parseAmount(values.price)!,
          extra_minutes: Number(values.extra_minutes),
        }
        if (addOn) update.mutate({ id: addOn.id, data })
        else create.mutate({ data })
      })}
    >
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <TextInput
          label={t('addOns.name')}
          placeholder={t('addOns.namePlaceholder')}
          required
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={errors.name?.message}
        />
        <SimpleGrid cols={2}>
          <TextInput
            label={t('addOns.price')}
            inputMode="decimal"
            autoComplete="off"
            rightSection="zł"
            required
            {...form.register('price')}
            error={errors.price?.message}
          />
          <Controller
            control={form.control}
            name="extra_minutes"
            render={({ field }) => (
              <NumberInput
                label={t('addOns.extraMinutes')}
                min={0}
                max={MAX_MINUTES}
                step={MINUTES_STEP}
                allowDecimal={false}
                value={field.value}
                onChange={(value) => field.onChange(String(value))}
                onBlur={field.onBlur}
                error={errors.extra_minutes?.message}
              />
            )}
          />
        </SimpleGrid>
        <Controller
          control={form.control}
          name="vat_rate"
          render={({ field }) => (
            <Stack gap={4}>
              <Text size="sm" fw={500}>
                {t('services.form.vatRate')}
              </Text>
              <SegmentedControl
                aria-label={t('services.form.vatRate')}
                fullWidth
                value={field.value}
                onChange={field.onChange}
                data={VAT_RATES.map((rate) => ({ value: rate, label: `${rate}%` }))}
              />
            </Stack>
          )}
        />
        <Controller
          control={form.control}
          name="services"
          render={({ field }) => (
            <Input.Wrapper
              label={t('addOns.services')}
              labelElement="div"
              required
              error={errors.services?.message}
            >
              <ServicePicker
                selected={new Set(field.value)}
                taken={NONE_TAKEN}
                takenLabel={String}
                onChange={(selected) => field.onChange([...selected])}
              />
            </Input.Wrapper>
          )}
        />
        <Text size="sm" c="dimmed">
          {t('addOns.commission')}
          {addOn && ` ${t('addOns.bookedKeepTerms')}`}
        </Text>
        <StickyFooter justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {addOn ? t('common.save') : t('common.add')}
          </Button>
        </StickyFooter>
      </Stack>
    </form>
  )
}
