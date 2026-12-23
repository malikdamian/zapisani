import type { ComboboxItem, ComboboxItemGroup, OptionsFilter } from '@mantine/core'

import { fold } from './visitForm'

/** A service in the list; ``category`` when its group is not its category. */
export type ServiceOption = ComboboxItem & { category?: string }

/** Search by the service's or its category's name, without Polish letters ("pedi", "zel"). */
export const serviceFilter: OptionsFilter = ({ options, search }) => {
  const wanted = fold(search.trim())
  if (!wanted) return options
  return (options as ComboboxItemGroup<ServiceOption>[])
    .map((group) =>
      fold(String(group.group)).includes(wanted)
        ? group
        : {
            ...group,
            items: group.items.filter((item) =>
              fold(`${item.label} ${item.category ?? ''}`).includes(wanted),
            ),
          },
    )
    .filter((group) => group.items.length > 0)
}

/** The same, with a last group ``others`` that shows only while someone searches. */
export function serviceFilterWithOthers(others: string): OptionsFilter {
  return (input) => {
    const groups = input.options as ComboboxItemGroup<ServiceOption>[]
    const own = groups.filter((group) => group.group !== others)
    if (!input.search.trim()) return own
    const theirs = groups.filter((group) => group.group === others)
    // The heading is not a category, so typing its words finds nothing in it.
    const found = serviceFilter({
      ...input,
      options: theirs.map((group) => ({ ...group, group: '' })),
    }) as ComboboxItemGroup<ServiceOption>[]
    return [
      ...serviceFilter({ ...input, options: own }),
      ...found.map((group) => ({ ...group, group: others })),
    ]
  }
}
