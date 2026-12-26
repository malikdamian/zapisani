import { Alert } from '@mantine/core'
import type { ReactNode } from 'react'

/** Read out by a screen reader as soon as it shows. */
export function Notice({ color, children }: { color: 'orange' | 'red'; children: ReactNode }) {
  return (
    <Alert role="alert" color={color} radius={14} c={`${color}.9`}>
      {children}
    </Alert>
  )
}
