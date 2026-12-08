import { zodResolver } from '@hookform/resolvers/zod'
import { Alert, Anchor, Button, PasswordInput, Stack } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { useForm } from 'react-hook-form'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'

import { apiErrorMessages } from '../api/client'
import { getAuthMeRetrieveQueryKey, useAuthSetPasswordCreate } from '../api/generated/auth/auth'
import { AuthLayout } from '../components/AuthLayout'

// Django's MinimumLengthValidator; the backend checks the other password rules.
const MIN_PASSWORD_LENGTH = 8

/** Opened from the link in a password reset or invitation e-mail. */
export function SetPasswordPage() {
  const { t } = useTranslation()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const uid = searchParams.get('uid')
  const token = searchParams.get('token')

  const schema = useMemo(
    () =>
      z
        .object({
          password: z.string().min(MIN_PASSWORD_LENGTH, t('validation.passwordTooShort')),
          confirmPassword: z.string(),
        })
        .refine((values) => values.password === values.confirmPassword, {
          message: t('validation.passwordsDiffer'),
          path: ['confirmPassword'],
        }),
    [t],
  )
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { password: '', confirmPassword: '' },
  })

  const setPassword = useAuthSetPasswordCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        // A new password ends the other sessions, so the cached user may be out of date.
        queryClient.removeQueries({ queryKey: getAuthMeRetrieveQueryKey() })
        void navigate('/login', { replace: true, state: { passwordSet: true } })
      },
      onError: (error) => {
        const { password } = apiErrorMessages(error).fields
        if (password) form.setError('password', { message: password })
      },
    },
  })
  const error = setPassword.isError ? apiErrorMessages(setPassword.error) : undefined
  const linkProblem = !uid || !token ? t('setPassword.invalidLink') : error?.message

  return (
    <AuthLayout title={t('setPassword.title')} description={t('setPassword.description')}>
      {linkProblem && (
        <Alert color="red">
          <Stack gap="xs" align="flex-start">
            {linkProblem}
            <Anchor component={Link} to="/forgot-password" size="sm">
              {t('setPassword.requestNewLink')}
            </Anchor>
          </Stack>
        </Alert>
      )}
      {error && !error.message && !error.fields.password && (
        <Alert color="red">{t('errors.generic')}</Alert>
      )}
      {uid && token && (
        <form
          noValidate
          onSubmit={form.handleSubmit(({ password }) =>
            setPassword.mutate({ data: { uid, token, password } }),
          )}
        >
          <Stack>
            <PasswordInput
              label={t('setPassword.password')}
              autoComplete="new-password"
              autoFocus
              {...form.register('password')}
              error={form.formState.errors.password?.message}
            />
            <PasswordInput
              label={t('setPassword.confirmPassword')}
              autoComplete="new-password"
              {...form.register('confirmPassword')}
              error={form.formState.errors.confirmPassword?.message}
            />
            <Button type="submit" loading={setPassword.isPending} fullWidth>
              {t('setPassword.submit')}
            </Button>
          </Stack>
        </form>
      )}
    </AuthLayout>
  )
}
