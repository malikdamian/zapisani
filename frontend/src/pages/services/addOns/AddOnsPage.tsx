import {
  Alert,
  Badge,
  Box,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  Stack,
  Switch,
  Table,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { AddOn } from '../../../api/generated/model'
import {
  getServicesAddOnsListQueryKey,
  useServicesAddOnsHistoryList,
  useServicesAddOnsList,
  useServicesAddOnsMoveCreate,
  useServicesAddOnsPartialUpdate,
  useServicesCategoriesList,
} from '../../../api/generated/services/services'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MainAction } from '../../../components/MainAction'
import { ItemControls } from '../../../components/ordering/ItemControls'
import { archiveAction } from '../../../components/ordering/menu'
import { canMove, visibleItems } from '../../../components/ordering/ordering'
import { ReorderContext } from '../../../components/ordering/reorder'
import { ReorderButton } from '../../../components/ordering/ReorderButton'
import { formatPrice } from '../../../lib/format'
import { AddOnModal } from './AddOnModal'
import { fits, shorten } from './addOns'

const MAX_NAMES = 2

type Dialog = { kind: 'edit'; addOn?: AddOn } | { kind: 'history'; addOn: AddOn }

/** Usługi › Dodatki (docs/mockups/step11/Dodatki.dc.html). */
export function AddOnsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_services')
  const queryClient = useQueryClient()
  const addOns = useServicesAddOnsList()
  const categories = useServicesCategoriesList()
  const [showArchived, setShowArchived] = useState(false)
  const [reordering, setReordering] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [opened, dialogState] = useDisclosure()
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const refresh = () => queryClient.invalidateQueries({ queryKey: getServicesAddOnsListQueryKey() })
  const move = useServicesAddOnsMoveCreate({ mutation: { onSuccess: refresh } })
  const update = useServicesAddOnsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (addOn) => {
        notifications.show({
          color: 'green',
          message: t(`services.notifications.${addOn.is_archived ? 'archived' : 'restored'}`, {
            name: addOn.name,
          }),
        })
        void refresh()
      },
      // E.g. another add-on took its name, so it cannot come back.
      onError: (problem) => {
        const messages = apiErrorMessages(problem)
        notifications.show({
          color: 'red',
          message: messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'),
        })
      },
    },
  })
  const history = useServicesAddOnsHistoryList(dialog?.addOn?.id ?? 0, {
    query: { enabled: opened && dialog?.kind === 'history' },
  })

  const all = addOns.data ?? []
  const shown = visibleItems(all, showArchived)
  const controls = (addOn: AddOn) => (
    <ItemControls
      name={addOn.name}
      moves={{
        up: canMove(all, addOn, 'up'),
        down: canMove(all, addOn, 'down'),
        onMove: (direction) => move.mutate({ id: addOn.id, data: { direction } }),
      }}
      menu={[
        ...(canManage
          ? [{ label: t('addOns.edit'), onClick: () => open({ kind: 'edit', addOn }) }]
          : []),
        { label: t('services.history'), onClick: () => open({ kind: 'history', addOn }) },
        ...(canManage
          ? [
              archiveAction(t, addOn, (is_archived) =>
                update.mutate({ id: addOn.id, data: { is_archived } }),
              ),
            ]
          : []),
      ]}
    />
  )
  const name = (addOn: AddOn) => (
    <Group gap="xs">
      {canManage ? (
        <UnstyledButton onClick={() => open({ kind: 'edit', addOn })} fw={600} fz="sm">
          {addOn.name}
        </UnstyledButton>
      ) : (
        <Text size="sm" fw={600}>
          {addOn.name}
        </Text>
      )}
      {addOn.is_archived && (
        <Badge color="gray" variant="light">
          {t('addOns.archivedBadge')}
        </Badge>
      )}
    </Group>
  )
  const services = (addOn: AddOn): string => {
    const { categories: whole, services: single } = fits(addOn, categories.data ?? [])
    const names = [
      ...whole.map((category) => t('addOns.wholeCategory', { name: category })),
      ...single,
    ]
    const { shown: first, more } = shorten(names, MAX_NAMES)
    return first.join(', ') + (more ? ` ${t('addOns.more', { count: more })}` : '')
  }
  const minutes = (addOn: AddOn): string =>
    addOn.extra_minutes
      ? t('addOns.minutes', { count: addOn.extra_minutes })
      : t('addOns.noMinutes')

  return (
    <ReorderContext value={reordering}>
      <Stack>
        <Group justify="space-between">
          <Text size="sm" c="dimmed" maw={560}>
            {t('addOns.intro')}
          </Text>
          <Group>
            <Switch
              label={t('services.showArchived')}
              checked={showArchived}
              onChange={(event) => setShowArchived(event.currentTarget.checked)}
            />
            {canManage && (
              <>
                {all.length > 1 && <ReorderButton on={reordering} onChange={setReordering} />}
                <MainAction onClick={() => open({ kind: 'edit' })}>{t('addOns.add')}</MainAction>
              </>
            )}
          </Group>
        </Group>

        {addOns.isPending && (
          <Center p="xl">
            <Loader />
          </Center>
        )}
        {addOns.isError && (
          <Alert color="red">
            <Group justify="space-between">
              {t('addOns.loadFailed')}
              <Button variant="white" color="red" size="xs" onClick={() => void addOns.refetch()}>
                {t('common.retry')}
              </Button>
            </Group>
          </Alert>
        )}
        {addOns.data && shown.length === 0 && (
          <Paper withBorder p="xl">
            <Text c="dimmed">{t('addOns.empty')}</Text>
          </Paper>
        )}
        {shown.length > 0 && (
          <>
            <Paper withBorder visibleFrom="sm">
              <Table verticalSpacing="sm" horizontalSpacing="md">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>{t('addOns.addOn')}</Table.Th>
                    <Table.Th ta="right">{t('addOns.price')}</Table.Th>
                    <Table.Th ta="right">{t('addOns.time')}</Table.Th>
                    <Table.Th>{t('addOns.services')}</Table.Th>
                    <Table.Th w={50} />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {shown.map((addOn) => (
                    <Table.Tr key={addOn.id} c={addOn.is_archived ? 'dimmed' : undefined}>
                      <Table.Td>{name(addOn)}</Table.Td>
                      <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                        {formatPrice(addOn.price)}
                      </Table.Td>
                      <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                        {minutes(addOn)}
                      </Table.Td>
                      <Table.Td>{services(addOn)}</Table.Td>
                      <Table.Td>{controls(addOn)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Paper>
            <Stack hiddenFrom="sm" gap="xs">
              {shown.map((addOn) => (
                <Paper key={addOn.id} withBorder p="sm" opacity={addOn.is_archived ? 0.6 : 1}>
                  <Group justify="space-between" wrap="nowrap" align="flex-start">
                    <Box style={{ minWidth: 0 }}>
                      {name(addOn)}
                      <Text size="sm" mt={4}>
                        {formatPrice(addOn.price)} · {minutes(addOn)}
                      </Text>
                      <Text size="sm" c="dimmed">
                        {services(addOn)}
                      </Text>
                    </Box>
                    {controls(addOn)}
                  </Group>
                </Paper>
              ))}
            </Stack>
          </>
        )}
      </Stack>

      <AddOnModal
        opened={opened && dialog?.kind === 'edit'}
        addOn={dialog?.kind === 'edit' ? dialog.addOn : undefined}
        onSaved={refresh}
        onClose={dialogState.close}
      />
      <HistoryDrawer
        opened={opened && dialog?.kind === 'history'}
        onClose={dialogState.close}
        subject={dialog?.addOn?.name}
        history={history}
      />
    </ReorderContext>
  )
}
