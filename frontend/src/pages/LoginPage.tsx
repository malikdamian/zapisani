import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, PasswordInput, Stack, TextInput } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router'
import { z } from 'zod'

import { apiErrorMessages } from '../api/client'
import { getAuthMeRetrieveQueryKey, useAuthLoginCreate } from '../api/generated/auth/auth'
import { AuthLayout } from '../components/AuthLayout'

export function LoginPage() {
  const { t } = useTranslation()
  const location = useLocation()
  const queryClient = useQueryClient()

  const schema = useMemo(
    () =>
      z.object({
        email: z.email(t('validation.email')),
        password: z.string().min(1, t('validation.required')),
      }),
    [t],
  )
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })
  const { errors } = form.formState

  // <GuestOnly> sees the new user data and moves on to the next page.
  const login = useAuthLoginCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (me) => queryClient.setQueryData(getAuthMeRetrieveQueryKey(), me),
    },
  })
  const passwordSet = (location.state as { passwordSet?: boolean } | null)?.passwordSet

  return (
    <AuthLayout title={t('login.title')}>
      {login.isError ? (
        <Alert color="red">{apiErrorMessages(login.error).message ?? t('errors.generic')}</Alert>
      ) : (
        passwordSet && <Alert color="green">{t('login.passwordSet')}</Alert>
      )}
      <form noValidate onSubmit={form.handleSubmit((data) => login.mutate({ data }))}>
        <Stack>
          <TextInput
            label={t('common.email')}
            type="email"
            autoComplete="email"
            autoFocus
            {...form.register('email')}
            error={errors.email?.message}
          />
          <PasswordInput
            label={t('common.password')}
            autoComplete="current-password"
            {...form.register('password')}
            error={errors.password?.message}
          />
          <Anchor component={Link} to="/forgot-password" size="sm">
            {t('login.forgotPassword')}
          </Anchor>
          <Button type="submit" loading={login.isPending} fullWidth>
            {t('login.submit')}
          </Button>
        </Stack>
      </form>
    </AuthLayout>
  )
}
