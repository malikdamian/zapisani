import { Button, Group, Paper, Select, Stack, Text } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useClientsList } from '../../api/generated/clients/clients'
import type { Client } from '../../api/generated/model'
import { formatPhone } from '../../lib/format'
import { clientName } from '../clients/clients'

export type PickedClient = Pick<Client, 'id' | 'first_name' | 'last_name' | 'phone'>

type Props = {
  label: string
  value: PickedClient | null
  onChange: (client: PickedClient | null) => void
  required?: boolean
  error?: string
}

/** A client found by name or phone. Most sales can go without one; ``required`` marks the others. */
export function ClientPicker({ label, value, onChange, required, error }: Props) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 8 },
    { query: { enabled: !value && query.length >= 2 } },
  )

  if (value) {
    return (
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          {label}
        </Text>
        <Paper withBorder px="sm" py={6}>
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text size="sm" fw={600}>
                {clientName(value)}
              </Text>
              {value.phone && (
                <Text size="xs" c="dimmed">
                  {formatPhone(value.phone)}
                </Text>
              )}
            </div>
            <Button size="xs" variant="default" onClick={() => onChange(null)}>
              {t('visit.change')}
            </Button>
          </Group>
        </Paper>
      </Stack>
    )
  }

  const clients = found.data?.results ?? []
  return (
    <Select
      label={label}
      placeholder={t('sales.clientSearch')}
      withAsterisk={required}
      error={error}
      searchable
      searchValue={search}
      onSearchChange={setSearch}
      filter={({ options }) => options}
      data={clients.map((client) => ({
        value: String(client.id),
        label: [clientName(client), client.phone ? formatPhone(client.phone) : '']
          .filter(Boolean)
          .join(' · '),
      }))}
      nothingFoundMessage={query.length >= 2 ? t('sales.noClients') : undefined}
      onChange={(id) => {
        const client = clients.find((entry) => String(entry.id) === id)
        if (client) onChange(client)
      }}
      value={null}
    />
  )
}
