import { Affix, Button, type ButtonProps, getDefaultZIndex } from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import type { ReactNode } from 'react'

type Props = ButtonProps & { children: ReactNode; onClick: () => void }

/** The page's main button; on a phone it stays in the corner of the screen while the list scrolls. */
export function MainAction(props: Props) {
  return (
    <>
      <Button visibleFrom="sm" {...props} />
      {/* Below modals and drawers, so it never covers their fields. */}
      <Affix hiddenFrom="sm" position={{ bottom: 20, right: 20 }} zIndex={getDefaultZIndex('app')}>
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
