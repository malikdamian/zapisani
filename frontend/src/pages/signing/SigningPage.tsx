import { Button, Title } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError, apiErrorMessages } from '../../api/client'
import type { CurrentSigning } from '../../api/generated/model'
import {
  getSigningCurrentQueryKey,
  useSigningCurrent,
  useSigningNoGuardian,
  useSigningSign,
} from '../../api/generated/signing/signing'
import { FullPageLoader } from '../../components/FullPageLoader'
import { ClientForm } from './ClientForm'
import classes from './signing.module.css'
import { UnlockForm } from './UnlockForm'

/** The staff can cancel the form on another device. */
const CHECK_EVERY = 30_000

/** The client's screen: no menu, only her form (TRT-4). */
export function SigningPage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [where, setWhere] = useState('')
  const [unlocking, setUnlocking] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const current = useSigningCurrent({
    query: {
      meta: { errorHandledInline: true },
      refetchInterval: (query) => (query.state.data?.state === 'open' ? CHECK_EVERY : false),
    },
  })
  const signing = current.data

  const show = (data: CurrentSigning) => {
    setProblem(null)
    queryClient.setQueryData(getSigningCurrentQueryKey(), data)
  }
  const failed = (error: ApiError) => {
    // The form was signed, cancelled or expired meanwhile; the answer says which.
    if (error instanceof ApiError && error.status === 409) show(error.data as CurrentSigning)
    else if (error instanceof ApiError && error.status < 500)
      setProblem(
        apiErrorMessages(error).message ??
          (Object.values(apiErrorMessages(error).fields).join('\n') || t('errors.generic')),
      )
    else setProblem(t('signing.errors.connection'))
  }
  const mutation = { meta: { errorHandledInline: true }, onSuccess: show, onError: failed }
  const sign = useSigningSign({ mutation })
  const noGuardian = useSigningNoGuardian({ mutation })

  const status = current.error instanceof ApiError ? current.error.status : null
  // Unlocked in another tab, or the login ended: the app itself knows what to show.
  const gone = status === 404 || status === 403
  useEffect(() => {
    if (gone) window.location.reload()
  }, [gone])

  // While the form is open its content stays the same, so the answers stay on the screen also
  // when a check in the background fails.
  if (!signing || gone) {
    if (!current.isError || gone) return <FullPageLoader />
    return (
      <div className={classes.page}>
        <main className={classes.main}>
          <Title order={1}>{t('signing.loadFailed')}</Title>
          <Button h={60} fz={18} onClick={() => void current.refetch()}>
            {t('common.retry')}
          </Button>
        </main>
      </div>
    )
  }

  const unlock = (
    <UnlockForm
      key={String(signing.pin)}
      pin={signing.pin}
      onRefused={() => void current.refetch()}
    />
  )
  return (
    <div className={classes.page}>
      {signing.state === 'open' ? (
        <>
          <header className={classes.header}>
            <strong style={{ fontSize: 20 }}>{signing.content?.salon}</strong>
            <span style={{ color: 'var(--mantine-color-dimmed)' }}>{where}</span>
          </header>
          {signing.content && (
            <ClientForm
              content={signing.content}
              onWhere={setWhere}
              onSign={(data) => sign.mutate({ data })}
              onNoGuardian={() => noGuardian.mutate()}
              sending={sign.isPending || noGuardian.isPending}
              problem={problem}
            />
          )}
          {signing.locked && (
            <footer style={{ padding: 16, display: 'grid', justifyItems: 'center' }}>
              {unlocking ? (
                unlock
              ) : (
                <Button variant="subtle" color="gray" h={60} onClick={() => setUnlocking(true)}>
                  {t('signing.unlock.staff')}
                </Button>
              )}
            </footer>
          )}
        </>
      ) : (
        <main className={classes.main} style={{ justifyContent: 'center', textAlign: 'center' }}>
          <Title order={1}>{t(`signing.end.${signing.state}.title`)}</Title>
          <p style={{ fontSize: 20 }}>{t(`signing.end.${signing.state}.text`)}</p>
          {signing.locked && (
            <>
              {signing.state === 'signed' && (
                <p style={{ fontSize: 20 }}>{t('signing.end.giveBack')}</p>
              )}
              <div style={{ display: 'grid', justifyItems: 'center', marginTop: 24 }}>{unlock}</div>
            </>
          )}
        </main>
      )}
    </div>
  )
}
