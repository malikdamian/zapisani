import { Button, Group, Modal, Paper, Select, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { Expense, ExpenseBulkActionEnum, ExpenseGroup } from '../../../api/generated/model'
import { categoryFormOptions } from './categories'

type Props = {
  selected: Expense[]
  groups: readonly ExpenseGroup[]
  pending: boolean
  onAction: (action: ExpenseBulkActionEnum, category?: number) => void
  onClear: () => void
}

export function BulkActions({ selected, groups, pending, onAction, onClear }: Props) {
  const { t } = useTranslation()
  const [choosingCategory, setChoosingCategory] = useState(false)
  const [category, setCategory] = useState<string | null>(null)
  const anyActive = selected.some((expense) => !expense.is_archived)
  const anyArchived = selected.some((expense) => expense.is_archived)

  return (
    <Paper withBorder p="xs" bg="var(--mantine-color-default-hover)">
      <Group justify="space-between">
        <Text size="sm" fw={500}>
          {t('finance.expenses.bulk.selected', { count: selected.length })}
        </Text>
        <Group gap="xs">
          <Button size="xs" variant="default" onClick={() => setChoosingCategory(true)}>
            {t('finance.expenses.bulk.setCategory')}
          </Button>
          {anyActive && (
            <Button
              size="xs"
              variant="default"
              color="red"
              loading={pending}
              onClick={() => onAction('archive')}
            >
              {t('finance.expenses.bulk.archive')}
            </Button>
          )}
          {anyArchived && (
            <Button
              size="xs"
              variant="default"
              loading={pending}
              onClick={() => onAction('restore')}
            >
              {t('finance.expenses.bulk.restore')}
            </Button>
          )}
          <Button size="xs" variant="subtle" onClick={onClear}>
            {t('finance.expenses.bulk.clear')}
          </Button>
        </Group>
      </Group>

      <Modal
        opened={choosingCategory}
        onClose={() => setChoosingCategory(false)}
        title={t('finance.expenses.bulk.categoryTitle')}
      >
        <Stack>
          <Text size="sm" c="dimmed">
            {t('finance.expenses.bulk.categoryHint', { count: selected.length })}
          </Text>
          <Select
            label={t('finance.expenses.form.category')}
            placeholder={t('finance.expenses.form.categoryPlaceholder')}
            data={categoryFormOptions(groups)}
            value={category}
            onChange={setCategory}
            searchable
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setChoosingCategory(false)}>
              {t('common.cancel')}
            </Button>
            <Button
              disabled={!category}
              loading={pending}
              onClick={() => {
                onAction('set_category', Number(category))
                setChoosingCategory(false)
              }}
            >
              {t('finance.expenses.bulk.apply')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Paper>
  )
}
