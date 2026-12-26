import { Button, Text, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useAction, useSendCode } from '../client'
import { CodeForm } from '../components/CodeForm'
import { Notice } from '../components/Notice'
import { polishPhone } from '../draft'
import classes from '../page.module.css'
import { useSalon } from '../salon'
import { usePersonCheck } from '../turnstile'

/** The number and then the code, on a phone the page does not remember. When the code is right,
 * the page around it shows the visits. */
export function PhoneLogin() {
  const { t } = useTranslation()
  const { draft } = useSalon()
  const action = useAction()
  const [isCodeSent, setCodeSent] = useState(false)

  if (!isCodeSent || !draft.check) return <PhoneForm onSent={() => setCodeSent(true)} />
  return (
    <CodeForm
      id="login"
      check={draft.check}
      action={action}
      onProved={async () => undefined}
      onChangeNumber={() => setCodeSent(false)}
    >
      <Button type="submit" size="md" mih={52} radius={14} loading={action.isRunning}>
        {t('visits.show')}
      </Button>
    </CodeForm>
  )
}

function PhoneForm({ onSent }: { onSent: () => void }) {
  const { t } = useTranslation()
  const { salon, draft, updateDraft } = useSalon()
  const { box, getToken } = usePersonCheck(salon.turnstile_site_key)
  const sendCode = useSendCode(getToken)
  const { run, isRunning, error } = useAction()
  const [isWrong, setWrong] = useState(false)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    const phone = polishPhone(draft.phone)
    setWrong(!phone)
    if (!phone) return
    void run(async () => {
      await sendCode(phone)
      onSent()
    })
  }

  return (
    <form onSubmit={submit} className={classes.form} noValidate>
      <Text>{t('visits.login')}</Text>
      <TextInput
        className={classes.field}
        type="tel"
        inputMode="tel"
        autoComplete="tel"
        maxLength={30}
        label={t('details.phone')}
        value={draft.phone}
        error={isWrong && t('details.wrongPhone')}
        onChange={(event) => updateDraft({ phone: event.currentTarget.value })}
      />
      <div ref={box} />
      {error && <Notice color="red">{error}</Notice>}
      <Button type="submit" size="md" mih={52} radius={14} loading={isRunning}>
        {t('details.sendCode')}
      </Button>
    </form>
  )
}
