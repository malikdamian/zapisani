import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Chip,
  Group,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { TimeInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import {
  getMessagingSettingsRetrieveQueryKey,
  useMessagingSettingsPartialUpdate,
  useMessagingSettingsRetrieve,
  useMessagingStatusRetrieve,
  useMessagingTemplatesList,
} from '../../../api/generated/messaging/messaging'
import type {
  AfterVisitModeEnum,
  PatchedMessagingSettingsRequest,
} from '../../../api/generated/model'
import { useServicesList } from '../../../api/generated/services/services'
import { formatMoney } from '../../../lib/format'
import {
  LONG_REVIEW_LINK,
  messageTime,
  missingData,
  REMINDER_TIMINGS,
  reminderExample,
  type Settings,
  type Template,
} from '../messaging'
import { messagesTabs } from '../tabs'
import { TestMessageModal } from '../TestMessageModal'

const AFTER_VISIT_MODES: AfterVisitModeEnum[] = ['off', 'after_checkout', 'hours_after']

/** SMS i e-mail > Ustawienia (docs/mockups/step5/Ustawienia.dc.html). */
export function MessagingSettingsPage() {
  const settings = useMessagingSettingsRetrieve()
  const { t } = useTranslation()

  if (settings.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('messaging.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void settings.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (!settings.data) return <Skeleton h={480} />
  // A new form for the saved values, so a save starts from what the server keeps.
  return <SettingsForm key={JSON.stringify(settings.data)} saved={settings.data as Settings} />
}

function SettingsForm({ saved }: { saved: Settings }) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)') ?? false
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState(saved)
  const [testChannel, setTestChannel] = useState<'sms' | 'email' | null>(null)
  const update = useMessagingSettingsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (data) => {
        queryClient.setQueryData(getMessagingSettingsRetrieveQueryKey(), data)
        notifications.show({ color: 'green', message: t('messaging.settings.saved') })
      },
    },
  })
  const errors = apiErrorMessages(update.error)
  const set = (changes: Partial<Settings>) => setDraft({ ...draft, ...changes })
  const changed = Object.fromEntries(
    Object.entries(draft).filter(([key, value]) => saved[key as keyof Settings] !== value),
  ) as PatchedMessagingSettingsRequest

  const example = reminderExample(draft.reminder_timing, {
    start: draft.quiet_hours_start,
    end: draft.quiet_hours_end,
  })

  return (
    <Stack>
      {errors.message && <Alert color="red">{errors.message}</Alert>}
      <MissingDataAlert settings={saved} />
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md" style={{ alignItems: 'start' }}>
        <Stack>
          <Card title={t('messaging.settings.reminder.title')}>
            <Switch
              label={t('messaging.settings.reminder.enabled')}
              checked={draft.reminders_enabled}
              onChange={(event) => set({ reminders_enabled: event.currentTarget.checked })}
            />
            <Chip.Group
              value={draft.reminder_timing}
              onChange={(value) => set({ reminder_timing: value as typeof draft.reminder_timing })}
            >
              <Group gap="xs">
                {REMINDER_TIMINGS.map((timing) => (
                  <Chip key={timing} value={timing} disabled={!draft.reminders_enabled}>
                    {t(`messaging.timings.${timing}`)}
                  </Chip>
                ))}
              </Group>
            </Chip.Group>
            <Alert color={draft.reminders_enabled ? 'brand' : 'gray'} variant="light" p="xs">
              {draft.reminders_enabled
                ? t(
                    example.moved
                      ? 'messaging.settings.reminder.exampleQuiet'
                      : 'messaging.settings.reminder.example',
                    {
                      visit: messageTime(example.visit),
                      reminder: messageTime(example.reminder),
                      due: messageTime(example.due),
                    },
                  )
                : t('messaging.settings.reminder.off')}
            </Alert>
            <Text size="xs" c="dimmed">
              {t('messaging.settings.reminder.rules')}{' '}
              {t(`messaging.settings.reminder.channel.${draft.reminder_channel}`)}
            </Text>
          </Card>

          <Card title={t('messaging.settings.after.title')}>
            <SegmentedControl
              w={isPhone ? '100%' : 'fit-content'}
              orientation={isPhone ? 'vertical' : 'horizontal'}
              value={draft.after_visit_mode}
              onChange={(value) => set({ after_visit_mode: value as AfterVisitModeEnum })}
              data={AFTER_VISIT_MODES.map((mode) => ({
                value: mode,
                label: t(`messaging.afterModes.${mode}`),
              }))}
            />
            {draft.after_visit_mode === 'hours_after' && (
              <NumberInput
                label={t('messaging.settings.after.hours')}
                w={200}
                min={1}
                max={72}
                allowDecimal={false}
                suffix=" h"
                value={draft.after_visit_hours}
                error={errors.fields.after_visit_hours}
                onChange={(value) => set({ after_visit_hours: Number(value) || 1 })}
              />
            )}
            <Group gap="xs" align="center">
              <Checkbox
                label={t('messaging.settings.after.limit')}
                checked={draft.after_visit_min_days > 0}
                disabled={draft.after_visit_mode === 'off'}
                onChange={(event) =>
                  set({ after_visit_min_days: event.currentTarget.checked ? 30 : 0 })
                }
              />
              <NumberInput
                aria-label={t('messaging.settings.after.limitDays')}
                w={90}
                min={1}
                max={365}
                allowDecimal={false}
                suffix={` ${t('messaging.settings.after.days')}`}
                value={draft.after_visit_min_days || ''}
                disabled={draft.after_visit_mode === 'off' || draft.after_visit_min_days === 0}
                error={errors.fields.after_visit_min_days}
                onChange={(value) => set({ after_visit_min_days: Number(value) || 1 })}
              />
            </Group>
            <Text size="xs" c="dimmed">
              {t(
                draft.after_visit_mode === 'off'
                  ? 'messaging.settings.after.offNote'
                  : 'messaging.settings.after.note',
              )}
            </Text>
          </Card>

          <CareCard draft={draft} set={set} errors={errors.fields} />

          <ReturnCard draft={draft} set={set} errors={errors.fields} />

          <Card title={t('messaging.settings.campaigns.title')}>
            <Group gap="xs" align="center">
              <Checkbox
                label={t('messaging.settings.campaigns.limit')}
                checked={draft.campaign_min_days > 0}
                onChange={(event) =>
                  set({ campaign_min_days: event.currentTarget.checked ? 14 : 0 })
                }
              />
              <NumberInput
                aria-label={t('messaging.settings.after.limitDays')}
                w={90}
                min={1}
                max={365}
                allowDecimal={false}
                suffix={` ${t('messaging.settings.after.days')}`}
                value={draft.campaign_min_days || ''}
                disabled={draft.campaign_min_days === 0}
                error={errors.fields.campaign_min_days}
                onChange={(value) => set({ campaign_min_days: Number(value) || 1 })}
              />
            </Group>
            <Text size="xs" c="dimmed">
              {t('messaging.settings.campaigns.note')}
            </Text>
          </Card>

          <Card title={t('messaging.settings.sending.title')}>
            <Switch
              label={t('messaging.settings.sending.strip')}
              description={t(
                draft.strip_diacritics
                  ? 'messaging.settings.sending.stripOn'
                  : 'messaging.settings.sending.stripOff',
              )}
              checked={draft.strip_diacritics}
              onChange={(event) => set({ strip_diacritics: event.currentTarget.checked })}
            />
            <Group gap="sm" align="flex-end">
              <TimeInput
                label={t('messaging.settings.sending.quietFrom')}
                w={120}
                value={draft.quiet_hours_start.slice(0, 5)}
                error={errors.fields.quiet_hours_start}
                onChange={(event) => set({ quiet_hours_start: event.currentTarget.value })}
              />
              <TimeInput
                label={t('messaging.settings.sending.quietUntil')}
                w={120}
                value={draft.quiet_hours_end.slice(0, 5)}
                error={errors.fields.quiet_hours_end}
                onChange={(event) => set({ quiet_hours_end: event.currentTarget.value })}
              />
            </Group>
            <NumberInput
              label={t('messaging.settings.sending.price')}
              description={t('messaging.settings.sending.priceHint')}
              w={260}
              min={0}
              decimalScale={2}
              decimalSeparator=","
              suffix=" zł"
              value={Number(draft.sms_part_price)}
              error={errors.fields.sms_part_price}
              onChange={(value) => set({ sms_part_price: String(value || 0) })}
            />
          </Card>
        </Stack>

        <Stack>
          <SalonDataCard draft={draft} set={set} errors={errors.fields} />
          <ConnectionsCard partPrice={saved.sms_part_price} onTest={setTestChannel} />
          <Group justify="flex-end">
            <Button
              loading={update.isPending}
              disabled={Object.keys(changed).length === 0}
              onClick={() => update.mutate({ data: changed })}
            >
              {t('messaging.settings.save')}
            </Button>
          </Group>
        </Stack>
      </SimpleGrid>
      {testChannel && (
        <TestMessageModal channel={testChannel} onClose={() => setTestChannel(null)} />
      )}
    </Stack>
  )
}

/** Which messages do not go because the salon's data in their templates is empty. */
function MissingDataAlert({ settings }: { settings: Settings }) {
  const { t } = useTranslation()
  const templates = useMessagingTemplatesList()
  const missing = missingData((templates.data ?? []) as Template[], settings)
  if (missing.length === 0) return null
  return (
    <Alert color="orange" title={t('messaging.settings.missing.title')}>
      {missing.map(({ variable, kinds }) => (
        <Text key={variable} size="sm">
          {t('messaging.settings.missing.line', {
            name: t(`messaging.salonData.${variable}`),
            kinds: kinds.map((kind) => t(`messaging.kinds.${kind}`)).join(', '),
          })}
        </Text>
      ))}
    </Alert>
  )
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Paper withBorder p="md" radius="md">
      <Stack gap="sm">
        <Title order={3} size="h4">
          {title}
        </Title>
        {children}
      </Stack>
    </Paper>
  )
}

type CardProps = {
  draft: Settings
  set: (changes: Partial<Settings>) => void
  errors: Record<string, string>
}

const CARE_CHANNELS = ['sms_or_email', 'sms', 'email'] as const

/** How the advice goes; its texts are in Zalecenia. */
function CareCard({ draft, set, errors }: CardProps) {
  const { t } = useTranslation()
  return (
    <Card title={t('care.settings.title')}>
      <Group gap="sm" align="flex-end">
        <Select
          label={t('care.settings.channel')}
          w={260}
          allowDeselect={false}
          value={draft.care_channel}
          error={errors.care_channel}
          onChange={(value) => value && set({ care_channel: value as Settings['care_channel'] })}
          data={CARE_CHANNELS.map((value) => ({
            value,
            label: t(`messaging.channels.${value}`),
          }))}
        />
        <TimeInput
          label={t('care.settings.time')}
          w={120}
          value={draft.care_send_time.slice(0, 5)}
          error={errors.care_send_time}
          onChange={(event) => set({ care_send_time: event.currentTarget.value })}
        />
      </Group>
      <Text size="xs" c="dimmed">
        {t('care.settings.note')}{' '}
        <Anchor component={Link} to={messagesTabs.care.path} size="xs" fw={600}>
          {t('care.settings.open')}
        </Anchor>
      </Text>
    </Card>
  )
}

/** "SMS: czas na kolejną wizytę" (RET-6, mockup "UstawieniaPowrotow"). */
function ReturnCard({ draft, set, errors }: CardProps) {
  const { t } = useTranslation()
  const services = useServicesList()
  const active = (services.data ?? []).filter((service) => !service.is_archived)
  const withInterval = active.filter((service) => service.return_weeks).length
  return (
    <Card title={t('messaging.settings.returns.title')}>
      <Switch
        label={t('messaging.settings.returns.enabled')}
        description={[
          t('messaging.settings.returns.who'),
          draft.campaign_min_days > 0 &&
            t('messaging.settings.returns.limit', { count: draft.campaign_min_days }),
        ]
          .filter(Boolean)
          .join(' ')}
        checked={draft.return_enabled}
        onChange={(event) => set({ return_enabled: event.currentTarget.checked })}
      />
      <Group gap="sm" align="flex-end">
        <NumberInput
          label={t('messaging.settings.returns.lead')}
          w={200}
          min={0}
          max={28}
          allowDecimal={false}
          value={draft.return_lead_days}
          error={errors.return_lead_days}
          onChange={(value) => set({ return_lead_days: Number(value) || 0 })}
        />
        <TimeInput
          label={t('messaging.settings.returns.time')}
          w={120}
          value={draft.return_send_time.slice(0, 5)}
          error={errors.return_send_time}
          onChange={(event) => set({ return_send_time: event.currentTarget.value })}
        />
      </Group>
      <Text size="xs" c="dimmed">
        {t('messaging.settings.returns.leadNote')}
      </Text>
      {services.data && (
        <Text size="sm">
          {t('messaging.settings.returns.services', {
            number: withInterval,
            total: active.length,
          })}{' '}
          <Anchor component={Link} to="/services/price-list" size="sm" fw={600}>
            {t('clients.due.setIntervals')}
          </Anchor>
        </Text>
      )}
    </Card>
  )
}

function SalonDataCard({ draft, set, errors }: CardProps) {
  const { t } = useTranslation()
  const status = useMessagingStatusRetrieve()
  const sms = status.data?.sms
  const senderStatus = sms && draft.sms_sender === sms.sender ? sms : null
  const label = (text: string, variable: string) => (
    <>
      {text}{' '}
      <Text span c="dimmed" fw={400} size="sm">
        {`{${variable}}`}
      </Text>
    </>
  )

  return (
    <Card title={t('messaging.settings.data.title')}>
      <TextInput
        label={t('messaging.settings.data.sender')}
        description={t(
          senderStatus?.sender_status === 'active'
            ? 'messaging.settings.data.senderActiveHint'
            : 'messaging.settings.data.senderHint',
        )}
        maxLength={11}
        w={{ base: '100%', sm: 320 }}
        value={draft.sms_sender}
        error={errors.sms_sender}
        onChange={(event) => set({ sms_sender: event.currentTarget.value })}
        rightSectionWidth={110}
        rightSection={
          senderStatus?.sender_status && (
            <Badge
              size="sm"
              variant="light"
              color={senderStatus.sender_status === 'active' ? 'green' : 'orange'}
            >
              {t(`messaging.senderStatus.${senderStatus.sender_status}`)}
            </Badge>
          )
        }
      />
      <TextInput
        label={label(t('messaging.settings.data.phone'), 'telefon_salonu')}
        value={draft.salon_phone}
        error={errors.salon_phone}
        onChange={(event) => set({ salon_phone: event.currentTarget.value })}
      />
      <TextInput
        label={label(t('messaging.settings.data.address'), 'adres_salonu')}
        value={draft.salon_address}
        error={errors.salon_address}
        onChange={(event) => set({ salon_address: event.currentTarget.value })}
      />
      <TextInput
        label={t('messaging.settings.data.emailSenderName')}
        description={t('messaging.settings.data.emailSenderNameHint', {
          sender: draft.email_sender,
        })}
        maxLength={100}
        value={draft.email_sender_name}
        error={errors.email_sender_name}
        onChange={(event) => set({ email_sender_name: event.currentTarget.value })}
      />
      <TextInput
        type="email"
        label={t('messaging.settings.data.emailReplyTo')}
        description={t('messaging.settings.data.emailReplyToHint')}
        value={draft.email_reply_to}
        error={errors.email_reply_to}
        onChange={(event) => set({ email_reply_to: event.currentTarget.value })}
      />
      <TextInput
        label={label(t('messaging.settings.data.reviewLink'), 'link_opinii')}
        description={t('messaging.settings.data.reviewLinkHint')}
        value={draft.review_link}
        error={
          errors.review_link ??
          (draft.review_link.length > LONG_REVIEW_LINK
            ? t('messaging.settings.data.reviewLinkLong', { count: draft.review_link.length })
            : undefined)
        }
        styles={
          draft.review_link.length > LONG_REVIEW_LINK && !errors.review_link
            ? { error: { color: 'var(--mantine-color-orange-8)' } }
            : undefined
        }
        onChange={(event) => set({ review_link: event.currentTarget.value })}
      />
    </Card>
  )
}

type ConnectionsProps = { partPrice: string; onTest: (channel: 'sms' | 'email') => void }

function ConnectionsCard({ partPrice, onTest }: ConnectionsProps) {
  const { t } = useTranslation()
  const status = useMessagingStatusRetrieve()
  const sms = status.data?.sms
  const email = status.data?.email

  const smsLine = !sms
    ? ''
    : sms.mode === 'test'
      ? t('messaging.connections.smsTest')
      : sms.connected
        ? t('messaging.connections.smsConnected', {
            balance: formatMoney(sms.balance ?? 0),
            count: Number(partPrice) > 0 ? Math.floor(Number(sms.balance) / Number(partPrice)) : 0,
          })
        : t('messaging.connections.smsFailed', { error: sms.error })

  return (
    <Card title={t('messaging.connections.title')}>
      {status.isPending ? (
        <Skeleton h={60} />
      ) : (
        <>
          <Connection
            name="SMSAPI"
            ok={Boolean(sms?.connected)}
            warn={sms?.mode === 'test'}
            line={smsLine}
            action={t('messaging.connections.testSms')}
            onTest={() => onTest('sms')}
          />
          <Connection
            name={t('messaging.connections.email')}
            ok={email?.mode === 'smtp'}
            warn={email?.mode === 'test'}
            line={
              email?.mode === 'smtp'
                ? t('messaging.connections.emailConnected', { sender: email.sender })
                : t('messaging.connections.emailTest')
            }
            action={t('messaging.connections.testEmail')}
            onTest={() => onTest('email')}
          />
        </>
      )}
      <Text size="xs" c="dimmed">
        {t('messaging.connections.note')}
      </Text>
    </Card>
  )
}

type ConnectionProps = {
  name: string
  ok: boolean
  warn: boolean
  line: string
  action: string
  onTest: () => void
}

function Connection({ name, ok, warn, line, action, onTest }: ConnectionProps) {
  const color = ok ? 'green' : warn ? 'orange' : 'red'
  return (
    <Group gap="sm" wrap="nowrap">
      <Badge circle size="xs" color={color} aria-hidden />
      <Stack gap={0} style={{ flex: 1 }}>
        <Text fw={600}>{name}</Text>
        <Text size="xs" c="dimmed">
          {line}
        </Text>
      </Stack>
      <Button variant="default" size="xs" onClick={onTest}>
        {action}
      </Button>
    </Group>
  )
}
