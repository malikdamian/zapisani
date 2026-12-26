import { zodResolver } from '@hookform/resolvers/zod'
import {
  Alert,
  Button,
  ColorInput,
  Group,
  Modal,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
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
import {
  InvitableRoleEnum,
  type Membership,
  type PatchedStaffMemberRequest,
  type StaffMember,
  type StaffMemberRequest,
} from '../../../api/generated/model'
import { useServicesCategoriesList } from '../../../api/generated/services/services'
import {
  useStaffMembersCreate,
  useStaffMembersPartialUpdate,
} from '../../../api/generated/staff/staff'
import { useStationsTypesList } from '../../../api/generated/stations/stations'
import { useCurrentUser } from '../../../auth/useMe'
import { useRefreshTeam } from '../../settings/team/queries'
import { RoleSelect } from '../../settings/team/RoleSelect'
import { accountOptions } from './accounts'
import { HEX_COLOR, PALETTE, readableWithDarkText } from './colors'
import { CommissionRates } from './CommissionRates'
import { PayAgreements } from './PayAgreements'
import { PhotoField } from './PhotoField'
import { ServicePicker, StationPicker } from './ProfilePickers'
import { useRefreshStaff } from './queries'
import { serviceTree, tickedCount } from './serviceTree'
import { ownStations } from './stations'

// The length of the name columns of StaffMember.
const NAME_MAX_LENGTH = 100

// Errors of the invitation, as apiErrorMessages names them, and the form fields they belong to.
const INVITATION_FIELDS: Record<string, string> = {
  invitation: 'invite_email',
  'invitation.email': 'invite_email',
  'invitation.role': 'invite_role',
}

type Props = {
  opened: boolean
  person: StaffMember | undefined
  people: readonly StaffMember[]
  accounts: readonly Membership[]
  onClose: () => void
}

/** Adds a person, or edits ``person``: details, colour, services and own stations. */
export function StaffMemberModal({ opened, person, people, accounts, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const title = person ? t('staff.people.form.editTitle') : t('staff.people.form.newTitle')

  return (
    // A stack, so Escape in the window of the photo does not close the profile too.
    <Modal.Stack>
      <Modal
        stackId="profile"
        opened={opened}
        onClose={onClose}
        title={title}
        size="lg"
        fullScreen={isPhone}
      >
        <StaffMemberForm
          key={person?.id ?? 'new'}
          person={person}
          people={people}
          accounts={accounts}
          onDone={onClose}
        />
      </Modal>
    </Modal.Stack>
  )
}

type FormProps = Omit<Props, 'opened' | 'onClose'> & { onDone: () => void }

function StaffMemberForm({ person, people, accounts, onDone }: FormProps) {
  const { t } = useTranslation()
  const refresh = useRefreshStaff()
  const refreshTeam = useRefreshTeam()
  const me = useCurrentUser()
  // Rates need both flags (the backend checks them too); a new person gets them once saved.
  const seesRates =
    person !== undefined &&
    me.permissions.includes('manage_staff') &&
    me.permissions.includes('view_all_earnings')
  const categories = useServicesCategoriesList()
  const stationTypes = useStationsTypesList()
  const tree = useMemo(() => serviceTree(categories.data ?? []), [categories.data])
  const types = stationTypes.data ?? []
  const [services, setServices] = useState<ReadonlySet<number>>(new Set(person?.services ?? []))
  // Null until the person changes them, so the saved stations are read once the types load.
  const [stations, setStations] = useState<ReadonlySet<number> | null>(null)
  const chosenStations = stations ?? ownStations(person?.stations ?? [], types)

  const schema = useMemo(() => {
    const name = z
      .string()
      .trim()
      .max(NAME_MAX_LENGTH, t('validation.maxLength', { max: NAME_MAX_LENGTH }))
    return z
      .object({
        first_name: name.min(1, t('validation.required')),
        last_name: name,
        membership: z.string().nullable(),
        color: z
          .string()
          .trim()
          .refine(
            (value) => value === '' || HEX_COLOR.test(value),
            t('staff.people.form.colorInvalid'),
          ),
        takes_bookings: z.boolean(),
        bookable_online: z.boolean(),
        invite: z.boolean(),
        invite_email: z.string().trim(),
        invite_role: z.enum(InvitableRoleEnum),
      })
      .superRefine((values, context) => {
        if (values.invite && !z.email().safeParse(values.invite_email).success) {
          context.addIssue({
            code: 'custom',
            path: ['invite_email'],
            message: t('validation.email'),
          })
        }
      })
  }, [t])
  type FormValues = z.infer<typeof schema>
  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      first_name: person?.first_name ?? '',
      last_name: person?.last_name ?? '',
      membership: person?.membership ? String(person.membership) : null,
      color: person?.color ?? '',
      takes_bookings: person?.takes_bookings ?? true,
      bookable_online: person?.bookable_online ?? false,
      invite: false,
      invite_email: '',
      invite_role: InvitableRoleEnum.staff as InvitableRoleEnum,
    },
  })
  const [formError, setFormError] = useState<string>()
  // A person with an account changes it in the account field; the others can be invited.
  const canInvite = !person?.membership && (person?.is_active ?? true)
  const invite = useWatch({ control: form.control, name: 'invite' }) && canInvite

  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (saved: StaffMember, { data }: { data?: PatchedStaffMemberRequest }) => {
      const email = data?.invitation?.email
      // An e-mail of an account already in the team links it instead of inviting again.
      const linked = accounts.some((account) => account.id === saved.membership)
      notifications.show({
        color: 'green',
        message: !email
          ? t('staff.people.notifications.saved')
          : linked
            ? t('staff.people.notifications.linked', { email })
            : t('staff.people.notifications.invited', { email }),
      })
      void refresh()
      if (email) void refreshTeam()
      onDone()
    },
    onError: (error: unknown) => {
      const messages = apiErrorMessages(error)
      const other: string[] = []
      for (const [key, message] of Object.entries(messages.fields)) {
        const field = INVITATION_FIELDS[key] ?? key
        if (field in form.getValues()) form.setError(field as keyof FormValues, { message })
        else other.push(message)
      }
      const shown = Object.keys(messages.fields).length > 0
      setFormError(
        [messages.message, ...other].filter(Boolean).join(' ') ||
          (shown ? undefined : t('errors.generic')),
      )
    },
  }
  const create = useStaffMembersCreate({ mutation })
  const update = useStaffMembersPartialUpdate({ mutation })

  const submit = (values: FormValues) => {
    setFormError(undefined)
    const data: StaffMemberRequest = {
      first_name: values.first_name,
      last_name: values.last_name,
      ...(invite
        ? { invitation: { email: values.invite_email, role: values.invite_role } }
        : { membership: values.membership ? Number(values.membership) : null }),
      // Empty for a new person: the backend gives the next colour of the palette.
      ...(values.color ? { color: values.color.toUpperCase() } : {}),
      takes_bookings: values.takes_bookings,
      bookable_online: values.bookable_online,
      services: [...services],
      ...(stationTypes.data ? { stations: [...chosenStations] } : {}),
    }
    if (person) update.mutate({ id: person.id, data })
    else create.mutate({ data })
  }
  const { errors } = form.formState
  const color = useWatch({ control: form.control, name: 'color' })
  const takesBookings = useWatch({ control: form.control, name: 'takes_bookings' })
  const serviceCount = tree.reduce((sum, item) => sum + tickedCount(item.services, services), 0)

  return (
    <form noValidate onSubmit={form.handleSubmit(submit)}>
      <Stack>
        {formError && <Alert color="red">{formError}</Alert>}
        <Tabs defaultValue="details">
          <Tabs.List>
            <Tabs.Tab value="details">{t('staff.people.profile.details')}</Tabs.Tab>
            <Tabs.Tab value="services">
              {t('staff.people.profile.services', { count: serviceCount })}
            </Tabs.Tab>
            <Tabs.Tab value="stations">{t('staff.people.profile.stations')}</Tabs.Tab>
            {seesRates && (
              <Tabs.Tab value="commission">{t('staff.people.profile.commission')}</Tabs.Tab>
            )}
            {seesRates && (
              <Tabs.Tab value="agreement">{t('staff.people.profile.agreement')}</Tabs.Tab>
            )}
          </Tabs.List>

          <Tabs.Panel value="details" pt="md">
            <Stack>
              <TextInput
                label={t('staff.people.form.firstName')}
                required
                data-autofocus
                autoComplete="off"
                {...form.register('first_name')}
                error={errors.first_name?.message}
              />
              <TextInput
                label={t('staff.people.form.lastName')}
                autoComplete="off"
                {...form.register('last_name')}
                error={errors.last_name?.message}
              />
              {canInvite && (
                <Controller
                  control={form.control}
                  name="invite"
                  render={({ field }) => (
                    <Switch
                      label={t('staff.people.form.invite')}
                      description={t('staff.people.form.inviteHint')}
                      checked={field.value}
                      onChange={(event) => field.onChange(event.currentTarget.checked)}
                    />
                  )}
                />
              )}
              {invite && (
                <SimpleGrid cols={{ base: 1, xs: 2 }}>
                  <TextInput
                    label={t('common.email')}
                    type="email"
                    autoComplete="off"
                    withAsterisk
                    {...form.register('invite_email')}
                    error={errors.invite_email?.message}
                  />
                  <Controller
                    control={form.control}
                    name="invite_role"
                    render={({ field }) => (
                      <RoleSelect
                        label={t('staff.people.form.role')}
                        withAsterisk
                        value={field.value}
                        onChange={field.onChange}
                        current={[]}
                        error={errors.invite_role?.message}
                      />
                    )}
                  />
                </SimpleGrid>
              )}
              {!invite && (
                <Controller
                  control={form.control}
                  name="membership"
                  render={({ field }) => (
                    <Select
                      label={t('staff.people.form.account')}
                      description={t('staff.people.form.accountHint')}
                      placeholder={t('staff.people.form.accountPlaceholder')}
                      data={accountOptions(accounts, people, person)}
                      value={field.value}
                      onChange={field.onChange}
                      searchable
                      clearable
                      error={errors.membership?.message}
                    />
                  )}
                />
              )}
              <Controller
                control={form.control}
                name="color"
                render={({ field }) => (
                  <ColorInput
                    label={t('staff.people.form.color')}
                    description={t('staff.people.form.colorHint')}
                    placeholder={t('staff.people.form.colorAuto')}
                    format="hex"
                    swatches={PALETTE}
                    swatchesPerRow={6}
                    value={field.value}
                    onChange={field.onChange}
                    onBlur={field.onBlur}
                    error={errors.color?.message}
                  />
                )}
              />
              {color && !readableWithDarkText(color) && (
                <Text size="sm" c="orange.8">
                  {t('staff.people.form.colorDark')}
                </Text>
              )}
              <Controller
                control={form.control}
                name="takes_bookings"
                render={({ field }) => (
                  <Switch
                    label={t('staff.people.form.takesBookings')}
                    description={t('staff.people.form.takesBookingsHint')}
                    checked={field.value}
                    onChange={(event) => field.onChange(event.currentTarget.checked)}
                  />
                )}
              />
              <Controller
                control={form.control}
                name="bookable_online"
                render={({ field }) => (
                  <Switch
                    label={t('staff.people.form.bookableOnline')}
                    description={t('staff.people.form.bookableOnlineHint')}
                    checked={field.value && takesBookings}
                    disabled={!takesBookings}
                    onChange={(event) => field.onChange(event.currentTarget.checked)}
                  />
                )}
              />
              {person ? (
                <PhotoField person={person} />
              ) : (
                <Text size="sm" c="dimmed">
                  {t('staff.people.photo.afterSaving')}
                </Text>
              )}
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="services" pt="md">
            <ServicePicker tree={tree} ticked={services} onChange={setServices} />
          </Tabs.Panel>

          <Tabs.Panel value="stations" pt="md">
            <StationPicker types={types} chosen={chosenStations} onChange={setStations} />
          </Tabs.Panel>

          {seesRates && (
            <Tabs.Panel value="commission" pt="md">
              <CommissionRates person={person} categories={categories.data ?? []} tree={tree} />
            </Tabs.Panel>
          )}
          {seesRates && (
            <Tabs.Panel value="agreement" pt="md">
              <PayAgreements person={person} />
            </Tabs.Panel>
          )}
        </Tabs>

        <Group justify="flex-end">
          <Button variant="default" onClick={onDone}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" loading={create.isPending || update.isPending}>
            {person ? t('common.save') : t('common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
