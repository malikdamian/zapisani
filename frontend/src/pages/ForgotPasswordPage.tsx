import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, Stack, TextInput } from '@mantine/core'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { z } from 'zod'

import { apiErrorMessages } from '../api/client'
import { useAuthPasswordResetCreate } from '../api/generated/auth/auth'
import { AuthLayout } from '../components/AuthLayout'

export function ForgotPasswordPage() {
  const { t } = useTranslation()

  const schema = useMemo(() => z.object({ email: z.email(t('validation.email')) }), [t])
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: '' } })
  const reset = useAuthPasswordResetCreate({ mutation: { meta: { errorHandledInline: true } } })

  const backToLogin = (
    <Anchor component={Link} to="/login" size="sm">
      {t('common.backToLogin')}
    </Anchor>
  )

  if (reset.isSuccess) {
    return (
      <AuthLayout title={t('forgotPassword.title')}>
        <Alert color="green">{t('forgotPassword.sent')}</Alert>
        {backToLogin}
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title={t('forgotPassword.title')} description={t('forgotPassword.description')}>
      {reset.isError && (
        <Alert color="red">{apiErrorMessages(reset.error).message ?? t('errors.generic')}</Alert>
      )}
      <form noValidate onSubmit={form.handleSubmit((data) => reset.mutate({ data }))}>
        <Stack>
          <TextInput
            label={t('common.email')}
            type="email"
            autoComplete="email"
            autoFocus
            {...form.register('email')}
            error={form.formState.errors.email?.message}
          />
          <Button type="submit" loading={reset.isPending} fullWidth>
            {t('forgotPassword.submit')}
          </Button>
          {backToLogin}
        </Stack>
      </form>
    </AuthLayout>
  )
}
