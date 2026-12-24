import { Alert, Anchor, Button, Loader, Modal, Paper, Stack, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconQrcode, IconSignature } from '@tabler/icons-react'
import { QRCodeSVG } from 'qrcode.react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import { useBookingsFormsHandOver } from '../../../api/generated/bookings/bookings'
import type { Booking, VisitForms } from '../../../api/generated/model'
import { lockDevice } from '../../../auth/deviceLock'
import { useCurrentUser } from '../../../auth/useMe'
import { formatHour } from '../../../lib/format'
import { clientName } from '../../clients/clients'
import { codeState, TOUCH, unlockHint } from './formState'
import type { FormCode } from './useFormCode'

type Props = {
  booking: Booking
  forms: VisitForms
  code: FormCode
  opened: boolean
  onClose: () => void
}

/** Where the client signs: on her phone or on this device (WizytaKarta.dc.html). */
export function HandOverModal({ booking, forms, code, opened, onClose }: Props) {
  const { t } = useTranslation()
  const touch = useMediaQuery(TOUCH)
  const state = codeState(code.shown, forms)
  const signed = opened && state === 'signed'

  useEffect(() => {
    if (!signed) return
    notifications.show({ color: 'green', message: t('visitForms.handOver.signed') })
    onClose()
  }, [signed, onClose, t])

  const ways = [
    <PhoneWay key="phone" forms={forms} code={code} state={state} />,
    <DeviceWay key="device" booking={booking.id} forms={forms} />,
  ]
  return (
    <Modal opened={opened} onClose={onClose} title={t('visitForms.handOver.title')} size="md">
      <Stack gap="md">
        <Text c="dimmed" size="sm">
          {[clientName(booking.client_info), forms.needed.map((form) => form.name).join(', ')]
            .filter(Boolean)
            .join(' · ')}
        </Text>
        {forms.missing_salon_data.length > 0 ? (
          <SalonDataMissing names={forms.missing_salon_data} />
        ) : touch ? (
          ways.reverse()
        ) : (
          ways
        )}
      </Stack>
    </Modal>
  )
}

/** A signed form stays as it is, so nobody signs one with a gap in the privacy notice. */
function SalonDataMissing({ names }: { names: VisitForms['missing_salon_data'] }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  return (
    <Alert color="orange" title={t('visitForms.handOver.missing.title')}>
      <Stack gap="xs">
        <Text size="sm">
          {t('visitForms.handOver.missing.text', {
            names: names.map((name) => t(`forms.placeholders.${name}`)).join(', '),
          })}
        </Text>
        {me.permissions.includes('manage_messaging') ? (
          <Anchor component={Link} to="/messages/settings" size="sm">
            {t('visitForms.handOver.missing.fill')}
          </Anchor>
        ) : (
          <Text size="sm">{t('visitForms.handOver.missing.ask')}</Text>
        )}
      </Stack>
    </Alert>
  )
}

type PhoneProps = {
  forms: VisitForms
  code: FormCode
  state: ReturnType<typeof codeState>
}

function PhoneWay({ forms, code, state }: PhoneProps) {
  const { t } = useTranslation()
  const { shown, error, loading, request } = code
  if (!forms.code_works) {
    return (
      <Way title={t('visitForms.handOver.phoneTitle')}>
        <Text size="sm">{t('visitForms.handOver.localhost')}</Text>
      </Way>
    )
  }
  return (
    <Way title={t('visitForms.handOver.phoneTitle')}>
      <Text size="sm">{t('visitForms.handOver.phone')}</Text>
      {loading && <Loader size="sm" />}
      {error && <Alert color="red">{error}</Alert>}
      {shown && state === 'shown' && (
        <Stack gap="xs" align="center">
          <QRCodeSVG
            value={shown.url}
            size={220}
            marginSize={4}
            level="M"
            title={t('visitForms.handOver.code')}
          />
          <Text size="sm" ta="center">
            {t('visitForms.handOver.until', { time: formatHour(shown.expires_at) })}
          </Text>
        </Stack>
      )}
      {forms.waiting?.opened_at && state === 'opened' && (
        <Alert color="blue" variant="light">
          <Text size="sm">
            {t('visitForms.handOver.opened', {
              time: formatHour(forms.waiting.opened_at),
            })}
          </Text>
        </Alert>
      )}
      {state === 'ended' && (
        <Alert color="orange" variant="light">
          <Text size="sm">{t('visitForms.handOver.ended')}</Text>
        </Alert>
      )}
      {!loading && (
        <Button
          variant={shown ? 'default' : 'filled'}
          leftSection={<IconQrcode size={16} />}
          onClick={request}
        >
          {t(shown ? 'visitForms.handOver.newCode' : 'visitForms.handOver.showCode')}
        </Button>
      )}
    </Way>
  )
}

function DeviceWay({ booking, forms }: { booking: number; forms: VisitForms }) {
  const { t } = useTranslation()
  const unlock = unlockHint(forms, useCurrentUser().permissions)
  const [error, setError] = useState<string>()
  const handOver = useBookingsFormsHandOver({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: lockDevice,
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(message ?? Object.values(fields)[0] ?? t('errors.generic'))
      },
    },
  })
  return (
    <Way title={t('visitForms.handOver.deviceTitle')}>
      <Text size="sm">
        {t('visitForms.handOver.device')} {t(`visitForms.handOver.unlock.${unlock.by}`)}{' '}
        {unlock.mayChange && (
          <Anchor component={Link} to="/settings/forms" inherit>
            {t('visitForms.handOver.unlock.setPin')}
          </Anchor>
        )}
      </Text>
      {error && <Alert color="red">{error}</Alert>}
      <Button
        variant="light"
        leftSection={<IconSignature size={16} />}
        loading={handOver.isPending}
        onClick={() => {
          setError(undefined)
          handOver.mutate({ id: booking, data: { mode: 'device' } })
        }}
      >
        {t('visitForms.handOver.open')}
      </Button>
    </Way>
  )
}

function Way({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Title order={3} size="h5">
          {title}
        </Title>
        {children}
      </Stack>
    </Paper>
  )
}
