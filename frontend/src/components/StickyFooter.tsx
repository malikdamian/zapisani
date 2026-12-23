import { Group, type GroupProps } from '@mantine/core'

/** The end of a long form, e.g. its save button: in sight however far the form scrolls. */
export function StickyFooter({ style, ...props }: GroupProps) {
  return (
    <Group
      py="sm"
      {...props}
      style={{
        position: 'sticky',
        bottom: 0,
        zIndex: 2,
        background: 'var(--mantine-color-body)',
        borderTop: '1px solid var(--mantine-color-default-border)',
        ...style,
      }}
    />
  )
}
