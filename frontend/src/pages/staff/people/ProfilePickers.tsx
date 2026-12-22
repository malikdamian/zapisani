import { ActionIcon, Checkbox, Collapse, Group, MultiSelect, Stack, Text } from '@mantine/core'
import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { StationType } from '../../../api/generated/model'
import { type TreeCategory, tickAll, tickedCount } from './serviceTree'
import { chooseStations } from './stations'

type ServicesProps = {
  tree: readonly TreeCategory[]
  ticked: ReadonlySet<number>
  onChange: (ticked: Set<number>) => void
  readOnly?: boolean
}

/** Services by category: ticking a category ticks all its services, then exceptions are unticked. */
export function ServicePicker({ tree, ticked, onChange, readOnly }: ServicesProps) {
  const { t } = useTranslation()
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set())

  if (tree.length === 0) {
    return <Text c="dimmed">{t('staff.people.profile.noServices')}</Text>
  }

  return (
    <Stack gap="xs">
      {tree.map(({ category, services }) => {
        const count = tickedCount(services, ticked)
        const open = expanded.has(category.id)
        return (
          <div key={category.id}>
            <Group gap="xs" wrap="nowrap">
              <ActionIcon
                variant="subtle"
                color="gray"
                aria-expanded={open}
                aria-label={t(open ? 'services.collapse' : 'services.expand', {
                  name: category.name,
                })}
                onClick={() =>
                  setExpanded((current) => {
                    const next = new Set(current)
                    if (!next.delete(category.id)) next.add(category.id)
                    return next
                  })
                }
              >
                {open ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
              </ActionIcon>
              <Checkbox
                label={
                  <Group gap="xs">
                    <Text size="sm" fw={500}>
                      {category.name}
                    </Text>
                    <Text size="sm" c="dimmed">
                      {count}/{services.length}
                    </Text>
                  </Group>
                }
                checked={count === services.length}
                indeterminate={count > 0 && count < services.length}
                disabled={readOnly}
                onChange={(event) =>
                  onChange(tickAll(services, ticked, event.currentTarget.checked))
                }
              />
            </Group>
            <Collapse expanded={open}>
              <Stack gap={6} pl={64} pt={6}>
                {services.map((service) => (
                  <Checkbox
                    key={service.id}
                    label={service.name}
                    checked={ticked.has(service.id)}
                    disabled={readOnly}
                    onChange={(event) =>
                      onChange(tickAll([service], ticked, event.currentTarget.checked))
                    }
                  />
                ))}
              </Stack>
            </Collapse>
          </div>
        )
      })}
    </Stack>
  )
}

type StationsProps = {
  types: readonly StationType[]
  /** The person's own stations of every type. */
  chosen: ReadonlySet<number>
  onChange: (chosen: Set<number>) => void
}

/** Optional own stations of each type, e.g. her own manicure table, or two of them. */
export function StationPicker({ types, chosen, onChange }: StationsProps) {
  const { t } = useTranslation()
  const shown = types
    .filter((type) => !type.is_archived)
    .map((type) => ({ type, units: type.units.filter((unit) => !unit.is_archived) }))
    .filter(({ units }) => units.length > 0)

  if (shown.length === 0) {
    return <Text c="dimmed">{t('staff.people.profile.noStations')}</Text>
  }

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {t('staff.people.profile.stationsHint')}
      </Text>
      {shown.map(({ type, units }) => {
        const own = units.filter((unit) => chosen.has(unit.id)).map((unit) => String(unit.id))
        return (
          <MultiSelect
            key={type.id}
            label={type.name}
            placeholder={own.length ? undefined : t('staff.people.profile.noOwnStation')}
            data={units.map((unit) => ({ value: String(unit.id), label: unit.name }))}
            value={own}
            onChange={(values) => onChange(chooseStations(chosen, units, values.map(Number)))}
            clearable
          />
        )
      })}
    </Stack>
  )
}
