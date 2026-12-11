import { Stack, Text } from '@mantine/core'

/** A small label with an amount under it. */
export function Figure({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <Stack gap={0}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={600} c={color} style={{ whiteSpace: 'nowrap' }}>
        {value}
      </Text>
    </Stack>
  )
}
