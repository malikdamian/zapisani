import { Button, Group, Select, Switch, TextInput } from '@mantine/core'
import { useDebouncedCallback } from '@mantine/hooks'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { type ExpenseGroup, PaymentMethodEnum } from '../../../api/generated/model'
import { formatMonthRange } from '../../../lib/format'
import { MonthSwitcher } from '../MonthSwitcher'
import { categoryFilterOptions } from './categories'
import type { ExpenseFilters } from './filters'
import { IconX } from '@tabler/icons-react'

type Props = {
  filters: ExpenseFilters
  groups: readonly ExpenseGroup[]
  onChange: (filters: ExpenseFilters) => void
}

export function ExpenseFiltersBar({ filters, groups, onChange }: Props) {
  const { t } = useTranslation()
  const [search, setSearch] = useState(filters.search)
  const applySearch = useDebouncedCallback(
    (value: string) => onChange({ ...filters, search: value }),
    300,
  )
  const categoryOptions = categoryFilterOptions(groups, {
    wholeGroup: (group) => t('finance.expenses.filters.wholeGroup', { group }),
    archived: (name) => t('finance.expenses.filters.archivedCategory', { name }),
  })

  return (
    <Group align="flex-end" gap="sm">
      {filters.until ? (
        // A range comes from a dashboard link; the button goes back to its last month.
        <Button
          variant="light"
          rightSection={<IconX size={14} />}
          onClick={() => onChange({ ...filters, month: filters.until!, until: null })}
          title={t('finance.expenses.filters.oneMonth')}
        >
          {formatMonthRange(filters.month, filters.until)}
        </Button>
      ) : (
        <MonthSwitcher
          month={filters.month}
          onChange={(month) => onChange({ ...filters, month })}
        />
      )}
      <Select
        aria-label={t('finance.expenses.filters.category')}
        placeholder={t('finance.expenses.filters.allCategories')}
        data={categoryOptions}
        value={filters.category}
        onChange={(category) => onChange({ ...filters, category })}
        searchable
        clearable
        w={{ base: '100%', xs: 240 }}
      />
      <Select
        aria-label={t('finance.expenses.filters.paymentMethod')}
        placeholder={t('finance.expenses.filters.allPaymentMethods')}
        data={Object.values(PaymentMethodEnum).map((method) => ({
          value: method,
          label: t(`finance.expenses.paymentMethods.${method}`),
        }))}
        value={filters.paymentMethod}
        onChange={(value) =>
          onChange({ ...filters, paymentMethod: value as PaymentMethodEnum | null })
        }
        clearable
        w={{ base: '100%', xs: 170 }}
      />
      <TextInput
        aria-label={t('finance.expenses.filters.search')}
        placeholder={t('finance.expenses.filters.searchPlaceholder')}
        value={search}
        onChange={(event) => {
          setSearch(event.currentTarget.value)
          applySearch(event.currentTarget.value)
        }}
        w={{ base: '100%', xs: 240 }}
      />
      <Switch
        label={t('finance.expenses.filters.showArchived')}
        checked={filters.showArchived}
        onChange={(event) => onChange({ ...filters, showArchived: event.currentTarget.checked })}
        mb={8}
      />
    </Group>
  )
}
