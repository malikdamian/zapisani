import { Button, Title } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router'

import { ApiError, apiErrorMessages } from '../../api/client'
import type { CurrentSigning } from '../../api/generated/model'
import { getSigningCurrentQueryKey, signingOpen } from '../../api/generated/signing/signing'
import { lockDevice } from '../../auth/deviceLock'
import { FullPageLoader } from '../../components/FullPageLoader'
import classes from './signing.module.css'
import { SigningEnd } from './SigningEnd'
import { SigningPage } from './SigningPage'

/** Opens the code. A form that already ended, or is open elsewhere, is also an answer. */
async function openCode(token: string): Promise<CurrentSigning> {
  try {
    return await signingOpen({ token })
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) return error.data as CurrentSigning
    throw error
  }
}

/** `/karta#<token>` from the QR code, on the client's phone or a second device of the salon. */
export function ClientPhonePage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const token = useLocation().hash.slice(1)
  const opening = useQuery({
    queryKey: ['open-code', token],
    // The same browser may open its code again, so a lost answer can be asked for once more.
    queryFn: () => openCode(token),
    enabled: token !== '',
    staleTime: Infinity,
    meta: { errorHandledInline: true },
  })
  const signing = opening.data

  useEffect(() => {
    if (signing?.state !== 'open') return
    if (signing.locked) {
      // After unlocking the app starts from its first page, not from the client's form.
      window.history.replaceState(null, '', '/')
      lockDevice()
      return
    }
    queryClient.setQueryData(getSigningCurrentQueryKey(), signing)
    // The token has done its job; it should not stay in the address or the history.
    void navigate('/karta', { replace: true })
  }, [signing, queryClient, navigate])

  if (token === '') return <SigningPage ownPhone />
  if (signing && signing.state !== 'open') {
    return (
      <div className={classes.page}>
        <SigningEnd state={signing.state} />
      </div>
    )
  }
  if (opening.isError) {
    const { status } = opening.error as Partial<ApiError>
    const wrong = status === 404 || status === 400
    return (
      <div className={classes.page}>
        <main className={classes.main} style={{ justifyContent: 'center', textAlign: 'center' }}>
          <Title order={1}>{t(wrong ? 'signing.phone.wrongTitle' : 'signing.loadFailed')}</Title>
          <p>
            {wrong
              ? t('signing.phone.wrong')
              : (apiErrorMessages(opening.error).message ?? t('signing.errors.connection'))}
          </p>
          {!wrong && (
            <Button h={60} fz={18} onClick={() => void opening.refetch()}>
              {t('common.retry')}
            </Button>
          )}
        </main>
      </div>
    )
  }
  return <FullPageLoader />
}
