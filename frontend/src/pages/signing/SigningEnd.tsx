import { Title } from '@mantine/core'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import type { CurrentSigning } from '../../api/generated/model'
import classes from './signing.module.css'

type Props = { state: Exclude<CurrentSigning['state'], 'open'>; children?: ReactNode }

/** What the client reads when there is nothing more to fill in. */
export function SigningEnd({ state, children }: Props) {
  const { t } = useTranslation()
  return (
    <main className={classes.main} style={{ justifyContent: 'center', textAlign: 'center' }}>
      <Title order={1}>{t(`signing.end.${state}.title`)}</Title>
      <p style={{ fontSize: 20 }}>{t(`signing.end.${state}.text`)}</p>
      {children}
    </main>
  )
}
