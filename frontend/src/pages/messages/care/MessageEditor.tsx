import {
  Box,
  Button,
  Group,
  NumberInput,
  SegmentedControl,
  Select,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconTrash } from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import { useMessagingCareSetsPreviewCreate } from '../../../api/generated/messaging/messaging'
import type {
  CareMomentEnum,
  CarePreview,
  CarePreviewInputRequest,
} from '../../../api/generated/model'
import { CARE_VARIABLES, type Settings } from '../messaging'
import { SmsCounter } from '../SmsCounter'
import { VariableTextarea } from '../VariableTextarea'
import { type DraftMessage, MAX_DAYS, MAX_HOURS, MOMENTS, splitAdded } from './care'

type Props = {
  message: DraftMessage
  settings: Settings
  /** Another message of the set goes with the reminder; only one can. */
  reminderTaken: boolean
  errors: Record<string, string | undefined>
  onChange: (changes: Partial<DraftMessage>) => void
  onRemove: () => void
}

/** When one message goes and what it says. */
export function MessageEditor({
  message,
  settings,
  reminderTaken,
  errors,
  onChange,
  onRemove,
}: Props) {
  const { t } = useTranslation()
  const [shown, setShown] = useState<'sms' | 'email'>('sms')
  const withReminder = message.moment === 'with_reminder'
  const strip = settings.strip_diacritics
  const sms = useCarePreview(
    { moment: message.moment, channel: 'sms', subject: '', text: message.sms_text },
    strip,
  )
  const email = useCarePreview(
    {
      moment: message.moment,
      channel: 'email',
      subject: withReminder ? '' : message.email_subject,
      text: message.email_text,
    },
    strip,
  )

  return (
    <Stack>
      <Group align="flex-start" gap="sm">
        <Select
          label={t('care.moment')}
          style={{ flex: '1 1 220px' }}
          allowDeselect={false}
          value={message.moment}
          error={errors.moment}
          onChange={(value) => {
            const moment = value as CareMomentEnum
            // The usual start for each moment, when the number was never given.
            onChange({
              moment,
              ...(moment === 'before' && message.days === '' && { days: 7 }),
              ...(moment === 'after' && message.hours === '' && { hours: 0 }),
            })
          }}
          data={MOMENTS.map((value) => ({
            value,
            label: t(`care.moments.${value}`),
            disabled: value === 'with_reminder' && reminderTaken,
          }))}
        />
        {!withReminder && (
          <NumberInput
            key={message.moment}
            label={t(message.moment === 'before' ? 'care.days' : 'care.hours')}
            description={message.moment === 'after' ? t('care.hoursHint') : undefined}
            inputWrapperOrder={['label', 'input', 'description', 'error']}
            style={{ flex: '0 1 200px' }}
            min={message.moment === 'before' ? 1 : 0}
            max={message.moment === 'before' ? MAX_DAYS : MAX_HOURS}
            clampBehavior="none"
            allowDecimal={false}
            allowNegative={false}
            value={message.moment === 'before' ? message.days : message.hours}
            error={message.moment === 'before' ? errors.days : errors.hours}
            onChange={(value) => {
              const number = value === '' ? '' : Number(value)
              onChange(message.moment === 'before' ? { days: number } : { hours: number })
            }}
          />
        )}
      </Group>
      <Group align="flex-start" gap="lg">
        <Stack style={{ flex: '1 1 340px', minWidth: 0 }}>
          <VariableTextarea
            label={t('care.sms')}
            minRows={4}
            value={message.sms_text}
            error={errors.sms_text ?? sms.error}
            variables={CARE_VARIABLES}
            onChange={(sms_text) => onChange({ sms_text })}
          />
          {message.sms_text.trim() !== '' && (
            <div>
              <SmsCounter
                preview={sms.data}
                settings={settings}
                longestCase={t('care.longestCase')}
              />
              {withReminder && (
                <Text size="xs" c="dimmed" mt={4}>
                  {t('care.withReminder')}
                </Text>
              )}
            </div>
          )}
          {!withReminder && (
            <TextInput
              label={t('care.emailSubject')}
              maxLength={200}
              value={message.email_subject}
              error={errors.email_subject}
              onChange={(event) => onChange({ email_subject: event.currentTarget.value })}
            />
          )}
          <VariableTextarea
            label={t('care.email')}
            minRows={8}
            value={message.email_text}
            error={errors.email_text ?? email.error}
            variables={CARE_VARIABLES}
            onChange={(email_text) => onChange({ email_text })}
          />
        </Stack>
        <Stack gap="xs" style={{ flex: '1 1 260px', maxWidth: 420, minWidth: 0 }}>
          <Group justify="space-between">
            <Text size="sm" fw={500}>
              {t('care.preview')}
            </Text>
            <SegmentedControl
              size="xs"
              aria-label={t('care.preview')}
              value={shown}
              onChange={(value) => setShown(value as typeof shown)}
              data={[
                { value: 'sms', label: t('messaging.channels.sms') },
                { value: 'email', label: t('messaging.channels.email') },
              ]}
            />
          </Group>
          <PreviewBubble
            sample={(shown === 'sms' ? sms : email).data?.sample}
            withReminder={withReminder}
          />
          <Text size="xs" c="dimmed">
            {withReminder
              ? t('care.previewReminder')
              : t(`care.previewChannel.${settings.care_channel}`)}
          </Text>
        </Stack>
      </Group>
      <Button
        variant="subtle"
        color="red"
        leftSection={<IconTrash size={16} />}
        style={{ alignSelf: 'flex-start' }}
        onClick={onRemove}
      >
        {t('care.removeMessage')}
      </Button>
    </Stack>
  )
}

type BubbleProps = { sample: CarePreview['sample'] | undefined; withReminder: boolean }

function PreviewBubble({ sample, withReminder }: BubbleProps) {
  const { reminder, rest } =
    sample && withReminder
      ? splitAdded(sample.text, sample.added)
      : { reminder: sample?.text ?? '', rest: '' }
  return (
    <Box
      p="md"
      mih={80}
      bg="var(--mantine-color-default-hover)"
      style={{ borderRadius: 14, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}
    >
      {sample?.subject && (
        <Text size="sm" fw={600} mb="xs">
          {sample.subject}
        </Text>
      )}
      <Text size="sm" component="div">
        {reminder}
        {rest && <strong>{rest}</strong>}
      </Text>
    </Box>
  )
}

/** The text as it is sent, while it is typed. */
function useCarePreview(input: CarePreviewInputRequest, strip: boolean) {
  const { t } = useTranslation()
  // A string, so the same text does not count as a change on every render. `strip` is in it
  // because the result depends on the salon's setting.
  const [debounced] = useDebouncedValue(JSON.stringify({ input, strip }), 300)
  const [data, setData] = useState<CarePreview>()
  const [error, setError] = useState<string>()
  const { mutate } = useMessagingCareSetsPreviewCreate({
    mutation: { meta: { errorHandledInline: true } },
  })

  useEffect(() => {
    const { input: typed } = JSON.parse(debounced) as { input: CarePreviewInputRequest }
    mutate(
      { data: typed },
      {
        onSuccess: (result) => {
          setData(result)
          setError(undefined)
        },
        onError: (failure) => {
          const messages = apiErrorMessages(failure)
          setData(undefined)
          setError(
            messages.fields.text ?? messages.message ?? t('messaging.templates.previewFailed'),
          )
        },
      },
    )
  }, [debounced, mutate, t])

  return { data, error }
}
