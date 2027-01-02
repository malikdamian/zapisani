import {
  Anchor,
  Box,
  Checkbox,
  Paper,
  SimpleGrid,
  Skeleton,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import { type FormEvent, useRef, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import { Navigate } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { onlineLogoutCreate } from '../api/generated/endpoints'
import {
  refusalOf,
  useAction,
  useBook,
  useRememberedClient,
  useSendCode,
  useStepCounter,
} from '../client'
import { ChosenVisit } from '../components/ChosenVisit'
import { Notice } from '../components/Notice'
import { StepPage } from '../components/StepPage'
import { TextButton } from '../components/TextButton'
import { MAX_NOTE, polishPhone } from '../draft'
import classes from '../page.module.css'
import { useGoTo, useSalon, useStepLink } from '../salon'
import { useSummary } from '../summary'
import { usePersonCheck } from '../turnstile'

const FORM = 'details'
/** Without a code the visit can only be booked by phone. */
const NO_CODES = ['daily_limit', 'phone_limit']

export function DetailsStep() {
  const { t } = useTranslation()
  const { slug, salon, draft, updateDraft } = useSalon()
  const link = useStepLink()
  const goTo = useGoTo()
  const summary = useSummary()
  const counter = useStepCounter(3)
  const { client, isPending, forget } = useRememberedClient()
  const { box, getToken } = usePersonCheck(salon.turnstile_site_key)
  const sendCode = useSendCode(getToken)
  const book = useBook()
  const { run, isRunning, error } = useAction()
  const [wasSent, setSent] = useState(false)
  const form = useRef<HTMLFormElement>(null)

  if (!summary.when) return <Navigate to={link('time')} replace />

  const isKnown = Boolean(client.phone && client.first_name)
  const phone = client.phone || polishPhone(draft.phone)
  const errors = {
    firstName: !isKnown && !draft.firstName.trim() ? t('details.missingFirstName') : null,
    lastName: !isKnown && !draft.lastName.trim() ? t('details.missingLastName') : null,
    phone: phone ? null : t('details.wrongPhone'),
  }
  const shown = (name: keyof typeof errors) => (wasSent ? errors[name] : null)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setSent(true)
    const wrong = (['firstName', 'lastName', 'phone'] as const).find((name) => errors[name])
    if (wrong || !phone) {
      form.current?.querySelector<HTMLInputElement>(`[name="${wrong}"]`)?.focus()
      return
    }
    void run(async () => {
      if (isKnown) {
        await book({ firstName: client.first_name, lastName: client.last_name })
      } else if (client.phone) {
        await book(draft)
      } else {
        try {
          await sendCode(phone)
        } catch (error) {
          const refusal = refusalOf(error)
          if (!refusal || !NO_CODES.includes(refusal.code)) throw error
          updateDraft({ refusal })
          return goTo('call')
        }
        goTo('code')
      }
    })
  }

  const logout = () =>
    run(async () => {
      await onlineLogoutCreate(slug)
      forget()
      updateDraft({ firstName: '', lastName: '', phone: '', check: null })
    })

  return (
    <StepPage
      title={t('details.title')}
      back={{ step: 'time', label: counter }}
      next={{
        form: FORM,
        label: client.phone ? t('details.book') : t('details.sendCode'),
        isLoading: isRunning,
        disabled: isPending,
      }}
    >
      <Box hiddenFrom="md">
        <ChosenVisit
          when={summary.when}
          names={summary.names}
          details={[summary.person, summary.length, summary.total]}
        />
      </Box>
      {isPending ? (
        <Skeleton h={160} radius="md" aria-label={t('loading')} />
      ) : (
        <form id={FORM} ref={form} onSubmit={submit} className={classes.form} noValidate>
          {isKnown ? (
            <Paper withBorder p="md" radius={16}>
              <Text size="sm" c="dimmed">
                {t('details.as')}
              </Text>
              <Text fw={700} fz={18}>
                {client.first_name} {client.last_name}
              </Text>
              <Text>{formatPhone(client.phone)}</Text>
              <TextButton onClick={() => void logout()}>{t('details.logout')}</TextButton>
              <Text size="sm" c="dimmed">
                {t('details.remembered')}
              </Text>
            </Paper>
          ) : (
            <>
              <SimpleGrid cols={2} spacing={12}>
                <TextInput
                  className={classes.field}
                  name="firstName"
                  label={t('details.firstName')}
                  autoComplete="given-name"
                  maxLength={100}
                  value={draft.firstName}
                  error={shown('firstName')}
                  onChange={(event) => updateDraft({ firstName: event.currentTarget.value })}
                />
                <TextInput
                  className={classes.field}
                  name="lastName"
                  label={t('details.lastName')}
                  autoComplete="family-name"
                  maxLength={100}
                  value={draft.lastName}
                  error={shown('lastName')}
                  onChange={(event) => updateDraft({ lastName: event.currentTarget.value })}
                />
              </SimpleGrid>
              {client.phone ? (
                <Box>
                  <Text size="sm" c="dimmed">
                    {t('details.provedPhone')}
                  </Text>
                  <Text fw={600}>{formatPhone(client.phone)}</Text>
                  <TextButton onClick={() => void logout()}>{t('code.change')}</TextButton>
                </Box>
              ) : (
                <TextInput
                  className={classes.field}
                  name="phone"
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  maxLength={30}
                  label={t('details.phone')}
                  description={t('details.phoneHint')}
                  inputWrapperOrder={['label', 'input', 'description', 'error']}
                  value={draft.phone}
                  error={shown('phone')}
                  onChange={(event) => updateDraft({ phone: event.currentTarget.value })}
                />
              )}
            </>
          )}
          {draft.note === null ? (
            <TextButton onClick={() => updateDraft({ note: '' })}>
              <IconPlus size={16} />
              {t('details.addNote')}
            </TextButton>
          ) : (
            <Textarea
              className={classes.field}
              label={t('details.note')}
              placeholder={t('details.notePlaceholder')}
              description={t('details.noteHint')}
              inputWrapperOrder={['label', 'input', 'description']}
              rows={2}
              maxLength={MAX_NOTE}
              autoFocus
              value={draft.note}
              onChange={(event) => updateDraft({ note: event.currentTarget.value })}
            />
          )}
          {!isKnown && (
            <Checkbox
              size="md"
              label={t('details.promotions')}
              checked={draft.wantsPromotions}
              onChange={(event) => updateDraft({ wantsPromotions: event.currentTarget.checked })}
            />
          )}
          <div ref={box} />
          {error && <Notice color="red">{error}</Notice>}
          <Text size="sm" c="dimmed">
            <Trans
              i18nKey="details.data"
              values={{ salon: salon.name }}
              components={{
                privacy: (
                  <Anchor inherit underline="always" href={`/${slug}/privacy`} target="_blank" />
                ),
                terms: (
                  <Anchor inherit underline="always" href={`/${slug}/terms`} target="_blank" />
                ),
              }}
            />{' '}
            {t('details.minor')}
          </Text>
        </form>
      )}
    </StepPage>
  )
}
