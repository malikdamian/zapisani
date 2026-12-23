import {
  ActionIcon,
  Badge,
  Box,
  Button,
  ColorInput,
  ColorSwatch,
  Group,
  Loader,
  Modal,
  NumberInput,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  VisuallyHidden,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconArrowDown, IconArrowUp, IconPencil, IconPlus } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { BlockKind } from '../../../api/generated/model'
import {
  getSchedulingBlockKindsListQueryKey,
  schedulingBlockKindsPartialUpdate,
  useSchedulingBlockKindsCreate,
  useSchedulingBlockKindsList,
  useSchedulingBlockKindsPartialUpdate,
} from '../../../api/generated/scheduling/scheduling'
import { formatDuration } from '../../../lib/format'
import { LoadFailed, Section } from './Section'

const SWATCHES = ['#C8B6E2', '#9AA7B8', '#F2C48D', '#CBD5E1', '#B5E3D8', '#F4C7C3', '#BCD4F6']

/** Ustawienia > Kalendarz > Rodzaje blokad (BLK-2): the kinds the calendar's block form offers. */
export function BlockKindsSection() {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const queryClient = useQueryClient()
  const kinds = useSchedulingBlockKindsList()
  const [editing, setEditing] = useState<BlockKind | 'new' | null>(null)
  const [moving, setMoving] = useState(false)
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: getSchedulingBlockKindsListQueryKey() })
  const archive = useSchedulingBlockKindsPartialUpdate({ mutation: { onSuccess: refresh } })
  const list = kinds.data ?? []
  const length = (kind: BlockKind) =>
    kind.default_minutes ? formatDuration(kind.default_minutes) : t('salon.blockKinds.noLength')

  /** Swaps the kind with its neighbour and numbers the list again. */
  const move = async (index: number, step: -1 | 1) => {
    const order = [...list]
    const [item] = order.splice(index, 1)
    order.splice(index + step, 0, item)
    setMoving(true)
    try {
      await Promise.all(
        order.map((kind, position) =>
          kind.position === position
            ? Promise.resolve()
            : schedulingBlockKindsPartialUpdate(kind.id, { position }),
        ),
      )
      await refresh()
    } finally {
      setMoving(false)
    }
  }

  return (
    <Section
      title={t('salon.blockKinds.title')}
      description={t('salon.blockKinds.description')}
      actions={
        <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')}>
          {t('salon.blockKinds.add')}
        </Button>
      }
    >
      {kinds.isError ? (
        <LoadFailed onRetry={() => void kinds.refetch()} />
      ) : kinds.isPending ? (
        <Loader size="sm" />
      ) : (
        <Box>
          <Table verticalSpacing="xs" horizontalSpacing={isPhone ? 4 : 'xs'}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('salon.blockKinds.name')}</Table.Th>
                <Table.Th visibleFrom="sm">{t('salon.blockKinds.length')}</Table.Th>
                <Table.Th>{t('salon.blockKinds.active')}</Table.Th>
                <Table.Th>
                  <VisuallyHidden>{t('salon.blockKinds.actions')}</VisuallyHidden>
                </Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {list.map((kind, index) => (
                <Table.Tr key={kind.id} style={kind.is_archived ? { opacity: 0.6 } : undefined}>
                  <Table.Td>
                    <Group gap="xs" wrap="nowrap">
                      <ColorSwatch color={kind.color ?? '#868E96'} size={14} />
                      <Text size="sm">{kind.name}</Text>
                      {kind.is_archived && (
                        <Badge color="gray" variant="light" size="sm">
                          {t('salon.blockKinds.archived')}
                        </Badge>
                      )}
                    </Group>
                    <Text size="xs" c="dimmed" hiddenFrom="sm">
                      {length(kind)}
                    </Text>
                  </Table.Td>
                  <Table.Td visibleFrom="sm">
                    <Text size="sm" c={kind.default_minutes ? undefined : 'dimmed'}>
                      {length(kind)}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Switch
                      aria-label={t('salon.blockKinds.activeOf', { name: kind.name })}
                      checked={!kind.is_archived}
                      onChange={(event) =>
                        archive.mutate({
                          id: kind.id,
                          data: { is_archived: !event.currentTarget.checked },
                        })
                      }
                    />
                  </Table.Td>
                  <Table.Td>
                    <Group gap={isPhone ? 0 : 4} justify="flex-end" wrap="nowrap">
                      <ActionIcon
                        variant="subtle"
                        color="gray"
                        disabled={index === 0 || moving}
                        aria-label={t('salon.blockKinds.up', { name: kind.name })}
                        onClick={() => void move(index, -1)}
                      >
                        <IconArrowUp size={16} />
                      </ActionIcon>
                      <ActionIcon
                        variant="subtle"
                        color="gray"
                        disabled={index === list.length - 1 || moving}
                        aria-label={t('salon.blockKinds.down', { name: kind.name })}
                        onClick={() => void move(index, 1)}
                      >
                        <IconArrowDown size={16} />
                      </ActionIcon>
                      <ActionIcon
                        variant="subtle"
                        color="gray"
                        aria-label={t('salon.blockKinds.edit', { name: kind.name })}
                        onClick={() => setEditing(kind)}
                      >
                        <IconPencil size={16} />
                      </ActionIcon>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Box>
      )}
      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={t(editing === 'new' ? 'salon.blockKinds.newTitle' : 'salon.blockKinds.editTitle')}
      >
        {editing !== null && (
          <KindForm
            key={editing === 'new' ? 'new' : editing.id}
            kind={editing === 'new' ? undefined : editing}
            position={list.length}
            onDone={() => {
              setEditing(null)
              void refresh()
            }}
          />
        )}
      </Modal>
    </Section>
  )
}

function KindForm({
  kind,
  position,
  onDone,
}: {
  kind?: BlockKind
  position: number
  onDone: () => void
}) {
  const { t } = useTranslation()
  const [name, setName] = useState(kind?.name ?? '')
  const [color, setColor] = useState(kind?.color ?? SWATCHES[0])
  const [minutes, setMinutes] = useState<number | ''>(kind?.default_minutes ?? '')
  const mutation = {
    onSuccess: () => {
      notifications.show({ color: 'green', message: t('salon.blockKinds.saved') })
      onDone()
    },
  }
  const create = useSchedulingBlockKindsCreate({ mutation })
  const update = useSchedulingBlockKindsPartialUpdate({ mutation })
  const data = { name, color, default_minutes: minutes === '' ? null : minutes }

  return (
    <Stack>
      <TextInput
        label={t('salon.blockKinds.name')}
        value={name}
        onChange={(event) => setName(event.currentTarget.value)}
        data-autofocus
      />
      <ColorInput
        label={t('salon.blockKinds.color')}
        value={color}
        onChange={setColor}
        swatches={SWATCHES}
        format="hex"
      />
      <NumberInput
        label={t('salon.blockKinds.length')}
        description={t('salon.blockKinds.lengthHint')}
        value={minutes}
        onChange={(value) => setMinutes(typeof value === 'number' ? value : '')}
        min={5}
        max={1440}
        step={5}
        suffix=" min"
      />
      <Group justify="flex-end">
        <Button
          disabled={!name.trim()}
          loading={create.isPending || update.isPending}
          onClick={() =>
            kind
              ? update.mutate({ id: kind.id, data })
              : create.mutate({ data: { ...data, position } })
          }
        >
          {t('common.save')}
        </Button>
      </Group>
    </Stack>
  )
}
