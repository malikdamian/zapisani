import { Anchor, Text, type TextProps } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { readsClients } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'

type Props = TextProps & { id: number; children: ReactNode }

/** A client's name that opens her card, or plain text for whoever may not open it. */
export function ClientLink({ id, ...props }: Props) {
  const me = useCurrentUser()
  if (!readsClients(me)) return <Text span {...props} />
  return <Anchor component={Link} to={`/clients/${id}`} {...props} />
}
