import { ActionIcon, Anchor, Badge, Button, FileButton, Group, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { ExpenseAttachment } from '../../../api/generated/model'
import { formatFileSize } from '../../../lib/format'
import { ACCEPTED_FILE_TYPES, fileKind } from './attachments'
import { IconX } from '@tabler/icons-react'

export type PendingFile = { key: string; file: File; error?: string }

type Props = {
  saved: readonly ExpenseAttachment[]
  pending: readonly PendingFile[]
  readOnly: boolean
  onAdd: (files: File[]) => void
  onRemovePending: (key: string) => void
  onRemoveSaved: (attachment: ExpenseAttachment) => void
}

export function AttachmentsField({
  saved,
  pending,
  readOnly,
  onAdd,
  onRemovePending,
  onRemoveSaved,
}: Props) {
  const { t } = useTranslation()

  return (
    <Stack gap="xs">
      <Text size="sm" fw={500}>
        {t('finance.expenses.attachments.title')}
      </Text>
      {saved.map((attachment) => (
        <FileRow
          key={attachment.id}
          kind={fileKind(attachment.content_type)}
          name={
            <Anchor href={attachment.file_url} target="_blank" rel="noopener" size="sm">
              {attachment.name}
            </Anchor>
          }
          detail={formatFileSize(attachment.size)}
          removeLabel={
            readOnly
              ? undefined
              : t('finance.expenses.attachments.remove', { name: attachment.name })
          }
          onRemove={() => onRemoveSaved(attachment)}
        />
      ))}
      {pending.map((item) => (
        <FileRow
          key={item.key}
          kind={fileKind(item.file.type)}
          name={<Text size="sm">{item.file.name}</Text>}
          detail={
            <Text size="xs" c={item.error ? 'red' : 'dimmed'}>
              {item.error ??
                `${formatFileSize(item.file.size)} · ${t('finance.expenses.attachments.pending')}`}
            </Text>
          }
          removeLabel={t('finance.expenses.attachments.remove', { name: item.file.name })}
          onRemove={() => onRemovePending(item.key)}
        />
      ))}
      {!readOnly && (
        <>
          <Group gap="xs">
            <FileButton
              onChange={(file) => file && onAdd([file])}
              accept="image/*"
              capture="environment"
            >
              {(props) => (
                <Button {...props} variant="light" size="xs" hiddenFrom="sm">
                  {t('finance.expenses.attachments.takePhoto')}
                </Button>
              )}
            </FileButton>
            <FileButton onChange={onAdd} accept={ACCEPTED_FILE_TYPES.join(',')} multiple>
              {(props) => (
                <Button {...props} variant="light" size="xs">
                  {t('finance.expenses.attachments.chooseFile')}
                </Button>
              )}
            </FileButton>
          </Group>
          <Text size="xs" c="dimmed">
            {t('finance.expenses.attachments.hint')}
          </Text>
        </>
      )}
    </Stack>
  )
}

type FileRowProps = {
  kind: string
  name: React.ReactNode
  detail: React.ReactNode
  removeLabel?: string
  onRemove: () => void
}

function FileRow({ kind, name, detail, removeLabel, onRemove }: FileRowProps) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs">
      <Group gap="xs" wrap="nowrap" style={{ minWidth: 0 }}>
        <Badge variant="light" color="gray" radius="sm" w={52}>
          {kind}
        </Badge>
        <Stack gap={0} style={{ minWidth: 0 }}>
          {name}
          {typeof detail === 'string' ? (
            <Text size="xs" c="dimmed">
              {detail}
            </Text>
          ) : (
            detail
          )}
        </Stack>
      </Group>
      {removeLabel && (
        <ActionIcon variant="subtle" color="gray" onClick={onRemove} aria-label={removeLabel}>
          <IconX size={16} />
        </ActionIcon>
      )}
    </Group>
  )
}
