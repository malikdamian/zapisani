import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  Checkbox,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../../api/client'
import type {
  Service,
  ServiceCategory,
  ServiceRequest,
  StationType,
} from '../../../api/generated/model'
import {
  useServicesCreate,
  useServicesPartialUpdate,
} from '../../../api/generated/services/services'
import { useCurrentUser } from '../../../auth/useMe'
import { amountInputValue, parseAmount, toCents } from '../../../lib/money'
import { StickyFooter } from '../../../components/StickyFooter'
import { ServiceCareSet } from '../../messages/care/ServiceCareSet'
import { ServiceAddOns } from '../addOns/ServiceAddOns'
import { isReturnWeeks, MAX_RETURN_WEEKS } from './priceList'
import { useRefreshPriceList } from './queries'

// As on the backend.
const NAME_MAX_LENGTH = 200
const DURATION_STEP = 5
const MAX_DURATION = 600
const VAT_RATES = ['23', '8'] as const

type Props = {
  opened: boolean
  service?: Service
  /** The category a new service goes to. */
  category?: ServiceCategory
  categories: readonly ServiceCategory[]
  stationTypes: readonly StationType[]
  onClose: () => void
}

/** Adds a service, or edits ``service``. */
export function ServiceModal({ opened, service, onClose, ...rest }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = service ? t('services.form.editTitle') : t('services.form.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" fullScreen={isPhone}>
      <ServiceForm
        key={service?.id ?? `new-${rest.category?.id}`}
        service={service}
        onDone={onClose}
        {...rest}
      />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const amount = (value: string) => parseAmount(value) !== null
    return z
      .object({
        category: z.string().min(1, t('validation.required')),
        name: z
          .string()
          .trim()
          .min(1, t('validation.required'))
          .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH })),
        duration: z.string().refine(
          (value) => {
            if (value === '') return true
            const minutes = Number(value)
            return (
              Number.isInteger(minutes) &&
              minutes >= DURATION_STEP &&
              minutes <= MAX_DURATION &&
              minutes % DURATION_STEP === 0
            )
          },
          t('services.form.durationInvalid', { max: MAX_DURATION }),
        ),
        price: z.string().refine(amount, t('services.form.priceInvalid')),
        price_max: z
          .string()
          .refine((value) => value.trim() === '' || amount(value), t('services.form.priceInvalid')),
        vat_rate: z.enum(VAT_RATES),
        resource_type: z.string(),
        return_weeks: z
          .string()
          .refine(isReturnWeeks, t('services.form.returnWeeksInvalid', { max: MAX_RETURN_WEEKS })),
        description: z.string(),
        is_online_bookable: z.boolean(),
        requires_consent: z.boolean(),
      })
      .refine(
        ({ price, price_max }) => {
          const low = parseAmount(price)
          const high = parseAmount(price_max)
          return low === null || high === null || toCents(high) > toCents(low)
        },
        { path: ['price_max'], message: t('services.form.priceMaxTooLow') },
      )
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(service?: Service, category?: ServiceCategory): FormValues {
  return {
    category: String(service?.category ?? category?.id ?? ''),
    name: service?.name ?? '',
    duration: service?.duration_minutes ? String(service.duration_minutes) : '',
    price: amountInputValue(service?.price),
    price_max: amountInputValue(service?.price_max),
    vat_rate: service?.vat_rate === '8' ? '8' : '23',
    resource_type: service?.resource_type ? String(service.resource_type) : '',
    return_weeks: service?.return_weeks ? String(service.return_weeks) : '',
    description: service?.description ?? '',
    is_online_bookable: service?.is_online_bookable ?? false,
    requires_consent: service?.requires_consent ?? false,
  }
}

function requestData(values: FormValues): ServiceRequest {
  const priceMax = parseAmount(values.price_max)
  return {
    category: Number(values.category),
    name: values.name.trim(),
    duration_minutes: values.duration ? Number(values.duration) : null,
    price: parseAmount(values.price)!,
    price_max: priceMax,
    vat_rate: values.vat_rate,
    resource_type: values.resource_type ? Number(values.resource_type) : null,
    return_weeks: values.return_weeks ? Number(values.return_weeks) : null,
    description: values.description.trim(),
    is_online_bookable: values.is_online_bookable,
    requires_consent: values.requires_consent,
  }
}

// API field → form field, for errors the backend returns.
const FORM_FIELDS: Record<string, keyof FormValues> = {
  category: 'category',
  name: 'name',
  duration_minutes: 'duration',
  price: 'price',
  price_max: 'price_max',
  vat_rate: 'vat_rate',
  resource_type: 'resource_type',
  return_weeks: 'return_weeks',
  description: 'description',
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function ServiceForm({ service, category, categories, stationTypes, onDone }: FormProps) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const refresh = useRefreshPriceList()
  const schema = useSchema()
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(service, category),
  })
  const [formError, setFormError] = useState<string>()
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('services.notifications.saved') })
      void refresh()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      let shown = false
      for (const [apiField, message] of Object.entries(messages.fields)) {
        const field = FORM_FIELDS[apiField]
        if (field && message) {
          form.setError(field, { message })
          shown = true
        }
      }
      setFormError(messages.message ?? (shown ? undefined : t('errors.generic')))
    },
  }
  const create = useServicesCreate({ mutation })
  const update = useServicesPartialUpdate({ mutation })
  const { errors } = form.formState
  const [online, duration] = useWatch({
    control: form.control,
    name: ['is_online_bookable', 'duration'],
  })
  // An archived category or station type stays selectable only for the service that has it.
  const categoryOptions = categories
    .filter((item) => !item.is_archived || item.id === service?.category)
    .map((item) => ({ value: String(item.id), label: item.name }))
  const stationOptions = stationTypes
    .filter((item) => !item.is_archived || item.id === service?.resource_type)
    .map((item) => ({ value: String(item.id), label: item.name }))

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((values) => {
        setFormError(undefined)
        const data = requestData(values)
        if (service) update.mutate({ id: service.id, data })
        else create.mutate({ data })
      })}
    >
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Controller
          control={form.control}
          name="category"
          render={({ field }) => (
            <Select
              label={t('services.form.category')}
              data={categoryOptions}
              searchable
              required
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.category?.message}
            />
          )}
        />
        <TextInput
          label={t('services.form.name')}
          required
          data-autofocus
          autoComplete="off"
          {...form.register('name')}
          error={errors.name?.message}
        />
        <SimpleGrid cols={{ base: 1, xs: 3 }}>
          <TextInput
            label={t('services.form.price')}
            inputMode="decimal"
            autoComplete="off"
            rightSection="zł"
            required
            {...form.register('price')}
            error={errors.price?.message}
          />
          <TextInput
            label={t('services.form.priceMax')}
            description={t('services.form.priceMaxHint')}
            inputMode="decimal"
            autoComplete="off"
            rightSection="zł"
            {...form.register('price_max')}
            error={errors.price_max?.message}
          />
          <Controller
            control={form.control}
            name="duration"
            render={({ field }) => (
              <NumberInput
                label={t('services.form.duration')}
                description={t('services.form.durationHint')}
                rightSection="min"
                rightSectionWidth={52}
                rightSectionPointerEvents="none"
                step={DURATION_STEP}
                min={DURATION_STEP}
                max={MAX_DURATION}
                // By default a number above the limit silently becomes the limit.
                clampBehavior="none"
                allowDecimal={false}
                allowNegative={false}
                value={field.value}
                onChange={(value) => field.onChange(String(value))}
                onBlur={field.onBlur}
                error={errors.duration?.message}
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
                fullWidth
                value={field.value}
                onChange={field.onChange}
                data={VAT_RATES.map((rate) => ({ value: rate, label: `${rate}%` }))}
              />
              {errors.vat_rate && (
                <Text size="xs" c="red" role="alert">
                  {errors.vat_rate.message}
                </Text>
              )}
            </Stack>
          )}
        />
        <Controller
          control={form.control}
          name="resource_type"
          render={({ field }) => (
            <Select
              label={t('services.form.station')}
              description={t('services.form.stationHint')}
              placeholder={t('services.form.noStation')}
              data={stationOptions}
              clearable
              value={field.value || null}
              onChange={(value) => field.onChange(value ?? '')}
              error={errors.resource_type?.message}
            />
          )}
        />
        <Controller
          control={form.control}
          name="return_weeks"
          render={({ field }) => (
            <NumberInput
              label={t('services.form.returnWeeks')}
              description={t('services.form.returnWeeksHint')}
              min={1}
              max={MAX_RETURN_WEEKS}
              clampBehavior="none"
              allowDecimal={false}
              allowNegative={false}
              value={field.value}
              onChange={(value) => field.onChange(String(value))}
              onBlur={field.onBlur}
              error={errors.return_weeks?.message}
            />
          )}
        />
        <Textarea
          label={t('services.form.description')}
          autosize
          minRows={2}
          {...form.register('description')}
          error={errors.description?.message}
        />
        <Checkbox label={t('services.form.consent')} {...form.register('requires_consent')} />
        <Checkbox
          label={t('services.form.online')}
          description={online && !duration ? t('services.form.onlineNoLength') : undefined}
          {...form.register('is_online_bookable')}
        />
        {service && <ServiceAddOns service={service.id} />}
        {service && me.permissions.includes('manage_messaging') && (
          <ServiceCareSet service={service.id} />
        )}
        <StickyFooter justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {service ? t('common.save') : t('common.add')}
          </Button>
        </StickyFooter>
      </Stack>
    </form>
  )
}
