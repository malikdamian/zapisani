import { Badge, Container, Group, Stack, Text, Title } from '@mantine/core'
import { useEffect, useState } from 'react'

type ApiStatus = 'checking' | 'ok' | 'error'

const statusLabel: Record<ApiStatus, { color: string; text: string }> = {
  checking: { color: 'gray', text: 'Sprawdzanie…' },
  ok: { color: 'green', text: 'Działa' },
  error: { color: 'red', text: 'Brak połączenia' },
}

export default function App() {
  const [status, setStatus] = useState<ApiStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/health/', { signal: controller.signal })
      .then((response) => setStatus(response.ok ? 'ok' : 'error'))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          console.error(error)
          setStatus('error')
        }
      })
    return () => controller.abort()
  }, [])

  return (
    <Container size="sm" py="xl">
      <Stack gap="xs">
        <Title order={1}>Zapisani</Title>
        <Group gap="xs">
          <Text>API:</Text>
          <Badge color={statusLabel[status].color}>{statusLabel[status].text}</Badge>
        </Group>
      </Stack>
    </Container>
  )
}
