import { Box, Checkbox, Text, TextInput } from '@mantine/core'
import { type FormEvent, useEffect, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import { Navigate } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { onlinePhoneCheckConfirm } from '../api/generated/endpoints'
import { useAction, useBook, useRememberedClient, useSendCode } from '../client'
import { ChosenVisit } from '../components/ChosenVisit'
import { Notice } from '../components/Notice'
import { StepPage } from '../components/StepPage'
import { TextButton } from '../components/TextButton'
import classes from '../page.module.css'
import { useGoTo, useSalon, useStepLink } from '../salon'
import { useSummary } from '../summary'
import { usePersonCheck } from '../turnstile'

const FORM = 'code'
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

export function CodeStep() {
  const { t } = useTranslation()
  const { slug, salon, draft } = useSalon()
  const link = useStepLink()
  const goTo = useGoTo()
  const summary = useSummary()
  const { client, remember } = useRememberedClient()
  const { box, getToken } = usePersonCheck(salon.turnstile_site_key)
  const sendCode = useSendCode(getToken)
  const book = useBook()
  const { run, isRunning, error, setError } = useAction()
  const [code, setCode] = useState('')
  const [isForLong, setForLong] = useState(true)
  const [wasResent, setResent] = useState(false)
  const { check } = draft
  const secondsLeft = useSecondsUntil((check?.sentAt ?? 0) + RESEND_AFTER * 1000)

  if (!check || !summary.when) return <Navigate to={link('details')} replace />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!client.phone && code.length !== CODE_LENGTH) {
      setError(t('code.wrong'))
      return
    }
    void run(async () => {
      // A code works once. When only the booking failed, the phone is already proved.
      if (!client.phone) {
        remember(await onlinePhoneCheckConfirm(slug, check.id, { code, remember: isForLong }))
      }
      await book(draft)
    })
  }

  const resend = () =>
    run(async () => {
      setResent(false)
      if (await sendCode(check.phone)) {
        setCode('')
        setResent(true)
      }
    })

  return (
    <StepPage
      title={t('code.title')}
      back={{ step: 'details', label: t('steps.code') }}
      next={{ form: FORM, label: t('details.book'), isLoading: isRunning }}
    >
      <Text c="dimmed">
        <Trans
          i18nKey="code.sent"
          values={{ phone: formatPhone(check.phone), minutes: CODE_MINUTES }}
          components={{ phone: <Text span fw={700} c="black" /> }}
        />
      </Text>
      <form id={FORM} onSubmit={submit} className={classes.form} noValidate>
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
        <Box>
          <TextButton disabled={secondsLeft > 0 || isRunning} onClick={() => void resend()}>
            {secondsLeft > 0 ? t('code.resendIn', { seconds: secondsLeft }) : t('code.resend')}
          </TextButton>
          <Text role="status" size="sm">
            {wasResent && t('code.resent')}
          </Text>
          <TextButton onClick={() => goTo('details')}>{t('code.change')}</TextButton>
        </Box>
      </form>
      <Box hiddenFrom="md">
        <ChosenVisit
          when={summary.when}
          names={summary.names}
          details={[summary.person, summary.length, summary.total]}
        />
      </Box>
    </StepPage>
  )
}
