import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  Collapse,
  Fieldset,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Table,
  TagsInput,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue, useDisclosure, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconChevronDown, IconChevronUp } from '@tabler/icons-react'
import { useMemo, useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { z } from 'zod'

import { apiErrorMessages } from '../../api/client'
import {
  useClientsCreate,
  useClientsList,
  useClientsPartialUpdate,
  useClientsSourcesList,
  useClientsTagsCreate,
} from '../../api/generated/clients/clients'
import type { Client, ClientRequest, ClientTag } from '../../api/generated/model'
import { formatPhone } from '../../lib/format'
import { StickyFooter } from '../../components/StickyFooter'
import {
  CONSENT_KINDS,
  changedConsents,
  clientName,
  consentKey,
  type ConsentValues,
  consentValues,
  monthOptions,
  resolveTags,
} from './clients'
import { useRefreshClients } from './queries'

// The lengths of the Client columns.
const NAME_MAX = 100
const ALERT_MAX = 1000
const NOTES_MAX = 5000
const SEPARATORS = /[\s\-().]/g

type Props = {
  opened: boolean
  client: Client | undefined
  tags: readonly ClientTag[]
  readOnly: boolean
  onClose: () => void
  /** Opens another client in the form, e.g. the one with the same phone. */
  onOpenClient: (client: Pick<Client, 'id'>) => void
  /** Called with the saved client; the form then closes. */
  onSaved?: (client: Client) => void
}

/** Adds a client, or shows and edits ``client``. Read-only without manage_clients. */
export function ClientModal({
  opened,
  client,
  tags,
  readOnly,
  onClose,
  onOpenClient,
  onSaved,
}: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = client
    ? readOnly
      ? clientName(client)
      : t('clients.form.editTitle')
    : t('clients.form.newTitle')

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="lg" fullScreen={isPhone}>
      <ClientForm
        key={client?.id ?? 'new'}
        client={client}
        tags={tags}
        readOnly={readOnly}
        onDone={(saved) => {
          onSaved?.(saved)
          onClose()
        }}
        onCancel={onClose}
        onOpenClient={onOpenClient}
      />
    </Modal>
  )
}

function useSchema() {
  const { t } = useTranslation()
  return useMemo(() => {
    const text = (max: number) => z.string().trim().max(max, t('validation.maxLength', { max }))
    return z
      .object({
        first_name: text(NAME_MAX).min(1, t('validation.required')),
        last_name: text(NAME_MAX),
        phone: z.string().trim(),
        email: z
          .string()
          .trim()
          .refine((value) => !value || z.email().safeParse(value).success, t('validation.email')),
        alert: text(ALERT_MAX),
        tags: z.array(z.string()),
        consents: z.record(z.string(), z.boolean()),
        gender: z.enum(['', 'female', 'male']),
        birth_day: z.string().nullable(),
        birth_month: z.string().nullable(),
        birth_year: z.union([z.number().int().min(1900).max(2100), z.literal('')]),
        extra_contact: text(200),
        address: text(200),
        postal_code: text(10),
        city: text(100),
        referral_source: z.string().nullable(),
        referred_by: z.string().nullable(),
        service_discount: z.union([z.number().min(0).max(100), z.literal('')]),
        product_discount: z.union([z.number().min(0).max(100), z.literal('')]),
        notes: text(NOTES_MAX),
      })
      .superRefine((values, context) => {
        if (!values.phone && !values.email) {
          context.addIssue({
            code: 'custom',
            path: ['phone'],
            message: t('clients.form.phoneOrEmail'),
          })
        }
        if (!values.birth_day !== !values.birth_month) {
          context.addIssue({
            code: 'custom',
            path: [values.birth_day ? 'birth_month' : 'birth_day'],
            message: t('clients.form.dayAndMonth'),
          })
        }
      })
  }, [t])
}

type FormValues = z.infer<ReturnType<typeof useSchema>>

function defaultValues(client: Client | undefined, tags: readonly ClientTag[]): FormValues {
  const names = new Map(tags.map((tag) => [tag.id, tag.name]))
  const discount = (value: string | undefined) => (value && Number(value) ? Number(value) : '')
  return {
    first_name: client?.first_name ?? '',
    last_name: client?.last_name ?? '',
    phone: client?.phone ? formatPhone(client.phone) : '',
    email: client?.email ?? '',
    alert: client?.alert ?? '',
    tags: (client?.tags ?? []).flatMap((id) => names.get(id) ?? []),
    consents: consentValues(client),
    gender: client?.gender ?? '',
    birth_day: client?.birth_day ? String(client.birth_day) : null,
    birth_month: client?.birth_month ? String(client.birth_month) : null,
    birth_year: client?.birth_year ?? '',
    extra_contact: client?.extra_contact ?? '',
    address: client?.address ?? '',
    postal_code: client?.postal_code ?? '',
    city: client?.city ?? '',
    referral_source: client?.referral_source ? String(client.referral_source) : null,
    referred_by: client?.referred_by ? String(client.referred_by) : null,
    service_discount: discount(client?.service_discount_pct),
    product_discount: discount(client?.product_discount_pct),
    notes: client?.notes ?? '',
  }
}

function requestData(values: FormValues, before: ConsentValues, tagIds: number[]): ClientRequest {
  const id = (value: string | null) => (value ? Number(value) : null)
  const discount = (value: number | '') => String(value === '' ? 0 : value)
  return {
    first_name: values.first_name,
    last_name: values.last_name,
    phone: values.phone.replace(SEPARATORS, ''),
    email: values.email,
    alert: values.alert,
    tags: tagIds,
    consents: changedConsents(before, values.consents as ConsentValues),
    gender: values.gender,
    birth_day: id(values.birth_day),
    birth_month: id(values.birth_month),
    birth_year: values.birth_year === '' ? null : values.birth_year,
    extra_contact: values.extra_contact,
    address: values.address,
    postal_code: values.postal_code,
    city: values.city,
    referral_source: id(values.referral_source),
    referred_by: id(values.referred_by),
    service_discount_pct: discount(values.service_discount),
    product_discount_pct: discount(values.product_discount),
    notes: values.notes,
  }
}

// API field names that the form shows under another name.
const FIELD_NAMES: Record<string, keyof FormValues> = {
  service_discount_pct: 'service_discount',
  product_discount_pct: 'product_discount',
}

type FormProps = {
  client: Client | undefined
  tags: readonly ClientTag[]
  readOnly: boolean
  onDone: (client: Client) => void
  onCancel: () => void
  onOpenClient: (client: Pick<Client, 'id'>) => void
}

function ClientForm({ client, tags, readOnly, onDone, onCancel, onOpenClient }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const schema = useSchema()
  const before = useMemo(() => consentValues(client), [client])
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultValues(client, tags),
  })
  const [formError, setFormError] = useState<string>()
  const [saving, setSaving] = useState(false)
  const hasMore = Boolean(
    client &&
    (client.gender ||
      client.birth_day ||
      client.extra_contact ||
      client.address ||
      client.city ||
      client.referral_source ||
      client.referred_by ||
      client.referred_by_text ||
      client.notes ||
      Number(client.service_discount_pct) ||
      Number(client.product_discount_pct)),
  )
  const [moreOpened, more] = useDisclosure(hasMore || readOnly)

  const inline = { mutation: { meta: { errorHandledInline: true } } }
  const create = useClientsCreate(inline)
  const update = useClientsPartialUpdate(inline)
  const createTag = useClientsTagsCreate(inline)
  const sources = useClientsSourcesList()

  const phone = useWatch({ control: form.control, name: 'phone' })
  // The important note looks like a warning only once it says something (UI review C8).
  const alertText = useWatch({ control: form.control, name: 'alert' })
  const [phoneToCheck] = useDebouncedValue(phone.replace(/\D/g, '').length >= 9 ? phone : '', 400)
  const samePhone = useClientsList(
    { phone: phoneToCheck, is_archived: false, page_size: 5 },
    { query: { enabled: !readOnly && phoneToCheck !== '' } },
  )
  const others = phoneToCheck
    ? (samePhone.data?.results ?? []).filter((other) => other.id !== client?.id)
    : []

  const submit = async (values: FormValues) => {
    setFormError(undefined)
    setSaving(true)
    try {
      const { ids, missing } = resolveTags(values.tags, tags)
      for (const name of missing) ids.push((await createTag.mutateAsync({ data: { name } })).id)
      const data = requestData(values, before, ids)
      const saved = client
        ? await update.mutateAsync({ id: client.id, data })
        : await create.mutateAsync({ data })
      notifications.show({
        color: 'green',
        message: t(client ? 'clients.notifications.saved' : 'clients.notifications.added', {
          name: clientName(saved),
        }),
      })
      void refresh()
      onDone(saved)
    } catch (error) {
      const messages = apiErrorMessages(error)
      const fields = Object.entries(messages.fields)
      let shown = false
      for (const [field, message] of fields) {
        const name = FIELD_NAMES[field] ?? field
        if (name in values && name !== 'consents') {
          form.setError(name as keyof FormValues, { message })
          shown = true
          if (name in MORE_FIELDS) more.open()
        }
      }
      setFormError(
        messages.message ?? (shown ? undefined : (fields[0]?.[1] ?? t('errors.generic'))),
      )
    } finally {
      setSaving(false)
    }
  }

  const { errors } = form.formState
  const sourceOptions = (sources.data ?? [])
    .filter(
      (source) => !source.is_archived || String(source.id) === form.getValues('referral_source'),
    )
    .map((source) => ({ value: String(source.id), label: source.name }))
  const tagNames = tags.filter((tag) => !tag.is_archived).map((tag) => tag.name)

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Fieldset variant="unstyled" disabled={readOnly}>
        <Stack>
          <SimpleGrid cols={{ base: 1, xs: 2 }}>
            <TextInput
              label={t('clients.form.firstName')}
              required
              data-autofocus
              {...form.register('first_name')}
              error={errors.first_name?.message}
            />
            <TextInput
              label={t('clients.form.lastName')}
              {...form.register('last_name')}
              error={errors.last_name?.message}
            />
            <TextInput
              label={t('clients.form.phone')}
              type="tel"
              inputMode="tel"
              autoComplete="off"
              {...form.register('phone')}
              error={errors.phone?.message}
            />
            <TextInput
              label={t('clients.form.email')}
              type="email"
              autoComplete="off"
              {...form.register('email')}
              error={errors.email?.message}
            />
          </SimpleGrid>

          {others.length > 0 && (
            <Alert color="yellow" icon={<IconAlertTriangle size={16} />} p="xs">
              <Text size="sm">{t('clients.form.samePhone', { count: others.length })}</Text>
              <Group gap="xs" mt={4}>
                {others.map((other) => (
                  <Anchor
                    key={other.id}
                    component="button"
                    type="button"
                    size="sm"
                    fw={600}
                    onClick={() => onOpenClient(other)}
                  >
                    {clientName(other)}
                  </Anchor>
                ))}
              </Group>
            </Alert>
          )}

          <Textarea
            label={t('clients.form.alert')}
            description={t('clients.form.alertHint')}
            placeholder={t('clients.form.alertPlaceholder')}
            autosize
            minRows={1}
            maxRows={4}
            {...form.register('alert')}
            error={errors.alert?.message}
            styles={
              alertText?.trim()
                ? { input: { borderColor: 'var(--mantine-color-orange-4)' } }
                : undefined
            }
          />

          <Controller
            control={form.control}
            name="tags"
            render={({ field }) => (
              <TagsInput
                label={t('clients.form.tags')}
                description={t('clients.form.tagsHint')}
                data={tagNames}
                value={field.value}
                onChange={field.onChange}
                clearable
                error={errors.tags?.message}
              />
            )}
          />

          <Controller
            control={form.control}
            name="consents"
            render={({ field }) => (
              <ConsentTable
                values={field.value as ConsentValues}
                onChange={field.onChange}
                client={client}
              />
            )}
          />

          <UnstyledButton data-touch type="button" onClick={more.toggle} c="brand" fw={600} fz="sm">
            <Group gap={4}>
              {moreOpened ? <IconChevronUp size={16} /> : <IconChevronDown size={16} />}
              {moreOpened ? t('clients.form.less') : t('clients.form.more')}
            </Group>
          </UnstyledButton>

          <Collapse expanded={moreOpened}>
            <Stack>
              <Controller
                control={form.control}
                name="gender"
                render={({ field }) => (
                  <Stack gap={4}>
                    <Text size="sm" fw={500}>
                      {t('clients.form.gender')}
                    </Text>
                    <SegmentedControl
                      value={field.value}
                      onChange={field.onChange}
                      disabled={readOnly}
                      data={(['female', 'male', ''] as const).map((value) => ({
                        value,
                        label: t(`clients.genders.${value || 'none'}`),
                      }))}
                    />
                  </Stack>
                )}
              />

              <SimpleGrid cols={{ base: 1, xs: 3 }}>
                <Controller
                  control={form.control}
                  name="birth_day"
                  render={({ field }) => (
                    <Select
                      label={t('clients.form.birthDay')}
                      data={Array.from({ length: 31 }, (_, index) => String(index + 1))}
                      value={field.value}
                      onChange={field.onChange}
                      clearable
                      error={errors.birth_day?.message}
                    />
                  )}
                />
                <Controller
                  control={form.control}
                  name="birth_month"
                  render={({ field }) => (
                    <Select
                      label={t('clients.form.birthMonth')}
                      data={monthOptions()}
                      value={field.value}
                      onChange={field.onChange}
                      clearable
                      error={errors.birth_month?.message}
                    />
                  )}
                />
                <Controller
                  control={form.control}
                  name="birth_year"
                  render={({ field }) => (
                    <NumberInput
                      label={t('clients.form.birthYear')}
                      value={field.value}
                      onChange={(value) => field.onChange(value === '' ? '' : Number(value))}
                      min={1900}
                      max={2100}
                      allowDecimal={false}
                      allowNegative={false}
                      thousandSeparator=""
                      hideControls
                      error={errors.birth_year?.message}
                    />
                  )}
                />
              </SimpleGrid>

              <TextInput
                label={t('clients.form.extraContact')}
                {...form.register('extra_contact')}
                error={errors.extra_contact?.message}
              />
              <TextInput
                label={t('clients.form.address')}
                {...form.register('address')}
                error={errors.address?.message}
              />
              <SimpleGrid cols={{ base: 1, xs: 2 }}>
                <TextInput
                  label={t('clients.form.postalCode')}
                  {...form.register('postal_code')}
                  error={errors.postal_code?.message}
                />
                <TextInput
                  label={t('clients.form.city')}
                  {...form.register('city')}
                  error={errors.city?.message}
                />
              </SimpleGrid>

              <SimpleGrid cols={{ base: 1, xs: 2 }}>
                <Controller
                  control={form.control}
                  name="referral_source"
                  render={({ field }) => (
                    <Select
                      label={t('clients.form.source')}
                      placeholder={sourceOptions.length ? undefined : t('clients.form.noSources')}
                      data={sourceOptions}
                      value={field.value}
                      onChange={field.onChange}
                      clearable
                      error={errors.referral_source?.message}
                    />
                  )}
                />
                <Controller
                  control={form.control}
                  name="referred_by"
                  render={({ field }) => (
                    <ReferrerSelect
                      client={client}
                      value={field.value}
                      onChange={field.onChange}
                      error={errors.referred_by?.message}
                    />
                  )}
                />
              </SimpleGrid>
              {client?.referred_by_text && !client.referred_by && (
                <Text size="sm" c="dimmed">
                  {t('clients.form.referredByText', { name: client.referred_by_text })}
                </Text>
              )}

              <SimpleGrid cols={{ base: 1, xs: 2 }}>
                {(['service_discount', 'product_discount'] as const).map((name) => (
                  <Controller
                    key={name}
                    control={form.control}
                    name={name}
                    render={({ field }) => (
                      <NumberInput
                        label={t(`clients.form.${name}`)}
                        value={field.value}
                        onChange={(value) => field.onChange(value === '' ? '' : Number(value))}
                        min={0}
                        max={100}
                        decimalScale={2}
                        decimalSeparator=","
                        allowNegative={false}
                        clampBehavior="strict"
                        suffix=" %"
                        hideControls
                        error={errors[name]?.message}
                      />
                    )}
                  />
                ))}
              </SimpleGrid>

              <Textarea
                label={t('clients.form.notes')}
                autosize
                minRows={2}
                maxRows={8}
                {...form.register('notes')}
                error={errors.notes?.message}
              />
            </Stack>
          </Collapse>

          {formError && <Alert color="red">{formError}</Alert>}
        </Stack>
      </Fieldset>

      <StickyFooter justify="flex-end" mt="lg">
        <Button variant="default" onClick={onCancel}>
          {readOnly ? t('common.close') : t('common.cancel')}
        </Button>
        {!readOnly && (
          <Button type="submit" loading={saving}>
            {client ? t('common.save') : t('clients.form.add')}
          </Button>
        )}
      </StickyFooter>
    </form>
  )
}

// Fields under "Więcej danych", opened when the API reports a problem in one of them.
const MORE_FIELDS: Partial<Record<keyof FormValues, true>> = {
  gender: true,
  birth_day: true,
  birth_month: true,
  birth_year: true,
  extra_contact: true,
  address: true,
  postal_code: true,
  city: true,
  referral_source: true,
  referred_by: true,
  service_discount: true,
  product_discount: true,
  notes: true,
}

function ConsentTable({
  values,
  onChange,
  client,
}: {
  values: ConsentValues
  onChange: (values: ConsentValues) => void
  client: Client | undefined
}) {
  const { t } = useTranslation()
  const channels = ['sms', 'email'] as const
  const recorded = new Map(
    (client?.consents ?? []).map((consent) => [consentKey(consent), consent.recorded_at]),
  )
  return (
    <Stack gap={4}>
      <Text size="sm" fw={500}>
        {t('clients.form.consents')}
      </Text>
      <Table withTableBorder={false} verticalSpacing={4} maw={420}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th />
            <Table.Th>{t('clients.consents.notifications')}</Table.Th>
            <Table.Th>{t('clients.consents.marketing')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {channels.map((channel) => (
            <Table.Tr key={channel}>
              <Table.Td fw={600}>{t(`clients.consents.${channel}`)}</Table.Td>
              {CONSENT_KINDS.filter((kind) => kind.channel === channel).map((kind) => {
                const key = consentKey(kind)
                return (
                  <Table.Td key={key}>
                    <Checkbox
                      aria-label={t('clients.consents.label', {
                        channel: t(`clients.consents.${kind.channel}`),
                        purpose: t(`clients.consents.${kind.purpose}`),
                      })}
                      checked={values[key]}
                      onChange={(event) =>
                        onChange({ ...values, [key]: event.currentTarget.checked })
                      }
                      title={recorded.get(key) ? undefined : t('clients.consents.neverAsked')}
                    />
                  </Table.Td>
                )
              })}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Text size="xs" c="dimmed">
        {t('clients.form.consentsHint')}
      </Text>
    </Stack>
  )
}

/** "Polecona przez": a search among the clients, by name or phone. */
function ReferrerSelect({
  client,
  value,
  onChange,
  error,
}: {
  client: Client | undefined
  value: string | null
  onChange: (value: string | null) => void
  error?: string
}) {
  const { t } = useTranslation()
  const current = client?.referred_by_client
  // The chosen client stays an option while other searches run.
  const [picked, setPicked] = useState(
    current ? { value: String(current.id), label: clientName(current) } : null,
  )
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 10 },
    { query: { enabled: query.length >= 2 && query !== picked?.label } },
  )
  const options = [
    ...(picked ? [picked] : []),
    ...(found.data?.results ?? [])
      .filter((other) => other.id !== client?.id && String(other.id) !== picked?.value)
      .map((other) => ({
        value: String(other.id),
        label: [clientName(other), other.phone && formatPhone(other.phone)]
          .filter(Boolean)
          .join(' · '),
      })),
  ]
  return (
    <Select
      label={t('clients.form.referredBy')}
      placeholder={t('clients.form.referredByPlaceholder')}
      data={options}
      value={value}
      onChange={(next, option) => {
        setPicked(next ? option : null)
        onChange(next)
      }}
      searchable
      searchValue={search}
      onSearchChange={setSearch}
      filter={({ options: items }) => items}
      nothingFoundMessage={query.length >= 2 ? t('clients.form.nobodyFound') : undefined}
      clearable
      error={error}
    />
  )
}
