import { Button, Group, Paper, TextInput } from '@mantine/core'
import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import { useSigningUnlock } from '../../api/generated/signing/signing'
import classes from './signing.module.css'

/** For the staff: the PIN of the salon, or the password of whoever is logged in here. */
export function UnlockForm({ pin, onRefused }: { pin: boolean; onRefused: () => void }) {
  const { t } = useTranslation()
  const [value, setValue] = useState('')
  const unlock = useSigningUnlock({
    mutation: {
      meta: { errorHandledInline: true },
      // A full load: nothing of the client's form stays, and the app starts from the beginning.
      onSuccess: () => window.location.reload(),
      onError: () => {
        setValue('')
        onRefused()
      },
    },
  })
  const { message, fields } = apiErrorMessages(unlock.error)
  const error =
    unlock.error && (fields.pin ?? fields.password ?? message ?? t('signing.unlock.failed'))

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (value) unlock.mutate({ data: pin ? { pin: value } : { password: value } })
  }

  return (
    <Paper
      component="form"
      withBorder
      radius="lg"
      p="lg"
      ta="left"
      w="100%"
      maw={380}
      onSubmit={submit}
    >
      <Group align="flex-start" gap="sm" wrap="nowrap">
        <TextInput
          label={t(pin ? 'signing.unlock.pin' : 'signing.unlock.password')}
          value={value}
          onChange={(event) => setValue(event.currentTarget.value)}
          inputMode={pin ? 'numeric' : undefined}
          maxLength={pin ? 6 : undefined}
          autoComplete="off"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          error={error}
          size="md"
          flex={1}
          classNames={{ input: classes.secret }}
          styles={{ input: { height: 60 } }}
        />
        <Button type="submit" variant="default" h={60} mt={28} loading={unlock.isPending}>
          {t('signing.unlock.submit')}
        </Button>
      </Group>
    </Paper>
  )
}
