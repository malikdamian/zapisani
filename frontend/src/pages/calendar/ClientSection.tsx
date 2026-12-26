import {
  Alert,
  Button,
  Checkbox,
  Group,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconAlertTriangle, IconPlus, IconSearch } from '@tabler/icons-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useBookingsQuickSearchList } from '../../api/generated/bookings/bookings'
import { useClientsList } from '../../api/generated/clients/clients'
import { readsClients } from '../../auth/access'
import { useCurrentUser } from '../../auth/useMe'
import { useResultKeys } from '../../components/useResultKeys'
import { formatPhone } from '../../lib/format'
import { clientName } from '../clients/clients'
import type { NewClient, VisitClient } from './newClient'
import { nameFromSearch, phoneFromSearch } from './visitForm'

/** The client of a form: found by name or phone, or added on the spot. */
export function ClientSection({
  client,
  onClient,
  newClient,
  onNewClient,
  marked = false,
}: {
  client: VisitClient | null
  onClient: (client: VisitClient | null) => void
  newClient: NewClient | null
  onNewClient: (client: NewClient | null) => void
  /** Marks what is still missing, after a try to save. */
  marked?: boolean
}) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const me = useCurrentUser()
  const searching = !client && query.length >= 2
  const listed = readsClients(me)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 5 },
    { query: { enabled: searching && listed } },
  )
  // Whoever books only her own visits has the search, but not the client list (UXR-4).
  const quick = useBookingsQuickSearchList(
    { q: query },
    { query: { enabled: searching && !listed } },
  )
  const results: (VisitClient & { visit_count?: number })[] = listed
    ? (found.data?.results ?? [])
    : (quick.data ?? []).map((result) => result.client)
  const canAdd = me.permissions.includes('manage_clients')
  const list = useRef<HTMLDivElement>(null)
  const answered = listed ? found.isSuccess : quick.isSuccess
  const { field, onKeyDown } = useResultKeys(list, searching && answered && query === search.trim())
  const phone = phoneFromSearch(search)
  const edit = (changes: Partial<NewClient>) =>
    newClient && onNewClient({ ...newClient, ...changes })

  if (client) {
    return (
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.client')}
        </Text>
        <Paper withBorder p="sm">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={600}>{clientName(client)}</Text>
              <Text size="sm" c="dimmed">
                {client.phone ? formatPhone(client.phone) : t('clients.noPhone')}
              </Text>
            </div>
            <Button variant="default" size="xs" onClick={() => onClient(null)}>
              {t('visit.change')}
            </Button>
          </Group>
        </Paper>
        {client.alert && (
          <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
            <Text size="sm">
              <strong>{t('visit.alert')}</strong> {client.alert}
            </Text>
          </Alert>
        )}
      </Stack>
    )
  }

  if (newClient) {
    return (
      <Stack gap={6}>
        <Text size="sm" fw={500}>
          {t('visit.newClient')}
        </Text>
        <Paper withBorder p="sm">
          <Stack gap="xs">
            <SimpleGrid cols={2}>
              <TextInput
                label={t('clients.form.firstName')}
                value={newClient.first_name}
                onChange={(event) => edit({ first_name: event.currentTarget.value })}
                error={marked && !newClient.first_name.trim()}
                required
                // Focused also when it replaces the search field.
                autoFocus
                data-autofocus
              />
              <TextInput
                label={t('clients.form.lastName')}
                value={newClient.last_name}
                onChange={(event) => edit({ last_name: event.currentTarget.value })}
              />
              <TextInput
                label={t('clients.form.phone')}
                value={newClient.phone}
                onChange={(event) => edit({ phone: event.currentTarget.value })}
                error={marked && !newClient.phone.trim()}
                required
              />
              <TextInput
                label={t('clients.form.email')}
                value={newClient.email}
                onChange={(event) => edit({ email: event.currentTarget.value })}
              />
            </SimpleGrid>
            <TextInput
              label={t('clients.form.alert')}
              value={newClient.alert}
              onChange={(event) => edit({ alert: event.currentTarget.value })}
            />
            <Group justify="space-between">
              <Group gap="md">
                <Checkbox
                  label={t('visit.smsConsent')}
                  checked={newClient.sms}
                  onChange={(event) => edit({ sms: event.currentTarget.checked })}
                />
                <Checkbox
                  label={t('visit.marketingConsent')}
                  checked={newClient.marketing}
                  onChange={(event) => edit({ marketing: event.currentTarget.checked })}
                />
              </Group>
              <Button variant="default" size="xs" onClick={() => onNewClient(null)}>
                {t('common.cancel')}
              </Button>
            </Group>
          </Stack>
        </Paper>
      </Stack>
    )
  }

  return (
    <Stack gap={6}>
      <TextInput
        label={t('visit.client')}
        placeholder={t('visit.clientSearch')}
        leftSection={<IconSearch size={16} />}
        value={search}
        onChange={(event) => setSearch(event.currentTarget.value)}
        ref={field}
        onKeyDown={onKeyDown}
        error={marked}
        data-autofocus
      />
      {query.length >= 2 && (
        <Paper withBorder>
          <Stack gap={0} ref={list} onKeyDown={onKeyDown}>
            {results.map((item) => (
              <UnstyledButton key={item.id} p="xs" data-result onClick={() => onClient(item)}>
                <Group justify="space-between" wrap="nowrap">
                  <Text size="sm" fw={500}>
                    {clientName(item)}
                  </Text>
                  <Group gap="sm" wrap="nowrap">
                    <Text size="sm" c="dimmed">
                      {item.phone ? formatPhone(item.phone) : ''}
                    </Text>
                    {item.visit_count !== undefined && (
                      <Text size="xs" c="dimmed">
                        {t('visit.clientVisits', { count: item.visit_count })}
                      </Text>
                    )}
                  </Group>
                </Group>
              </UnstyledButton>
            ))}
            {!canAdd && (
              <Text size="xs" c="dimmed" p="xs">
                {t('visit.newClientAsk')}
              </Text>
            )}
            {canAdd && (
              <UnstyledButton
                p="xs"
                data-result="action"
                onClick={() =>
                  onNewClient({
                    ...nameFromSearch(search),
                    phone,
                    email: '',
                    alert: '',
                    sms: true,
                    marketing: false,
                  })
                }
              >
                <Group gap={6}>
                  <IconPlus size={16} />
                  <Text size="sm" c="brand.7" fw={500}>
                    {phone ? t('visit.newClientWithPhone', { phone }) : t('visit.newClient')}
                  </Text>
                </Group>
              </UnstyledButton>
            )}
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}
