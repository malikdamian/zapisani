import {
  Alert,
  Badge,
  Box,
  Button,
  Checkbox,
  Group,
  NavLink,
  Paper,
  SegmentedControl,
  Skeleton,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  getMessagingSettingsRetrieveQueryKey,
  getMessagingTemplatesListQueryKey,
  useMessagingSettingsPartialUpdate,
  useMessagingSettingsRetrieve,
  useMessagingTemplatesList,
  useMessagingTemplatesPartialUpdate,
  useMessagingTemplatesPreviewCreate,
} from '../../../api/generated/messaging/messaging'
import type { Preview } from '../../../api/generated/model'
import { formatMoney } from '../../../lib/format'
import {
  insertVariable,
  inUse,
  RESIGNATION,
  type Settings,
  type Template,
  TEMPLATE_KINDS,
  type TemplateKind,
  variablesOf,
} from '../messaging'
import { TestMessageModal } from '../TestMessageModal'

type Channel = 'sms' | 'email'

const KIND_COLORS: Record<TemplateKind, string> = {
  reminder: 'blue',
  after_visit: 'green',
  moved: 'orange',
  cancelled: 'red',
  confirmation: 'gray',
  freed_time: 'teal',
  return_visit: 'grape',
}

/** SMS i e-mail > Szablony (docs/mockups/step5/Szablony.dc.html). */
export function TemplatesPage() {
  const { t } = useTranslation()
  const templates = useMessagingTemplatesList()
  const settings = useMessagingSettingsRetrieve()
  const [kind, setKind] = useState<TemplateKind>('reminder')
  const [channel, setChannel] = useState<Channel>('sms')

  if (templates.isError || settings.isError) {
    return <Alert color="red">{t('messaging.loadFailed')}</Alert>
  }
  if (!templates.data || !settings.data) return <Skeleton h={520} />
  return (
    <TemplatesEditor
      templates={templates.data as Template[]}
      settings={settings.data as Settings}
      kind={kind}
      channel={channel}
      onKind={setKind}
      onChannel={setChannel}
    />
  )
}

type TemplatesEditorProps = {
  templates: Template[]
  settings: Settings
  kind: TemplateKind
  channel: Channel
  onKind: (kind: TemplateKind) => void
  onChannel: (channel: Channel) => void
}

function TemplatesEditor({
  templates,
  settings,
  kind,
  channel,
  onKind,
  onChannel,
}: TemplatesEditorProps) {
  const { t } = useTranslation()
  const when = useKindWhen(settings)
  const find = (k: TemplateKind, c: Channel) =>
    templates.find((template) => template.kind === k && template.channel === c)
  // The SMS with a freed time has no e-mail version.
  const shown = find(kind, channel) ? channel : 'sms'
  const template = find(kind, shown)

  return (
    <Group align="flex-start" gap="md" wrap="wrap">
      <Paper withBorder radius="md" p={6} w={{ base: '100%', sm: 260 }}>
        {TEMPLATE_KINDS.map((k) => {
          const on = templates.some((item) => item.kind === k && inUse(item, settings))
          return (
            <NavLink
              key={k}
              active={k === kind}
              onClick={() => onKind(k)}
              label={t(`messaging.kinds.${k}`)}
              description={when(k)}
              leftSection={<Badge circle size="xs" color={on ? KIND_COLORS[k] : 'gray.4'} />}
              styles={{ root: { borderRadius: 8 } }}
            />
          )
        })}
      </Paper>
      {template && (
        // A new editor for each template, so unsaved text never moves to another one.
        <Editor
          key={`${template.id}-${template.text}-${template.subject}`}
          template={template}
          other={find(kind, shown === 'sms' ? 'email' : 'sms')}
          settings={settings}
          channel={shown}
          onChannel={onChannel}
        />
      )}
    </Group>
  )
}

/** When a kind of message goes, for the list and the editor. */
function useKindWhen(settings: Settings): (kind: TemplateKind) => string {
  const { t } = useTranslation()
  return (kind) => {
    if (kind === 'reminder') {
      const timing: string = t(`messaging.when.reminderTimings.${settings.reminder_timing}`)
      const channel: string = t(`messaging.channels.${settings.reminder_channel}`)
      return t('messaging.when.reminder', { timing, channel })
    }
    if (kind === 'after_visit') {
      return settings.after_visit_mode === 'hours_after'
        ? t('messaging.when.afterHours', { count: settings.after_visit_hours })
        : t(`messaging.when.after_${settings.after_visit_mode}`)
    }
    if (kind === 'return_visit') {
      return settings.return_enabled
        ? t('messaging.when.return', {
            count: settings.return_lead_days,
            time: settings.return_send_time.slice(0, 5),
          })
        : t('messaging.when.returnOff')
    }
    return t(`messaging.when.${kind}`)
  }
}

type EditorProps = {
  template: Template
  other: Template | undefined
  settings: Settings
  channel: Channel
  onChannel: (channel: Channel) => void
}

function Editor({ template, other, settings, channel, onChannel }: EditorProps) {
  const { t } = useTranslation()
  const when = useKindWhen(settings)
  const queryClient = useQueryClient()
  const [text, setText] = useState(template.text)
  const [subject, setSubject] = useState(template.subject)
  const [testing, setTesting] = useState(false)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const refreshTemplates = () =>
    queryClient.invalidateQueries({ queryKey: getMessagingTemplatesListQueryKey() })
  const save = useMessagingTemplatesPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        void refreshTemplates()
        notifications.show({ color: 'green', message: t('messaging.templates.saved') })
      },
    },
  })
  const toggle = useMessagingTemplatesPartialUpdate({ mutation: { onSuccess: refreshTemplates } })
  const updateSettings = useMessagingSettingsPartialUpdate({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getMessagingSettingsRetrieveQueryKey(), saved),
    },
  })
  const isReturn = template.kind === 'return_visit'
  const preview = usePreview(template.kind, channel, subject, text, settings.strip_diacritics)
  const errors = apiErrorMessages(save.error)
  const enabled = inUse(template, settings) || Boolean(other?.is_enabled)
  const dirty = text !== template.text || subject !== template.subject

  const setEnabled = (on: boolean) => {
    // The invitation has one switch, the same as in Ustawienia.
    if (isReturn) {
      updateSettings.mutate({ data: { return_enabled: on } })
      if (template.is_enabled) return
    }
    for (const item of [template, other]) {
      if (item) toggle.mutate({ id: item.id, data: { is_enabled: on } })
    }
  }
  const insert = (variable: string) => {
    const field = textarea.current
    const result = insertVariable(
      text,
      variable,
      field?.selectionStart ?? text.length,
      field?.selectionEnd ?? text.length,
    )
    setText(result.text)
    requestAnimationFrame(() => {
      field?.focus()
      field?.setSelectionRange(result.cursor, result.cursor)
    })
  }

  return (
    <>
      <Paper withBorder radius="md" p="md" style={{ flex: '1 1 480px', minWidth: 0 }}>
        <Stack gap="sm">
          <Group gap="sm" wrap="wrap">
            <Title order={3} size="h4" style={{ flex: 1 }}>
              {t(`messaging.kinds.${template.kind}`)}
            </Title>
            {other && (
              <SegmentedControl
                size="xs"
                value={channel}
                onChange={(value) => onChannel(value as Channel)}
                data={[
                  { value: 'sms', label: 'SMS' },
                  { value: 'email', label: t('messaging.channels.email') },
                ]}
              />
            )}
            <Switch
              label={t('messaging.templates.enabled')}
              checked={enabled}
              disabled={toggle.isPending || updateSettings.isPending}
              onChange={(event) => setEnabled(event.currentTarget.checked)}
            />
          </Group>
          <Text size="sm" c="dimmed">
            {t('messaging.templates.when', {
              when: when(template.kind as TemplateKind),
              from: settings.quiet_hours_start.slice(0, 5),
              until: settings.quiet_hours_end.slice(0, 5),
            })}
          </Text>
          {channel === 'email' && (
            <TextInput
              label={t('messaging.templates.subject')}
              value={subject}
              onChange={(event) => setSubject(event.currentTarget.value)}
            />
          )}
          <Textarea
            ref={textarea}
            label={t('messaging.templates.text')}
            autosize
            minRows={channel === 'email' ? 8 : 4}
            value={text}
            error={errors.fields.text}
            onChange={(event) => setText(event.currentTarget.value)}
          />
          {isReturn && (
            <Text size="sm" c="dimmed">
              {t('messaging.templates.lastLine', { line: RESIGNATION })}
            </Text>
          )}
          <Group gap={6}>
            <Text size="xs" c="dimmed">
              {t('messaging.templates.insert')}
            </Text>
            {variablesOf(template.kind).map((variable) => (
              <Button
                key={variable}
                size="compact-xs"
                radius="xl"
                variant="light"
                onClick={() => insert(variable)}
              >
                {`{${variable}}`}
              </Button>
            ))}
          </Group>
          {channel === 'sms' && (
            <SmsCounter
              preview={preview.data}
              settings={settings}
              longestCase={t(
                isReturn
                  ? 'messaging.templates.longestCase.service'
                  : 'messaging.templates.longestCase.visit',
              )}
              onStrip={(strip) => updateSettings.mutate({ data: { strip_diacritics: strip } })}
            />
          )}
          {(preview.error ?? errors.message) && (
            <Alert color="orange" p="xs">
              {preview.error ?? errors.message}
            </Alert>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setTesting(true)}>
              {t(channel === 'sms' ? 'messaging.test.titleSms' : 'messaging.test.titleEmail')}
            </Button>
            <Button
              loading={save.isPending}
              disabled={!dirty || Boolean(preview.error)}
              onClick={() => save.mutate({ id: template.id, data: { text, subject } })}
            >
              {t('messaging.templates.save')}
            </Button>
          </Group>
        </Stack>
      </Paper>
      <PhonePreview channel={channel} preview={preview.data} settings={settings} />
      {testing && (
        <TestMessageModal
          channel={channel}
          kind={template.kind}
          subject={subject}
          text={text}
          onClose={() => setTesting(false)}
        />
      )}
    </>
  )
}

/** The text as it is sent, for the sample and the longest case, while it is typed. */
function usePreview(
  kind: Template['kind'],
  channel: Channel,
  subject: string,
  text: string,
  strip: boolean,
) {
  const { t } = useTranslation()
  // A string, so the same texts do not count as a change on every render. `strip` is in it
  // because the result depends on the salon's setting.
  const [debounced] = useDebouncedValue(JSON.stringify([kind, channel, subject, text, strip]), 300)
  const [data, setData] = useState<Preview>()
  const [error, setError] = useState<string>()
  const { mutate } = useMessagingTemplatesPreviewCreate({
    mutation: { meta: { errorHandledInline: true } },
  })

  useEffect(() => {
    const [previewKind, previewChannel, previewSubject, previewText] = JSON.parse(debounced) as [
      Template['kind'],
      Channel,
      string,
      string,
    ]
    mutate(
      {
        data: {
          kind: previewKind,
          channel: previewChannel,
          subject: previewSubject,
          text: previewText,
        },
      },
      {
        onSuccess: (result) => {
          setData(result)
          setError(undefined)
        },
        onError: (failure) => {
          const messages = apiErrorMessages(failure)
          // A text that cannot be saved has no length or cost to show.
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

type CounterProps = {
  preview: Preview | undefined
  settings: Settings
  /** What makes the longest text, e.g. "długie imię i dwie usługi". */
  longestCase: string
  onStrip: (strip: boolean) => void
}

function SmsCounter({ preview, settings, longestCase, onStrip }: CounterProps) {
  const { t } = useTranslation()
  const sample = preview?.sample.sms
  const longest = preview?.longest.sms
  const warning = !sample
    ? undefined
    : !settings.strip_diacritics && sample.parts > 1
      ? t('messaging.templates.polishLetters', { count: sample.parts })
      : longest && longest.parts > 1
        ? t('messaging.templates.longest', { count: longest.parts })
        : undefined

  return (
    <Stack gap={6}>
      {sample && (
        <Group gap="sm">
          <Badge size="lg" variant="light" color={sample.parts > 1 ? 'orange' : 'green'} tt="none">
            {t('messaging.templates.count', {
              characters: sample.characters,
              parts: sample.parts,
              cost: formatMoney(sample.cost),
            })}
          </Badge>
          {longest && (
            <Text size="sm" c="dimmed">
              {t('messaging.templates.longestCount', {
                longest: longestCase,
                characters: longest.characters,
                parts: longest.parts,
              })}
            </Text>
          )}
        </Group>
      )}
      <Checkbox
        size="xs"
        label={t('messaging.templates.strip')}
        checked={settings.strip_diacritics}
        onChange={(event) => onStrip(event.currentTarget.checked)}
      />
      {sample && sample.unicode_characters.length > 0 && (
        <Text size="xs" c="orange.8">
          {t('messaging.templates.unicode', { characters: sample.unicode_characters.join(' ') })}
        </Text>
      )}
      {warning && (
        <Alert color="orange" p="xs">
          {warning}
        </Alert>
      )}
    </Stack>
  )
}

type PhoneProps = { channel: Channel; preview: Preview | undefined; settings: Settings }

function PhonePreview({ channel, preview, settings }: PhoneProps) {
  const { t } = useTranslation()
  const sample = preview?.sample
  return (
    <Stack gap={6} align="center" w={300} visibleFrom="md">
      <Text size="xs" c="dimmed">
        {t('messaging.templates.previewTitle')}
      </Text>
      <Box
        w={280}
        h={520}
        p={12}
        style={{ borderRadius: 36, background: 'var(--mantine-color-dark-8)' }}
      >
        <Stack
          h="100%"
          gap="xs"
          p="md"
          style={{ borderRadius: 26, background: 'var(--mantine-color-gray-1)', overflow: 'auto' }}
        >
          <Text ta="center" size="xs" fw={600} c="dimmed">
            {channel === 'sms'
              ? settings.sms_sender || t('messaging.templates.testSender')
              : settings.email_sender}
          </Text>
          {channel === 'email' && sample?.subject && (
            <Paper radius="md" p="xs">
              <Text size="sm" fw={600}>
                {sample.subject}
              </Text>
            </Paper>
          )}
          {sample && (
            <Paper
              radius="lg"
              p="sm"
              maw="92%"
              bg={channel === 'sms' ? 'gray.3' : 'white'}
              style={{ whiteSpace: 'pre-wrap' }}
            >
              <Text size="sm">{sample.text}</Text>
            </Paper>
          )}
        </Stack>
      </Box>
    </Stack>
  )
}
