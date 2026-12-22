import type { ComboboxItem, ComboboxItemGroup, OptionsFilter } from '@mantine/core'

import { fold } from './visitForm'

/** Search by the service's or its category's name, without Polish letters ("pedi", "zel"). */
export const serviceFilter: OptionsFilter = ({ options, search }) => {
  const wanted = fold(search.trim())
  if (!wanted) return options
  return (options as ComboboxItemGroup<ComboboxItem>[])
    .map((group) =>
      fold(String(group.group)).includes(wanted)
        ? group
        : { ...group, items: group.items.filter((item) => fold(item.label).includes(wanted)) },
    )
    .filter((group) => group.items.length > 0)
}
