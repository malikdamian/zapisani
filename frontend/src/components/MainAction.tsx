import { Affix, Button, type ButtonProps } from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import type { ReactNode } from 'react'

type Props = ButtonProps & { children: ReactNode; onClick: () => void }

/** The page's main button; on a phone it stays in the corner of the screen while the list scrolls. */
export function MainAction(props: Props) {
  return (
    <>
      <Button visibleFrom="sm" {...props} />
      <Affix hiddenFrom="sm" position={{ bottom: 20, right: 20 }}>
        <Button
          size="md"
          radius="xl"
          leftSection={<IconPlus size={16} />}
          style={{ boxShadow: 'var(--mantine-shadow-md)' }}
          {...props}
        />
      </Affix>
    </>
  )
}
