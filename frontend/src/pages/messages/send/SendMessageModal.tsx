import {
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Chip,
  Group,
  Modal,
  Stack,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import {
  useMessagingSendCreate,
  useMessagingSendPreviewCreate,
} from '../../../api/generated/messaging/messaging'
import type { OfferRequest, SendPreview } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { formatMoney, formatPhone } from '../../../lib/format'
import { isSettingsVariable, type TemplateKind, VISIT_TEMPLATE_KINDS } from '../messaging'
import { messagesTabs } from '../tabs'

type Channel = 'sms' | 'email'
// An invitation needs the marketing consent, so a manual message never starts from its template.
type Choice = Exclude<TemplateKind, 'return_visit'> | 'none'

type Props = {
  opened: boolean
  onClose: () => void
  channel: Channel
  /** Who gets it: the visit's client, or the client of the card. */
  clientName: string
  bookingId?: number
  clientId?: number
  /** A freed time for a client from the waitlist (WL-4), who gets the message. */
  offer?: OfferRequest
}

/** "Wyślij SMS" / "Wyślij e-mail": a manual message from a visit, a client card or the waitlist. */
export function SendMessageModal(props: Props) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={props.opened}
      onClose={props.onClose}
      size="lg"
      title={t(`sendMessage.title.${props.channel}`, { name: props.clientName })}
    >
      {/* A new form each time it opens, so an old text never comes back. */}
      {props.opened && <SendForm {...props} />}
    </Modal>
  )
}

function SendForm({ onClose, channel, bookingId, clientId, offer }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const [choice, setChoice] = useState<Choice>(
    offer ? 'freed_time' : bookingId ? 'confirmation' : 'none',
  )
  const [subject, setSubject] = useState('')
  const [text, setText] = useState('')
  const [ignoreConsent, setIgnoreConsent] = useState(false)
  const [preview, setPreview] = useState<SendPreview>()
  const [error, setError] = useState<string>()
  const target = {
    booking: bookingId ?? null,
    client: clientId ?? null,
    offer: offer ?? null,
    channel,
  }
  const inline = { mutation: { meta: { errorHandledInline: true } } }
  // Two calls: TanStack runs the callbacks of a mutate() only for the latest call of a hook.
  const { mutate: fillTemplate } = useMessagingSendPreviewCreate(inline)
  const { mutate } = useMessagingSendPreviewCreate(inline)
  const send = useMessagingSendCreate(inline)

  // A template fills the editor; the person can change the text afterwards.
  useEffect(() => {
    if (choice === 'none') return
    fillTemplate(
      { data: { ...target, template: choice } },
      {
        onSuccess: (result) => {
          setSubject(result.subject)
          setText(result.text)
        },
      },
    )
    // Only a new choice of template fills the editor again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choice])

  const [typed] = useDebouncedValue(JSON.stringify([subject, text]), 300)
  useEffect(() => {
    const [typedSubject, typedText] = JSON.parse(typed) as [string, string]
    mutate(
      { data: { ...target, subject: typedSubject, text: typedText } },
      {
        onSuccess: (result) => {
          setPreview(result)
          setError(undefined)
        },
        onError: (problem) => {
          const found = apiErrorMessages(problem)
          setPreview(undefined)
          setError(found.fields.text ?? found.message ?? t('errors.generic'))
        },
      },
    )
    // The target is fixed while the window is open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed, mutate, t])

  const canIgnore = Boolean(preview?.consent_missing && me.permissions.includes('manage_messaging'))
  const empty = preview?.empty_variables ?? []
  const blocked = (Boolean(preview?.problem) && !(canIgnore && ignoreConsent)) || empty.length > 0

  const submit = () => {
    setError(undefined)
    send.mutate(
      { data: { ...target, subject, text, ignore_consent: canIgnore && ignoreConsent } },
      {
        onSuccess: (message) => {
          void queryClient.invalidateQueries({
            predicate: (query) => {
              const key = String(query.queryKey[0])
              return (
                key.startsWith('/api/messaging/') ||
                (offer !== undefined && key.startsWith('/api/waitlist/'))
              )
            },
          })
          notifications.show({
            color: message.status === 'sent' ? 'green' : 'orange',
            message:
              message.status === 'sent'
                ? t('sendMessage.sent', {
                    to: channel === 'sms' ? formatPhone(message.recipient) : message.recipient,
                  })
                : t('sendMessage.retrying'),
          })
          onClose()
        },
        onError: (problem) => {
          const found = apiErrorMessages(problem)
          setError(
            found.fields.text ??
              found.message ??
              Object.values(found.fields)[0] ??
              t('errors.generic'),
          )
        },
      },
    )
  }

  return (
    <Stack gap="sm">
      {preview?.to && (
        <Text size="sm" c="dimmed">
          {channel === 'sms' ? formatPhone(preview.to) : preview.to}
        </Text>
      )}
      {!offer && (
        <Stack gap={6}>
          <Text size="sm" fw={600}>
            {t('sendMessage.template')}
          </Text>
          <Chip.Group value={choice} onChange={(value) => setChoice(value as Choice)}>
            <Group gap={6}>
              {[...VISIT_TEMPLATE_KINDS, 'none' as const].map((kind) => (
                <Chip key={kind} value={kind} size="sm">
                  {kind === 'none' ? t('sendMessage.noTemplate') : t(`messaging.kinds.${kind}`)}
                </Chip>
              ))}
            </Group>
          </Chip.Group>
        </Stack>
      )}
      {channel === 'email' && (
        <TextInput
          label={t('messaging.templates.subject')}
          value={subject}
          onChange={(event) => setSubject(event.currentTarget.value)}
        />
      )}
      <Textarea
        label={t('messaging.templates.text')}
        autosize
        minRows={4}
        value={text}
        onChange={(event) => setText(event.currentTarget.value)}
      />
      {channel === 'sms' && preview?.sms && (
        <Group gap="sm">
          <Badge
            size="lg"
            variant="light"
            color={preview.sms.parts > 1 ? 'orange' : 'green'}
            tt="none"
          >
            {t('messaging.templates.count', {
              characters: preview.sms.characters,
              parts: preview.sms.parts,
              cost: formatMoney(preview.sms.cost),
            })}
          </Badge>
          {preview.sent_text !== text && (
            <Text size="xs" c="dimmed">
              {t('sendMessage.stripped')}
            </Text>
          )}
        </Group>
      )}
      {offer && (
        <Text size="sm" c="dimmed">
          {t('sendMessage.notHeld')}
        </Text>
      )}
      {empty.length > 0 && <EmptyVariables names={empty} />}
      {preview?.problem && (
        <Alert color={canIgnore ? 'orange' : 'red'} variant="light">
          <Stack gap={6}>
            <Text size="sm">{preview.problem}</Text>
            {canIgnore && (
              <Checkbox
                label={t('sendMessage.ignoreConsent')}
                checked={ignoreConsent}
                onChange={(event) => setIgnoreConsent(event.currentTarget.checked)}
              />
            )}
          </Stack>
        </Alert>
      )}
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end" gap="xs">
        <Button variant="default" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          onClick={submit}
          loading={send.isPending}
          disabled={!text.trim() || blocked || Boolean(error)}
        >
          {t(`sendMessage.send.${channel}`)}
        </Button>
      </Group>
    </Stack>
  )
}

/** Why the message cannot go yet: variables without a value, and where to fill them in. */
function EmptyVariables({ names }: { names: string[] }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const fromSettings = names.filter(isSettingsVariable)
  const others = names.filter((name) => !isSettingsVariable(name))
  const listed = (variables: string[]) => variables.map((name) => `{${name}}`).join(', ')
  return (
    <Alert color="orange" variant="light">
      <Stack gap={6}>
        {fromSettings.length > 0 && (
          <Text size="sm">
            {t('sendMessage.missingSettings', {
              names: fromSettings.map((name) => t(`messaging.salonData.${name}`)).join(', '),
              variables: listed(fromSettings),
            })}
          </Text>
        )}
        {fromSettings.length > 0 && me.permissions.includes('manage_messaging') && (
          <Anchor component={Link} to={messagesTabs.settings.path} size="sm" fw={600}>
            {t('sendMessage.openSettings')}
          </Anchor>
        )}
        {others.length > 0 && (
          <Text size="sm">{t('sendMessage.emptyVariables', { variables: listed(others) })}</Text>
        )}
      </Stack>
    </Alert>
  )
}
