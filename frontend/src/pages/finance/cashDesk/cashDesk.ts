import type { CashDeskCategoryOption, CashDeskOption } from '../../../api/generated/model'
import type { GroupedOptions } from '../expenses/categories'

/** The categories of the cash desk under their group names, in the order they come in. */
export function categoryGroups(categories: readonly CashDeskCategoryOption[]): GroupedOptions {
  const groups: GroupedOptions = []
  for (const category of categories) {
    let group = groups.find((item) => item.group === category.group_name)
    if (!group) {
      group = { group: category.group_name, items: [] }
      groups.push(group)
    }
    group.items.push({ value: String(category.id), label: category.name })
  }
  return groups
}

/** Select data; an entry keeps its current choice even when it is no longer offered. */
export function optionItems(
  options: readonly CashDeskOption[],
  current?: { id: number | null | undefined; name: string | null | undefined },
) {
  const items = options.map((option) => ({ value: String(option.id), label: option.name }))
  if (current?.id != null && !options.some((option) => option.id === current.id)) {
    items.push({ value: String(current.id), label: current.name ?? String(current.id) })
  }
  return items
}
