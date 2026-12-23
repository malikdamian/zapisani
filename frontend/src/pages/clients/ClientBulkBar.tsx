import { Button, Group, Modal, Paper, Select, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Client, ClientBulkActionEnum, ClientTag } from '../../api/generated/model'

type TagAction = Extract<ClientBulkActionEnum, 'add_tag' | 'remove_tag'>

type Props = {
  selected: Client[]
  tags: readonly ClientTag[]
  canManage: boolean
  canExport: boolean
  /** Opens a new promotion for the ticked clients; left out without the permission. */
  onCampaign?: () => void
  campaignPending: boolean
  pending: boolean
  exporting: boolean
  onAction: (action: ClientBulkActionEnum, tag?: number) => void
  onExport: () => void
  onClear: () => void
}

/** What can be done with the selected clients: tags, export, archive. */
export function ClientBulkBar(props: Props) {
  const { selected, tags, canManage, canExport, pending, exporting, onAction, onExport, onClear } =
    props
  const { onCampaign, campaignPending } = props
  const { t } = useTranslation()
  const [tagAction, setTagAction] = useState<TagAction>()
  const [tag, setTag] = useState<string | null>(null)
  const anyActive = selected.some((client) => !client.is_archived)
  const anyRestorable = selected.some((client) => client.is_archived && !client.merged_into)
  const used = new Set(selected.flatMap((client) => client.tags ?? []))
  const options = tags
    .filter((item) => (tagAction === 'remove_tag' ? used.has(item.id) : !item.is_archived))
    .map((item) => ({ value: String(item.id), label: item.name }))

  const openTagAction = (action: TagAction) => {
    setTag(null)
    setTagAction(action)
  }

  return (
    <Paper withBorder p="xs" bg="var(--mantine-color-brand-light)">
      <Group justify="space-between">
        <Text size="sm" fw={600}>
          {t('clients.bulk.selected', { count: selected.length })}
        </Text>
        <Group gap="xs">
          {onCampaign && (
            <Button size="xs" variant="default" loading={campaignPending} onClick={onCampaign}>
              {t('clients.bulk.campaign')}
            </Button>
          )}
          {canManage && (
            <>
              <Button size="xs" variant="default" onClick={() => openTagAction('add_tag')}>
                {t('clients.bulk.addTag')}
              </Button>
              <Button
                size="xs"
                variant="default"
                disabled={used.size === 0}
                onClick={() => openTagAction('remove_tag')}
              >
                {t('clients.bulk.removeTag')}
              </Button>
            </>
          )}
          {canExport && (
            <Button size="xs" variant="default" loading={exporting} onClick={onExport}>
              {t('clients.export')}
            </Button>
          )}
          {canManage && anyActive && (
            <Button
              size="xs"
              variant="default"
              color="red"
              loading={pending}
              onClick={() => onAction('archive')}
            >
              {t('common.archive')}
            </Button>
          )}
          {canManage && anyRestorable && (
            <Button
              size="xs"
              variant="default"
              loading={pending}
              onClick={() => onAction('restore')}
            >
              {t('common.restore')}
            </Button>
          )}
          <Button size="xs" variant="subtle" onClick={onClear}>
            {t('clients.bulk.clear')}
          </Button>
        </Group>
      </Group>

      <Modal
        opened={tagAction !== undefined}
        onClose={() => setTagAction(undefined)}
        title={tagAction && t(`clients.bulk.${tagAction}Title`)}
      >
        <Stack>
          <Text size="sm" c="dimmed">
            {t('clients.bulk.tagHint', { count: selected.length })}
          </Text>
          <Select
            label={t('clients.bulk.tag')}
            placeholder={t('clients.bulk.tagPlaceholder')}
            nothingFoundMessage={t('clients.bulk.noTags')}
            data={options}
            value={tag}
            onChange={setTag}
            searchable
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setTagAction(undefined)}>
              {t('common.cancel')}
            </Button>
            <Button
              disabled={!tag}
              loading={pending}
              onClick={() => {
                if (tagAction && tag) onAction(tagAction, Number(tag))
                setTagAction(undefined)
              }}
            >
              {t('clients.bulk.apply')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  )
}
