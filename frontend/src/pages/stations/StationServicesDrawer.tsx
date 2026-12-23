import { Box, Collapse, Drawer, Group, Stack, Text, TextInput, UnstyledButton } from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { IconChevronDown, IconChevronRight, IconSearch } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Service, ServiceCategory, StationType } from '../../api/generated/model'
import { formatDuration, formatPrice } from '../../lib/format'
import { shownCategories } from '../services/priceList/priceList'
import { ServiceModal } from '../services/priceList/ServiceModal'
import { stationPriceList } from './stations'

type Props = {
  opened: boolean
  stationType: StationType | undefined
  /** The category to open the panel at. */
  categoryId?: number
  priceList: ServiceCategory[]
  stationTypes: StationType[]
  canManage: boolean
  onClose: () => void
}

/** All services of a station type by category; with manage_services a click edits one. */
export function StationServicesDrawer({
  opened,
  stationType,
  categoryId,
  priceList,
  stationTypes,
  canManage,
  onClose,
}: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const [service, setService] = useState<Service>()
  const [editing, editor] = useDisclosure()

  return (
    <>
      <Drawer
        opened={opened}
        onClose={onClose}
        position="right"
        size={isPhone ? '100%' : 'lg'}
        title={stationType && t('stations.panel.title', { name: stationType.name })}
        // Escape and the focus belong to the service form while it is open above the panel.
        closeOnEscape={!editing}
        trapFocus={!editing}
      >
        {stationType && (
          <ServiceList
            categories={stationPriceList(priceList, stationType.id)}
            categoryId={categoryId}
            focusSearch={!isPhone && categoryId === undefined}
            onEdit={
              canManage
                ? (next) => {
                    setService(next)
                    editor.open()
                  }
                : undefined
            }
          />
        )}
      </Drawer>
      <ServiceModal
        opened={editing}
        service={service}
        categories={priceList}
        stationTypes={stationTypes}
        onClose={editor.close}
      />
    </>
  )
}

type ListProps = {
  categories: ServiceCategory[]
  categoryId?: number
  focusSearch: boolean
  onEdit?: (service: Service) => void
}

function ServiceList({ categories, categoryId, focusSearch, onEdit }: ListProps) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [unfolded, setUnfolded] = useState<ReadonlySet<number>>(
    () => new Set(categoryId === undefined ? [] : [categoryId]),
  )
  const searching = search.trim() !== ''
  const shown = shownCategories(categories, search, true)
  const toggle = (id: number) =>
    setUnfolded((current) => {
      const next = new Set(current)
      if (!next.delete(id)) next.add(id)
      return next
    })

  return (
    <Stack gap="sm">
      <TextInput
        aria-label={t('services.search')}
        placeholder={t('services.search')}
        leftSection={<IconSearch size={16} />}
        value={search}
        onChange={(event) => setSearch(event.currentTarget.value)}
        data-autofocus={focusSearch || undefined}
      />
      {shown.length === 0 && (
        <Text c="dimmed">
          {searching
            ? t('services.noMatches', { search: search.trim() })
            : t('stations.noServices')}
        </Text>
      )}
      <Stack gap={0}>
        {shown.map(({ category, services }) => (
          <CategoryServices
            key={category.id}
            category={category}
            services={services}
            expanded={searching || categories.length === 1 || unfolded.has(category.id)}
            startHere={category.id === categoryId}
            onToggle={() => toggle(category.id)}
            onEdit={onEdit}
          />
        ))}
      </Stack>
    </Stack>
  )
}

function CategoryServices({
  category,
  services,
  expanded,
  startHere,
  onToggle,
  onEdit,
}: {
  category: ServiceCategory
  services: Service[]
  expanded: boolean
  startHere: boolean
  onToggle: () => void
  onEdit?: (service: Service) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const scrollHere = useRef(startHere)
  useEffect(() => {
    if (scrollHere.current) box.current?.scrollIntoView({ block: 'nearest' })
    scrollHere.current = false
  }, [])

  return (
    <Box ref={box} style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}>
      <UnstyledButton w="100%" py={8} onClick={onToggle} aria-expanded={expanded}>
        <Group gap="xs" wrap="nowrap">
          {expanded ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
          <Text size="sm" fw={600} style={{ flex: 1 }}>
            {category.name}
          </Text>
          <Text size="sm" c="dimmed">
            {services.length}
          </Text>
        </Group>
      </UnstyledButton>
      <Collapse expanded={expanded}>
        <Stack gap={0} pb="xs" pl={24}>
          {services.map((service) => (
            <ServiceLine key={service.id} service={service} onEdit={onEdit} />
          ))}
        </Stack>
      </Collapse>
    </Box>
  )
}

function ServiceLine({
  service,
  onEdit,
}: {
  service: Service
  onEdit?: (service: Service) => void
}) {
  const { t } = useTranslation()
  const line = (
    <Group justify="space-between" wrap="nowrap" py={6} gap="sm">
      <Box miw={0}>
        <Text size="sm">{service.name}</Text>
        <Text size="xs" c="dimmed">
          {service.duration_minutes
            ? formatDuration(service.duration_minutes)
            : t('services.noDuration')}
        </Text>
      </Box>
      <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
        {formatPrice(service.price, service.price_max)}
      </Text>
    </Group>
  )
  if (!onEdit) return line
  return (
    <UnstyledButton w="100%" title={t('services.edit')} onClick={() => onEdit(service)}>
      {line}
    </UnstyledButton>
  )
}
