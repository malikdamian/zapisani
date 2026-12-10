import type { ExpenseCategory, ExpenseGroup } from '../../../api/generated/model'

type Option = { value: string; label: string }
export type GroupedOptions = { group: string; items: Option[] }[]

export function isSelectable(group: ExpenseGroup, category: ExpenseCategory): boolean {
  return !group.is_system && !group.is_archived && !category.is_archived
}

/** Categories a new expense can go to; an expense keeps its current one even if archived. */
export function categoryFormOptions(
  groups: readonly ExpenseGroup[],
  current?: number,
): GroupedOptions {
  return groups
    .map((group) => ({
      group: group.name,
      items: group.categories
        .filter((category) => isSelectable(group, category) || category.id === current)
        .map((category) => ({ value: String(category.id), label: category.name })),
    }))
    .filter((group) => group.items.length > 0)
}

/**
 * Moves the recently used categories to a first group, newest first. A select cannot show
 * one value twice, so they leave their own groups.
 */
export function withRecent(
  options: GroupedOptions,
  recent: readonly number[],
  label: string,
): GroupedOptions {
  const items = new Map(options.flatMap((group) => group.items).map((item) => [item.value, item]))
  const first = recent.flatMap((id) => items.get(String(id)) ?? [])
  if (first.length === 0) return options
  const moved = new Set(first.map((item) => item.value))
  return [
    { group: label, items: first },
    ...options
      .map((group) => ({ ...group, items: group.items.filter((item) => !moved.has(item.value)) }))
      .filter((group) => group.items.length > 0),
  ]
}

/** Each group can be chosen as a whole ("g:<id>") or one of its categories ("c:<id>"). */
export function categoryFilterOptions(
  groups: readonly ExpenseGroup[],
  labels: { wholeGroup: (group: string) => string; archived: (name: string) => string },
): GroupedOptions {
  return groups
    .filter((group) => group.categories.length > 0)
    .map((group) => ({
      group: group.name,
      items: [
        { value: `g:${group.id}`, label: labels.wholeGroup(group.name) },
        ...group.categories.map((category) => ({
          value: `c:${category.id}`,
          label: category.is_archived ? labels.archived(category.name) : category.name,
        })),
      ],
    }))
}

export type CategoryName = { group: string; category: string }

export function categoryNames(groups: readonly ExpenseGroup[]): Map<number, CategoryName> {
  return new Map(
    groups.flatMap((group) =>
      group.categories.map((category) => [
        category.id,
        { group: group.name, category: category.name },
      ]),
    ),
  )
}
