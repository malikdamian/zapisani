import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Center,
  Checkbox,
  Collapse,
  Group,
  Loader,
  Paper,
  Select,
  Stack,
  Switch,
  Table,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconChevronDown, IconChevronRight, IconSearch } from '@tabler/icons-react'
import type { TFunction } from 'i18next'
import { useContext, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useFormTemplatesList } from '../../../api/generated/form-templates/form-templates'
import type { MoveDirectionEnum, Service, ServiceCategory } from '../../../api/generated/model'
import {
  useServicesCategoriesArchiveCreate,
  useServicesCategoriesList,
  useServicesCategoriesMoveCreate,
  useServicesCategoriesPartialUpdate,
  useServicesMoveCreate,
  useServicesPartialUpdate,
} from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { useStationsTypesList } from '../../../api/generated/stations/stations'
import { useCurrentUser } from '../../../auth/useMe'
import { MainAction } from '../../../components/MainAction'
import { ItemControls } from '../../../components/ordering/ItemControls'
import { archiveAction, type MenuAction } from '../../../components/ordering/menu'
import { canMove } from '../../../components/ordering/ordering'
import { ReorderButton } from '../../../components/ordering/ReorderButton'
import { ReorderContext } from '../../../components/ordering/reorder'
import { formatDuration, formatPrice } from '../../../lib/format'
import { consentGap } from '../forms/forms'
import { ArchiveCategoryModal } from './ArchiveCategoryModal'
import { CategoryNameModal } from './CategoryNameModal'
import { CategoryHistoryDrawer, ServiceHistoryDrawer } from './HistoryDrawers'
import {
  ONLINE_FILTERS,
  type OnlineFilter,
  selectedServices,
  serviceStaff,
  shownCategories,
  toggleAll,
} from './priceList'
import { useRefreshPriceList } from './queries'
import { ServiceBulkBar } from './ServiceBulkBar'
import { ServiceModal } from './ServiceModal'

type Dialog =
  | { kind: 'category'; category?: ServiceCategory }
  | { kind: 'archiveCategory'; category: ServiceCategory }
  | { kind: 'service'; service?: Service; category?: ServiceCategory }
  | { kind: 'categoryHistory'; category: ServiceCategory }
  | { kind: 'serviceHistory'; service: Service }

type Actions = {
  open: (dialog: Dialog) => void
  moveCategory: (category: ServiceCategory, direction: MoveDirectionEnum) => void
  moveService: (service: Service, direction: MoveDirectionEnum) => void
  archiveCategory: (category: ServiceCategory, archived: boolean) => void
  archiveService: (service: Service, archived: boolean) => void
}

/** The ticked services; undefined for people who only read the price list. */
type Selection = { ids: ReadonlySet<number>; toggle: (ids: readonly number[]) => void }

/** Usługi > Cennik: the price list by category. Everyone reads; manage_services changes. */
export function PriceListPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_services')
  const categories = useServicesCategoriesList()
  const stationTypes = useStationsTypesList()
  const staff = useStaffMembersList()
  const refresh = useRefreshPriceList()
  const [search, setSearch] = useState('')
  const [online, setOnline] = useState<OnlineFilter>('all')
  const [showArchived, setShowArchived] = useState(false)
  const [reordering, setReordering] = useState(false)
  const [collapsed, setCollapsed] = useState<ReadonlySet<number>>(new Set())
  const [ticked, setTicked] = useState<ReadonlySet<number>>(new Set())
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [dialogOpened, dialogState] = useDisclosure()

  const archived = (item: { name: string; is_archived?: boolean }) => {
    const key = item.is_archived ? 'archived' : 'restored'
    notifications.show({
      color: 'green',
      message: t(`services.notifications.${key}`, { name: item.name }),
    })
    void refresh()
  }
  const moveCategory = useServicesCategoriesMoveCreate({ mutation: { onSuccess: refresh } })
  const moveService = useServicesMoveCreate({ mutation: { onSuccess: refresh } })
  const updateCategory = useServicesCategoriesPartialUpdate({ mutation: { onSuccess: archived } })
  const archiveEmptyCategory = useServicesCategoriesArchiveCreate({
    mutation: { onSuccess: archived },
  })
  const updateService = useServicesPartialUpdate({ mutation: { onSuccess: archived } })

  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const actions: Actions = {
    open,
    moveCategory: (category, direction) =>
      moveCategory.mutate({ id: category.id, data: { direction } }),
    moveService: (service, direction) =>
      moveService.mutate({ id: service.id, data: { direction } }),
    archiveCategory: (category, value) => {
      if (!value) updateCategory.mutate({ id: category.id, data: { is_archived: false } })
      else if (category.services.some((service) => !service.is_archived))
        open({ kind: 'archiveCategory', category })
      else archiveEmptyCategory.mutate({ id: category.id, data: { services: 'archive' } })
    },
    archiveService: (service, value) =>
      updateService.mutate({ id: service.id, data: { is_archived: value } }),
  }
  const toggle = (category: ServiceCategory) =>
    setCollapsed((current) => {
      const next = new Set(current)
      if (!next.delete(category.id)) next.add(category.id)
      return next
    })

  const all = categories.data ?? []
  const shown = shownCategories(all, search, showArchived, online)
  const types = stationTypes.data ?? []
  const stationNames = new Map(types.map((type) => [type.id, type.name]))
  // Undefined until the people load, so no service is flagged too early.
  const peopleNames = staff.data ? serviceStaff(staff.data) : undefined
  const searching = search.trim() !== ''
  const filtering = searching || online !== 'all'
  const selected = selectedServices(all, ticked, showArchived)
  const selection: Selection | undefined =
    canManage && !reordering
      ? {
          ids: new Set(selected.map((service) => service.id)),
          toggle: (ids) => setTicked((current) => toggleAll(current, ids)),
        }
      : undefined

  return (
    <ReorderContext value={reordering}>
      <Stack>
        <Group justify="space-between" align="flex-end">
          <TextInput
            aria-label={t('services.search')}
            placeholder={t('services.search')}
            leftSection={<IconSearch size={16} />}
            value={search}
            onChange={(event) => setSearch(event.currentTarget.value)}
            style={{ flex: '1 1 16rem', maxWidth: '24rem' }}
          />
          <Group>
            <Select
              aria-label={t('services.onlineFilter.label')}
              data={ONLINE_FILTERS.map((value) => ({
                value,
                label: t(`services.onlineFilter.${value}`),
              }))}
              value={online}
              onChange={(value) => setOnline((value ?? 'all') as OnlineFilter)}
              allowDeselect={false}
              w={210}
            />
            <Switch
              label={t('services.showArchived')}
              checked={showArchived}
              onChange={(event) => setShowArchived(event.currentTarget.checked)}
            />
            {canManage && (
              <>
                <ReorderButton on={reordering} onChange={setReordering} />
                <Button variant="default" onClick={() => open({ kind: 'category' })}>
                  {t('services.addCategory')}
                </Button>
                <MainAction onClick={() => open({ kind: 'service' })} disabled={all.length === 0}>
                  {t('services.addService')}
                </MainAction>
              </>
            )}
          </Group>
        </Group>

        {categories.isPending && (
          <Center p="xl">
            <Loader />
          </Center>
        )}
        {categories.isError && (
          <Alert color="red">
            <Group justify="space-between">
              {t('services.loadFailed')}
              <Button
                variant="white"
                color="red"
                size="xs"
                onClick={() => void categories.refetch()}
              >
                {t('common.retry')}
              </Button>
            </Group>
          </Alert>
        )}
        {categories.data && shown.length === 0 && (
          <Paper withBorder p="xl">
            <Text c="dimmed">
              {searching
                ? t('services.noMatches', { search: search.trim() })
                : filtering
                  ? t('services.onlineFilter.none')
                  : canManage
                    ? t('services.empty')
                    : t('services.emptyReadOnly')}
            </Text>
          </Paper>
        )}
        {selection && selected.length > 0 && (
          <ServiceBulkBar
            selected={selected}
            stationTypes={types}
            onClear={() => setTicked(new Set())}
          />
        )}
        {shown.map(({ category, services }) => (
          <CategorySection
            key={category.id}
            category={category}
            services={services}
            categories={all}
            stationNames={stationNames}
            staffNames={peopleNames}
            expanded={filtering || !collapsed.has(category.id)}
            onToggle={() => toggle(category)}
            canManage={canManage}
            selection={selection}
            actions={actions}
          />
        ))}

        <CategoryNameModal
          opened={dialogOpened && dialog?.kind === 'category'}
          category={dialog?.kind === 'category' ? dialog.category : undefined}
          onClose={dialogState.close}
        />
        <ArchiveCategoryModal
          opened={dialogOpened && dialog?.kind === 'archiveCategory'}
          category={dialog?.kind === 'archiveCategory' ? dialog.category : undefined}
          categories={all}
          onClose={dialogState.close}
        />
        <ServiceModal
          opened={dialogOpened && dialog?.kind === 'service'}
          service={dialog?.kind === 'service' ? dialog.service : undefined}
          category={dialog?.kind === 'service' ? dialog.category : undefined}
          categories={all}
          stationTypes={types}
          onClose={dialogState.close}
        />
        <CategoryHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'categoryHistory'}
          item={dialog?.kind === 'categoryHistory' ? dialog.category : undefined}
          onClose={dialogState.close}
        />
        <ServiceHistoryDrawer
          opened={dialogOpened && dialog?.kind === 'serviceHistory'}
          item={dialog?.kind === 'serviceHistory' ? dialog.service : undefined}
          onClose={dialogState.close}
        />
      </Stack>
    </ReorderContext>
  )
}

type SectionProps = {
  category: ServiceCategory
  services: Service[]
  categories: ServiceCategory[]
  stationNames: Map<number, string>
  staffNames: Map<number, string[]> | undefined
  expanded: boolean
  onToggle: () => void
  canManage: boolean
  selection: Selection | undefined
  actions: Actions
}

function CategorySection({
  category,
  services,
  categories,
  stationNames,
  staffNames,
  expanded,
  onToggle,
  canManage,
  selection,
  actions,
}: SectionProps) {
  const { t } = useTranslation()
  const active = category.services.filter((service) => !service.is_archived).length
  const menu: MenuAction[] = [
    ...(canManage
      ? [
          {
            label: t('services.rename'),
            onClick: () => actions.open({ kind: 'category', category }),
          },
          ...(category.is_archived
            ? []
            : [
                {
                  label: t('services.addService'),
                  onClick: () => actions.open({ kind: 'service', category }),
                },
              ]),
          archiveAction(t, category, (value) => actions.archiveCategory(category, value)),
        ]
      : []),
    {
      label: t('services.history'),
      onClick: () => actions.open({ kind: 'categoryHistory', category }),
    },
  ]
  const serviceRow = {
    stationNames,
    staffNames,
    canManage,
    selection,
    actions,
    services: category.services,
  }
  const reordering = useContext(ReorderContext)
  const ids = services.map((service) => service.id)
  const tickedHere = ids.filter((id) => selection?.ids.has(id)).length

  return (
    <Paper withBorder p="md">
      <Group justify="space-between" wrap="nowrap">
        <Group gap="xs" wrap="nowrap" style={{ minWidth: 0 }}>
          {selection && ids.length > 0 && (
            <Checkbox
              size="xs"
              checked={tickedHere === ids.length}
              indeterminate={tickedHere > 0 && tickedHere < ids.length}
              onChange={() => selection.toggle(ids)}
              aria-label={t('services.bulk.selectCategory', { name: category.name })}
            />
          )}
          <ActionIcon
            variant="subtle"
            color="gray"
            onClick={onToggle}
            aria-expanded={expanded}
            aria-label={t(expanded ? 'services.collapse' : 'services.expand', {
              name: category.name,
            })}
          >
            {expanded ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
          </ActionIcon>
          <Text
            fw={600}
            size="lg"
            c={category.is_archived ? 'dimmed' : undefined}
            style={{ minWidth: 0, overflowWrap: 'anywhere' }}
          >
            {category.name}
          </Text>
          <Text size="sm" c="dimmed" style={{ flex: 'none' }}>
            {t('services.count', { count: active })}
          </Text>
          {category.is_archived && (
            <Badge color="gray" variant="light">
              {t('services.archivedCategory')}
            </Badge>
          )}
        </Group>
        <ItemControls
          name={category.name}
          moves={
            canManage
              ? {
                  up: canMove(categories, category, 'up'),
                  down: canMove(categories, category, 'down'),
                  onMove: (direction) => actions.moveCategory(category, direction),
                }
              : undefined
          }
          menu={menu}
        />
      </Group>

      <Collapse expanded={expanded}>
        {services.length === 0 ? (
          <Text size="sm" c="dimmed" mt="xs">
            {t('services.emptyCategory')}
          </Text>
        ) : (
          <>
            <Box visibleFrom="sm" mt="xs">
              <Table verticalSpacing={6} highlightOnHover={canManage} layout="fixed">
                <Table.Thead>
                  <Table.Tr>
                    {selection && <Table.Th w={36} />}
                    <Table.Th>{t('services.columns.name')}</Table.Th>
                    <Table.Th w={110} visibleFrom="lg">
                      {t('services.columns.duration')}
                    </Table.Th>
                    <Table.Th w={130} ta="right">
                      {t('services.columns.price')}
                    </Table.Th>
                    <Table.Th w={160} visibleFrom="lg">
                      {t('services.columns.station')}
                    </Table.Th>
                    <Table.Th w={{ base: 155, lg: 200 }}>{t('services.columns.staff')}</Table.Th>
                    {/* Room for the arrows of "Zmień kolejność" at their touch size. */}
                    <Table.Th w={reordering ? 160 : 68} />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {services.map((service) => (
                    <ServiceTableRow key={service.id} service={service} {...serviceRow} />
                  ))}
                </Table.Tbody>
              </Table>
            </Box>
            <Stack hiddenFrom="sm" gap={0} mt="xs">
              {services.map((service) => (
                <ServiceCardRow key={service.id} service={service} {...serviceRow} />
              ))}
            </Stack>
          </>
        )}
      </Collapse>
    </Paper>
  )
}

type RowProps = {
  service: Service
  services: readonly Service[]
  stationNames: Map<number, string>
  staffNames: Map<number, string[]> | undefined
  canManage: boolean
  selection: Selection | undefined
  actions: Actions
}

function SelectService({ service, selection }: Pick<RowProps, 'service' | 'selection'>) {
  const { t } = useTranslation()
  if (!selection) return null
  return (
    <Checkbox
      size="xs"
      checked={selection.ids.has(service.id)}
      onChange={() => selection.toggle([service.id])}
      aria-label={t('services.bulk.select', { name: service.name })}
    />
  )
}

function useServiceRow({ service, services, canManage, actions }: RowProps) {
  const { t } = useTranslation()
  const menu: MenuAction[] = [
    ...(canManage
      ? [
          { label: t('services.edit'), onClick: () => actions.open({ kind: 'service', service }) },
          archiveAction(t, service, (value) => actions.archiveService(service, value)),
        ]
      : []),
    {
      label: t('services.history'),
      onClick: () => actions.open({ kind: 'serviceHistory', service }),
    },
  ]
  const moves = canManage
    ? {
        up: canMove(services, service, 'up'),
        down: canMove(services, service, 'down'),
        onMove: (direction: MoveDirectionEnum) => actions.moveService(service, direction),
      }
    : undefined
  const edit = canManage ? () => actions.open({ kind: 'service', service }) : undefined
  return { t, menu, moves, edit }
}

function ServiceName({ service }: { service: Service }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  // Only for whoever can add the form.
  const forms = useFormTemplatesList({
    query: { enabled: me.permissions.includes('manage_services') },
  })
  const gap = forms.data && consentGap(service, forms.data)
  return (
    <Group gap="xs" wrap="nowrap">
      <Text size="sm" c={service.is_archived ? 'dimmed' : undefined}>
        {service.name}
      </Text>
      {service.is_archived && (
        <Badge color="gray" variant="light" size="sm">
          {t('services.archived')}
        </Badge>
      )}
      {service.is_online_bookable && !service.duration_minutes && !service.is_archived && (
        <Badge color="orange" variant="light" size="sm" style={{ flexShrink: 0 }}>
          {t('services.onlineNoLength')}
        </Badge>
      )}
      {gap && (
        <Badge color="orange" variant="light" size="sm" style={{ flexShrink: 0 }}>
          {t(`services.consentGap.${gap}`)}
        </Badge>
      )}
    </Group>
  )
}

/** How many people perform the service; a service nobody performs is flagged. */
function StaffCount({
  service,
  names,
  size = 'sm',
}: {
  service: Service
  names: Map<number, string[]> | undefined
  size?: 'xs' | 'sm'
}) {
  const { t } = useTranslation()
  if (!names || service.is_archived) return null
  const people = names.get(service.id) ?? []
  return people.length ? (
    <Tooltip label={people.join(', ')} multiline maw={260} openDelay={200}>
      <Text span size={size} style={{ textDecoration: 'underline dotted', cursor: 'help' }}>
        {t('services.staffCount', { count: people.length })}
      </Text>
    </Tooltip>
  ) : (
    <Badge color="yellow" variant="light" size={size}>
      {t('services.nobody')}
    </Badge>
  )
}

/** The duration and station in one line, for screens without their columns. */
function serviceDetails(t: TFunction, service: Service, station: string | undefined): string {
  return [
    service.duration_minutes ? formatDuration(service.duration_minutes) : t('services.noDuration'),
    station,
  ]
    .filter(Boolean)
    .join(' · ')
}

function ServiceTableRow(props: RowProps) {
  const { service, stationNames } = props
  const { t, menu, moves, edit } = useServiceRow(props)
  const station = service.resource_type ? stationNames.get(service.resource_type) : undefined

  return (
    <Table.Tr onClick={edit} style={edit && { cursor: 'pointer' }}>
      {props.selection && (
        <Table.Td onClick={(event) => event.stopPropagation()}>
          <SelectService service={service} selection={props.selection} />
        </Table.Td>
      )}
      <Table.Td>
        <ServiceName service={service} />
        {/* A tablet has no room for the duration and station columns (UXR-7). */}
        <Text size="xs" c="dimmed" hiddenFrom="lg">
          {serviceDetails(t, service, station)}
        </Text>
        {service.description && (
          <Text size="xs" c="dimmed" lineClamp={1}>
            {service.description}
          </Text>
        )}
      </Table.Td>
      <Table.Td visibleFrom="lg" style={{ whiteSpace: 'nowrap' }}>
        {service.duration_minutes ? (
          formatDuration(service.duration_minutes)
        ) : (
          <Text span size="sm" c="dimmed">
            {t('services.noDuration')}
          </Text>
        )}
      </Table.Td>
      <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
        {formatPrice(service.price, service.price_max)}
      </Table.Td>
      <Table.Td visibleFrom="lg">{station ?? ''}</Table.Td>
      <Table.Td>
        <StaffCount service={service} names={props.staffNames} />
      </Table.Td>
      {/* The row opens the service on click; its buttons must not. */}
      <Table.Td onClick={(event) => event.stopPropagation()}>
        <Group justify="flex-end">
          <ItemControls name={service.name} moves={moves} menu={menu} />
        </Group>
      </Table.Td>
    </Table.Tr>
  )
}

function ServiceCardRow(props: RowProps) {
  const { service, stationNames } = props
  const { t, menu, moves, edit } = useServiceRow(props)
  const station = service.resource_type ? stationNames.get(service.resource_type) : undefined

  return (
    <Group
      justify="space-between"
      wrap="nowrap"
      py={6}
      onClick={edit}
      style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}
    >
      {props.selection && (
        <Box onClick={(event) => event.stopPropagation()}>
          <SelectService service={service} selection={props.selection} />
        </Box>
      )}
      <Stack gap={0} style={{ minWidth: 0, flex: 1 }}>
        <ServiceName service={service} />
        <Group gap="xs">
          <Text size="xs" c="dimmed">
            {serviceDetails(t, service, station)}
          </Text>
          <StaffCount service={service} names={props.staffNames} size="xs" />
        </Group>
      </Stack>
      <Group
        gap={4}
        wrap="nowrap"
        style={{ flexShrink: 0 }}
        onClick={(event) => event.stopPropagation()}
      >
        <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
          {formatPrice(service.price, service.price_max)}
        </Text>
        <ItemControls name={service.name} moves={moves} menu={menu} />
      </Group>
    </Group>
  )
}
