import { Chip, Group, Stack, TextInput } from '@mantine/core'
import { useDebouncedCallback } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { ClientTag } from '../../api/generated/model'
import type { ClientFilters } from './clients'

type Props = {
  filters: ClientFilters
  tags: readonly ClientTag[]
  onChange: (filters: ClientFilters) => void
}

export function ClientFiltersBar({ filters, tags, onChange }: Props) {
  const { t } = useTranslation()
  const [search, setSearch] = useState(filters.search)
  const applySearch = useDebouncedCallback(
    (value: string) => onChange({ ...filters, search: value, page: 1 }),
    300,
  )
  const change = (next: Partial<ClientFilters>) => onChange({ ...filters, ...next, page: 1 })
  const toggleTag = (id: number) =>
    change({
      tags: filters.tags.includes(id)
        ? filters.tags.filter((item) => item !== id)
        : [...filters.tags, id],
    })
  // Archived tags stay as chips while they are chosen, so they can be switched off.
  const shownTags = tags.filter((tag) => !tag.is_archived || filters.tags.includes(tag.id))

  return (
    <Stack gap="sm">
      <TextInput
        aria-label={t('clients.searchLabel')}
        placeholder={t('clients.searchPlaceholder')}
        leftSection={<IconSearch size={16} />}
        value={search}
        onChange={(event) => {
          setSearch(event.currentTarget.value)
          applySearch(event.currentTarget.value)
        }}
        maw={520}
      />
      <Group gap="xs">
        <Chip size="sm" checked={filters.withAlert} onChange={(withAlert) => change({ withAlert })}>
          {t('clients.filters.withAlert')}
        </Chip>
        <Chip
          size="sm"
          checked={filters.noSmsMarketing}
          onChange={(noSmsMarketing) => change({ noSmsMarketing })}
        >
          {t('clients.filters.noSmsMarketing')}
        </Chip>
        {shownTags.map((tag) => (
          <Chip
            key={tag.id}
            size="sm"
            checked={filters.tags.includes(tag.id)}
            onChange={() => toggleTag(tag.id)}
          >
            {t('clients.filters.tag', { name: tag.name })}
          </Chip>
        ))}
        <Chip size="sm" checked={filters.archived} onChange={(archived) => change({ archived })}>
          {t('clients.filters.archived')}
        </Chip>
      </Group>
    </Stack>
  )
}
