import { Accordion, Badge, Checkbox, Group, Loader, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { FormTemplate } from '../../../api/generated/model'
import { useServicesCategoriesList } from '../../../api/generated/services/services'
import { takenServices, toggleCategory } from './forms'

type Props = {
  template: FormTemplate
  templates: readonly FormTemplate[]
  selected: ReadonlySet<number>
  onChange: (selected: Set<number>) => void
}

/** Which services use the form; a service has one form of each kind. */
export function FormServices({ template, templates, selected, onChange }: Props) {
  const { t } = useTranslation()
  const categories = useServicesCategoriesList()
  const taken = takenServices(template, templates)
  if (categories.isPending) return <Loader size="sm" />
  if (!categories.data) {
    return (
      <Text size="sm" c="red">
        {t('forms.servicesFailed')}
      </Text>
    )
  }
  const shown = categories.data
    .map((category) => ({
      category,
      // An archived service stays visible only in the form that has it.
      services: category.services.filter(
        (service) => !service.is_archived || selected.has(service.id),
      ),
    }))
    .filter(({ services }) => services.length > 0)

  return (
    <Accordion
      multiple
      chevronPosition="left"
      variant="default"
      defaultValue={shown
        .filter(({ services }) => services.some((service) => selected.has(service.id)))
        .map(({ category }) => String(category.id))}
      styles={{
        content: { paddingInline: 0 },
        control: { paddingInline: 0 },
        label: { padding: 8 },
      }}
    >
      {shown.map(({ category, services }) => {
        const ticked = services.filter((service) => selected.has(service.id)).length
        const free = services.filter((service) => !service.is_archived && !taken.has(service.id))
        const allFree = free.length > 0 && free.every((service) => selected.has(service.id))
        return (
          <Accordion.Item key={category.id} value={String(category.id)}>
            <Accordion.Control>
              <Group justify="space-between" wrap="nowrap">
                <Text size="sm">{category.name}</Text>
                {ticked > 0 && (
                  <Badge variant="light" size="sm">
                    {ticked}
                  </Badge>
                )}
              </Group>
            </Accordion.Control>
            <Accordion.Panel>
              <Stack gap="sm">
                <Checkbox
                  label={t('forms.wholeCategory')}
                  fw={600}
                  disabled={free.length === 0}
                  checked={allFree}
                  indeterminate={ticked > 0 && !allFree}
                  onChange={() => onChange(toggleCategory(selected, category, taken))}
                />
                {services.map((service) => (
                  <Checkbox
                    key={service.id}
                    label={service.name}
                    description={
                      taken.has(service.id)
                        ? t('forms.takenBy', { name: taken.get(service.id) })
                        : undefined
                    }
                    disabled={taken.has(service.id)}
                    checked={selected.has(service.id)}
                    onChange={() => {
                      const next = new Set(selected)
                      if (!next.delete(service.id)) next.add(service.id)
                      onChange(next)
                    }}
                  />
                ))}
              </Stack>
            </Accordion.Panel>
          </Accordion.Item>
        )
      })}
    </Accordion>
  )
}
