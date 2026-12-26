import { Box, Checkbox, Text, TextInput } from '@mantine/core'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'

import { formatPhone } from '../../src/lib/format'
import { onlinePhoneCheckConfirm } from '../api/generated/endpoints'
import { type Action, useRememberedClient, useSendCode } from '../client'
import type { Draft } from '../draft'
import classes from '../page.module.css'
import { useSalon } from '../salon'
import { usePersonCheck } from '../turnstile'
import { Notice } from './Notice'
import { TextButton } from './TextButton'

const CODE_LENGTH = 6
const CODE_MINUTES = 10
/** Most SMS come within a minute; asking earlier only costs the salon another one. */
const RESEND_AFTER = 60

function useSecondsUntil(moment: number): number {
  const [now, setNow] = useState(() => Date.now())
  const left = Math.max(0, Math.ceil((moment - now) / 1000))
  const isWaiting = left > 0
  useEffect(() => {
    if (!isWaiting) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [isWaiting, moment])
  return left
}

type Props = {
  id: string
  check: NonNullable<Draft['check']>
  action: Action
  /** Runs when the phone is proved. */
  onProved: () => Promise<unknown>
  onChangeNumber: () => void
  /** The button that sends the form, when it is not at the bottom of the page. */
  children?: ReactNode
}

export function CodeForm({ id, check, action, onProved, onChangeNumber, children }: Props) {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  const { client, remember } = useRememberedClient()
  const { box, getToken } = usePersonCheck(salon.turnstile_site_key)
  const sendCode = useSendCode(getToken)
  const { run, isRunning, error, setError } = action
  const [code, setCode] = useState('')
  const [isForLong, setForLong] = useState(true)
  const [wasResent, setResent] = useState(false)
  const secondsLeft = useSecondsUntil(check.sentAt + RESEND_AFTER * 1000)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!client.phone && code.length !== CODE_LENGTH) {
      setError(t('code.wrong'))
      return
    }
    void run(async () => {
      // A code works once. When only the next request failed, the phone is already proved.
      if (!client.phone) {
        remember(await onlinePhoneCheckConfirm(slug, check.id, { code, remember: isForLong }))
      }
      await onProved()
    })
  }

  const resend = () =>
    run(async () => {
      setResent(false)
      await sendCode(check.phone)
      setCode('')
      setResent(true)
    })

  return (
    <>
      <Text c="dimmed">
        <Trans
          i18nKey="code.sent"
          values={{ phone: formatPhone(check.phone), minutes: CODE_MINUTES }}
          components={{ phone: <Text span fw={700} c="black" /> }}
        />
      </Text>
      <form id={id} onSubmit={submit} className={classes.form} noValidate>
        <TextInput
          className={`${classes.field} ${classes.codeField}`}
          label={t('code.label')}
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus
          value={code}
          onChange={(event) =>
            setCode(event.currentTarget.value.replace(/\D/g, '').slice(0, CODE_LENGTH))
          }
        />
        <Checkbox
          size="md"
          label={t('code.remember')}
          description={t('code.rememberHint')}
          checked={isForLong}
          onChange={(event) => setForLong(event.currentTarget.checked)}
        />
        <div ref={box} />
        {error && <Notice color="red">{error}</Notice>}
        {children}
        <Box>
          <TextButton disabled={secondsLeft > 0 || isRunning} onClick={() => void resend()}>
            {secondsLeft > 0 ? t('code.resendIn', { seconds: secondsLeft }) : t('code.resend')}
          </TextButton>
          <Text role="status" size="sm">
            {wasResent && t('code.resent')}
          </Text>
          <TextButton onClick={onChangeNumber}>{t('code.change')}</TextButton>
        </Box>
      </form>
    </>
  )
}
