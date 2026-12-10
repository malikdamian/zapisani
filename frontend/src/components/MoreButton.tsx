import { ActionIcon } from '@mantine/core'
import { IconDots } from '@tabler/icons-react'
import type { ComponentPropsWithRef } from 'react'

type Props = ComponentPropsWithRef<'button'> & { label: string }

/** The button that opens a row's menu; Menu.Target passes its props and ref. */
export function MoreButton({ label, ...props }: Props) {
  return (
    <ActionIcon variant="subtle" color="gray" aria-label={label} {...props}>
      <IconDots size={16} />
    </ActionIcon>
  )
}
