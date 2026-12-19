import { Badge, Group, Paper, Stack, Text } from '@mantine/core'
import type { ReactNode } from 'react'

type Props = { color: string; title: string; detail: string; children?: ReactNode }

/** One message in a visit panel or on a client card, as in the Wizyta mockup. */
export function MessageRow({ color, title, detail, children }: Props) {
  return (
    <Paper bg="gray.0" radius="md" px="sm" py={8}>
      <Group gap="sm" align="flex-start" wrap="nowrap">
        <Badge circle size="xs" color={color} mt={6} />
        <Stack gap={0} style={{ flex: 1 }}>
          <Text size="sm" fw={600}>
            {title}
          </Text>
          <Text size="xs" c="dimmed">
            {detail}
          </Text>
          {children}
        </Stack>
      </Group>
    </Paper>
  )
}
