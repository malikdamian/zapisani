import { Alert, Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  useMessagingCampaignsTestCreate,
  useMessagingTestCreate,
} from '../../api/generated/messaging/messaging'
import type { MessageTemplate, TestMessage } from '../../api/generated/model'
import { useCurrentUser } from '../../auth/useMe'
import { formatPhone } from '../../lib/format'

// The number of the last test, so the next one does not ask again.
const PHONE_KEY = 'zapisani.messaging.testPhone'

type Props = {
  channel: 'sms' | 'email'
  /** The template being edited; without it a short test text goes. */
  kind?: MessageTemplate['kind']
  subject?: string
  text?: string
  /** A saved promotion to try out, instead of the texts above. */
  campaign?: number
  onClose: () => void
}

/** "Wyślij próbny SMS / e-mail": the text with the sample visit, to the person's own phone or
 * e-mail address. */
export function TestMessageModal({
  channel,
  kind,
  subject = '',
  text = '',
  campaign,
  onClose,
}: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const [phone, setPhone] = useState(() => localStorage.getItem(PHONE_KEY) ?? '')
  const options = {
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (sent: TestMessage) => {
        if (channel === 'sms') localStorage.setItem(PHONE_KEY, phone)
        notifications.show({
          color: 'green',
          message: t('messaging.test.sent', {
            to: channel === 'sms' ? formatPhone(sent.to) : sent.to,
          }),
        })
        onClose()
      },
    },
  }
  const sendText = useMessagingTestCreate(options)
  const sendCampaign = useMessagingCampaignsTestCreate(options)
  const send = campaign === undefined ? sendText : sendCampaign
  const errors = apiErrorMessages(send.error)

  return (
    <Modal
      opened
      onClose={onClose}
      title={t(channel === 'sms' ? 'messaging.test.titleSms' : 'messaging.test.titleEmail')}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault()
          if (campaign === undefined) {
            sendText.mutate({ data: { kind, channel, subject, text, phone } })
          } else {
            sendCampaign.mutate({ id: campaign, data: { phone } })
          }
        }}
      >
        <Stack>
          {channel === 'sms' ? (
            <TextInput
              label={t('messaging.test.phone')}
              description={t('messaging.test.phoneHint')}
              type="tel"
              autoComplete="tel"
              data-autofocus
              value={phone}
              error={errors.fields.phone}
              onChange={(event) => setPhone(event.currentTarget.value)}
            />
          ) : (
            <Text size="sm">{t('messaging.test.emailTo', { email: me.email })}</Text>
          )}
          {(errors.message || errors.fields.text) && (
            <Alert color="red">{errors.message ?? errors.fields.text}</Alert>
          )}
          <Text size="xs" c="dimmed">
            {t(channel === 'sms' ? 'messaging.test.costNote' : 'messaging.test.sampleNote')}
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" loading={send.isPending}>
              {t('messaging.test.send')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
