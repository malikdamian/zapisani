import {
  Alert,
  Badge,
  Button,
  Center,
  Group,
  Loader,
  Paper,
  SimpleGrid,
  Stack,
  Switch,
  Text,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type {
  MoveDirectionEnum,
  ServiceCategory,
  Station,
  StationType,
} from '../../api/generated/model'
import { useServicesCategoriesList } from '../../api/generated/services/services'
import {
  useStationsTypesList,
  useStationsTypesMoveCreate,
  useStationsTypesPartialUpdate,
} from '../../api/generated/stations/stations'
import { useCurrentUser } from '../../auth/useMe'
import { MainAction } from '../../components/MainAction'
import { ReorderButton } from '../../components/ordering/ReorderButton'
import { ReorderContext } from '../../components/ordering/reorder'
import { ItemControls } from '../../components/ordering/ItemControls'
import { archiveAction, type MenuAction } from '../../components/ordering/menu'
import { canMove, visibleItems } from '../../components/ordering/ordering'
import { StationHistoryDrawer, StationTypeHistoryDrawer } from './HistoryDrawers'
import { useRefreshStationTypes } from './queries'
import { StationNameModal } from './StationNameModal'
import { stationPriceList } from './stations'
import { StationServices } from './StationServices'
import { StationServicesDrawer } from './StationServicesDrawer'
import { StationTypeModal } from './StationTypeModal'

type Dialog =
  | { kind: 'type'; stationType?: StationType }
  | { kind: 'station'; station: Station }
  | { kind: 'typeHistory'; stationType: StationType }
  | { kind: 'stationHistory'; station: Station }

/** The side panel with a type's services, opened at one category or at the top. */
type Panel = { typeId: number; categoryId?: number }

type Actions = {
  showServices: (panel: Panel) => void
  open: (dialog: Dialog) => void
  move: (stationType: StationType, direction: MoveDirectionEnum) => void
  archive: (stationType: StationType, archived: boolean) => void
}

/** Stanowiska: station types with their stations. Everyone sees them; manage_services changes. */
export function StationsPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_services')
  const types = useStationsTypesList()
  const priceList = useServicesCategoriesList()
  const refresh = useRefreshStationTypes()
  const [showArchived, setShowArchived] = useState(false)
  const [reordering, setReordering] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()
  const [panel, setPanel] = useState<Panel>()
  const [panelOpened, panelState] = useDisclosure()

  const moveType = useStationsTypesMoveCreate({ mutation: { onSuccess: refresh } })
  const updateType = useStationsTypesPartialUpdate({
    mutation: {
      onSuccess: (stationType) => {
        const key = stationType.is_archived ? 'archived' : 'restored'
        notifications.show({
          color: 'green',
          message: t(`stations.notifications.${key}`, { name: stationType.name }),
        })
        void refresh()
      },
    },
  })
  const actions: Actions = {
    showServices: (next) => {
      setPanel(next)
      panelState.open()
    },
    open: (next) => {
      setDialog(next)
      dialogState.open()
    },
    move: (stationType, direction) => moveType.mutate({ id: stationType.id, data: { direction } }),
    archive: (stationType, value) =>
      updateType.mutate({ id: stationType.id, data: { is_archived: value } }),
  }
  const all = types.data ?? []
  const shown = visibleItems(all, showArchived)
  const hasArchived = all.some((stationType) => stationType.is_archived)

  return (
    <ReorderContext value={reordering}>
      <Stack>
        <Group justify="space-between" gap="sm">
          <Text c="dimmed" style={{ flex: '1 1 20rem' }}>
            {t('stations.description')}
          </Text>
          <Group gap="sm">
            {hasArchived && (
              <Switch
                label={t('stations.showArchived')}
                checked={showArchived}
                onChange={(event) => setShowArchived(event.currentTarget.checked)}
              />
            )}
            {canManage && (
              <>
                <ReorderButton on={reordering} onChange={setReordering} />
                <MainAction onClick={() => actions.open({ kind: 'type' })}>
                  {t('stations.addType')}
                </MainAction>
              </>
            )}
          </Group>
        </Group>

        {types.isPending && (
          <Center p="xl">
            <Loader />
          </Center>
        )}
        {(types.isError || priceList.isError) && (
          <Alert color="red">
            <Group justify="space-between">
              {t('stations.loadFailed')}
              <Button
                variant="white"
                color="red"
                size="xs"
                onClick={() => void Promise.all([types.refetch(), priceList.refetch()])}
              >
                {t('common.retry')}
              </Button>
            </Group>
          </Alert>
        )}
        {types.data && shown.length === 0 && (
          <Paper withBorder p="xl">
            <Text c="dimmed">{canManage ? t('stations.empty') : t('stations.emptyReadOnly')}</Text>
          </Paper>
        )}
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3, xl: 4 }}>
          {shown.map((stationType) => (
            <StationTypeCard
              key={stationType.id}
              stationType={stationType}
              types={all}
              priceList={priceList.data}
              canManage={canManage}
              actions={actions}
            />
          ))}
        </SimpleGrid>

        <StationServicesDrawer
          opened={panelOpened}
          stationType={all.find((stationType) => stationType.id === panel?.typeId)}
          categoryId={panel?.categoryId}
          priceList={priceList.data ?? []}
          stationTypes={all}
          canManage={canManage}
          onClose={panelState.close}
        />
        <StationTypeModal
          opened={dialogOpened && dialog?.kind === 'type'}
          stationType={dialog?.kind === 'type' ? dialog.stationType : undefined}
          onClose={dialogState.close}
        />
        <StationNameModal
          opened={dialogOpened && dialog?.kind === 'station'}
          station={dialog?.kind === 'station' ? dialog.station : undefined}
          onClose={dialogState.close}
        />
        <StationTypeHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'typeHistory'}
          item={dialog?.kind === 'typeHistory' ? dialog.stationType : undefined}
          onClose={dialogState.close}
        />
        <StationHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'stationHistory'}
          item={dialog?.kind === 'stationHistory' ? dialog.station : undefined}
          onClose={dialogState.close}
        />
      </Stack>
    </ReorderContext>
  )
}

type CardProps = {
  stationType: StationType
  types: StationType[]
  priceList: ServiceCategory[] | undefined
  canManage: boolean
  actions: Actions
}

function StationTypeCard({ stationType, types, priceList, canManage, actions }: CardProps) {
  const { t } = useTranslation()
  const menu: MenuAction[] = [
    ...(canManage
      ? [
          {
            label: t('stations.edit'),
            onClick: () => actions.open({ kind: 'type', stationType }),
          },
          archiveAction(t, stationType, (value) => actions.archive(stationType, value)),
        ]
      : []),
    {
      label: t('stations.history'),
      onClick: () => actions.open({ kind: 'typeHistory', stationType }),
    },
  ]

  return (
    <Paper withBorder p="md">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Stack gap={2}>
          <Group gap="xs">
            <Text fw={600} size="lg" c={stationType.is_archived ? 'dimmed' : undefined}>
              {stationType.name}
            </Text>
            {stationType.is_archived && (
              <Badge color="gray" variant="light">
                {t('stations.archived')}
              </Badge>
            )}
          </Group>
          <Text size="sm" c="dimmed">
            {t('stations.count', { count: stationType.count ?? stationType.units.length })}
          </Text>
        </Stack>
        <ItemControls
          name={stationType.name}
          moves={
            canManage
              ? {
                  up: canMove(types, stationType, 'up'),
                  down: canMove(types, stationType, 'down'),
                  onMove: (direction) => actions.move(stationType, direction),
                }
              : undefined
          }
          menu={menu}
        />
      </Group>
      <Stack gap={0} mt="xs">
        {stationType.units.map((station) => (
          <StationRow key={station.id} station={station} canManage={canManage} actions={actions} />
        ))}
      </Stack>
      <StationServices
        stationType={stationType}
        categories={priceList && stationPriceList(priceList, stationType.id)}
        onShow={(categoryId) => actions.showServices({ typeId: stationType.id, categoryId })}
      />
    </Paper>
  )
}

function StationRow({
  station,
  canManage,
  actions,
}: {
  station: Station
  canManage: boolean
  actions: Actions
}) {
  const { t } = useTranslation()
  const menu: MenuAction[] = [
    ...(canManage
      ? [{ label: t('stations.rename'), onClick: () => actions.open({ kind: 'station', station }) }]
      : []),
    {
      label: t('stations.history'),
      onClick: () => actions.open({ kind: 'stationHistory', station }),
    },
  ]

  return (
    <Group
      justify="space-between"
      wrap="nowrap"
      py={4}
      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      <Text size="sm">{station.name}</Text>
      <ItemControls name={station.name} menu={menu} />
    </Group>
  )
}
