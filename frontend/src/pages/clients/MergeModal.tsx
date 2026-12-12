import { Alert, Button, Group, Modal, Radio, Select, Stack, Table, Text } from '@mantine/core'
import { useDebouncedValue, useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconArrowsExchange } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import {
  useClientsList,
  useClientsMergeCreate,
  useClientsSourcesList,
} from '../../api/generated/clients/clients'
import type { Client, ClientSource, MergeFieldGroupEnum } from '../../api/generated/model'
import { formatDate, formatPhone, formatRate } from '../../lib/format'
import { birthdayLabel, clientName } from './clients'
import { defaultTake, differingGroups } from './merge'
import { useRefreshClients } from './queries'

type Props = {
  opened: boolean
  /** The client that stays, unless the person swaps them. */
  kept: Client | undefined
  /** The duplicate; without it the modal first asks for one. */
  other?: Client
  onClose: () => void
  onMerged: (kept: Client) => void
}

/** "Połącz z duplikatem": choose the value of each field, then one client absorbs the other. */
export function MergeModal({ opened, kept, other, onClose, onMerged }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const [picked, setPicked] = useState<Client>()
  const duplicate = other ?? picked

  const close = () => {
    setPicked(undefined)
    onClose()
  }

  return (
    <Modal
      opened={opened}
      onClose={close}
      title={t('clients.merge.title')}
      size="xl"
      fullScreen={isPhone}
    >
      {kept &&
        (duplicate ? (
          <MergeForm
            key={`${kept.id}-${duplicate.id}`}
            first={kept}
            second={duplicate}
            onCancel={close}
            onMerged={(result) => {
              setPicked(undefined)
              onMerged(result)
            }}
          />
        ) : (
          <PickDuplicate client={kept} onPick={setPicked} onCancel={close} />
        ))}
    </Modal>
  )
}

function PickDuplicate({
  client,
  onPick,
  onCancel,
}: {
  client: Client
  onPick: (client: Client) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [query] = useDebouncedValue(search.trim(), 250)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 10 },
    { query: { enabled: query.length >= 2 } },
  )
  const results = (found.data?.results ?? []).filter((item) => item.id !== client.id)

  return (
    <Stack>
      <Text>{t('clients.merge.pickIntro', { name: clientName(client) })}</Text>
      <Select
        label={t('clients.merge.pick')}
        placeholder={t('clients.form.referredByPlaceholder')}
        data={results.map((item) => ({
          value: String(item.id),
          label: [clientName(item), item.phone && formatPhone(item.phone)]
            .filter(Boolean)
            .join(' · '),
        }))}
        searchable
        searchValue={search}
        onSearchChange={setSearch}
        filter={({ options }) => options}
        nothingFoundMessage={query.length >= 2 ? t('clients.form.nobodyFound') : undefined}
        onChange={(value) => {
          const chosen = results.find((item) => String(item.id) === value)
          if (chosen) onPick(chosen)
        }}
        data-autofocus
      />
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
      </Group>
    </Stack>
  )
}

function MergeForm({
  first,
  second,
  onCancel,
  onMerged,
}: {
  first: Client
  second: Client
  onCancel: () => void
  onMerged: (kept: Client) => void
}) {
  const { t } = useTranslation()
  const refresh = useRefreshClients()
  const sources = useClientsSourcesList()
  const [swapped, setSwapped] = useState(false)
  const kept = swapped ? second : first
  const other = swapped ? first : second
  const [take, setTake] = useState<MergeFieldGroupEnum[]>(() => defaultTake(kept, other))
  const [error, setError] = useState<string>()
  const merge = useClientsMergeCreate({ mutation: { meta: { errorHandledInline: true } } })
  const groups = differingGroups(kept, other)
  const labels: Labels = {
    gender: (client) => (client.gender ? t(`clients.genders.${client.gender}`) : ''),
    discounts: (client) =>
      t('clients.card.discounts', {
        services: formatRate(client.service_discount_pct ?? 0),
        products: formatRate(client.product_discount_pct ?? 0),
      }),
  }

  const swap = () => {
    setSwapped(!swapped)
    setTake(defaultTake(other, kept))
  }
  const choose = (group: MergeFieldGroupEnum, fromOther: boolean) =>
    setTake((current) =>
      fromOther ? [...current, group] : current.filter((item) => item !== group),
    )
  const submit = () => {
    setError(undefined)
    merge.mutate(
      { id: kept.id, data: { other: other.id, take } },
      {
        onSuccess: (result) => {
          notifications.show({
            color: 'green',
            message: t('clients.merge.done', {
              kept: clientName(result),
              other: clientName(other),
            }),
          })
          void refresh()
          onMerged(result)
        },
        onError: (problem) => {
          const messages = apiErrorMessages(problem)
          setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
        },
      },
    )
  }

  return (
    <Stack>
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Text>
          {t('clients.merge.keeps', { kept: clientName(kept), other: clientName(other) })}
        </Text>
        <Button
          variant="default"
          leftSection={<IconArrowsExchange size={16} />}
          onClick={swap}
          style={{ flex: 'none' }}
        >
          {t('clients.merge.swap')}
        </Button>
      </Group>

      {groups.length === 0 ? (
        <Text c="dimmed">{t('clients.merge.sameData')}</Text>
      ) : (
        <Table withTableBorder verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('clients.merge.field')}</Table.Th>
              <Table.Th>{clientName(kept)}</Table.Th>
              <Table.Th>{clientName(other)}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {groups.map((group) => {
              const fromOther = take.includes(group)
              return (
                <Table.Tr key={group}>
                  <Table.Td fw={500}>{t(`clients.merge.groups.${group}`)}</Table.Td>
                  {[false, true].map((side) => (
                    <Table.Td
                      key={String(side)}
                      bg={side === fromOther ? 'var(--mantine-color-brand-light)' : undefined}
                    >
                      <Radio
                        checked={side === fromOther}
                        onChange={() => choose(group, side)}
                        name={group}
                        label={
                          <Text size="sm" style={{ whiteSpace: 'pre-line' }}>
                            {groupLabel(side ? other : kept, group, labels, sources.data ?? []) ||
                              '–'}
                          </Text>
                        }
                      />
                    </Table.Td>
                  ))}
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      )}

      <Text size="sm" c="dimmed">
        {t('clients.merge.combined')}
      </Text>
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        <Button loading={merge.isPending} onClick={submit}>
          {t('clients.merge.submit')}
        </Button>
      </Group>
    </Stack>
  )
}

/** Texts that need translating, made in the component. */
type Labels = { gender: (client: Client) => string; discounts: (client: Client) => string }

/** How a group of fields reads on the merge screen. */
function groupLabel(
  client: Client,
  group: MergeFieldGroupEnum,
  labels: Labels,
  sources: readonly ClientSource[],
): string {
  switch (group) {
    case 'phone':
      return client.phone ? formatPhone(client.phone) : ''
    case 'gender':
      return labels.gender(client)
    case 'birthday':
      return birthdayLabel(client)
    case 'address':
      return [client.address, [client.postal_code, client.city].filter(Boolean).join(' ')]
        .filter(Boolean)
        .join(', ')
    case 'referral_source':
      return sources.find((source) => source.id === client.referral_source)?.name ?? ''
    case 'referred_by':
      return client.referred_by_client
        ? clientName(client.referred_by_client)
        : (client.referred_by_text ?? '')
    case 'discounts':
      return labels.discounts(client)
    case 'legacy':
      return [
        client.legacy_last_visit_at && formatDate(client.legacy_last_visit_at),
        client.legacy_last_staff_text,
      ]
        .filter(Boolean)
        .join(', ')
    default:
      return client[group] ?? ''
  }
}
