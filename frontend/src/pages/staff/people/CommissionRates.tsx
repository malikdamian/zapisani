import {
  Alert,
  Button,
  Checkbox,
  Collapse,
  Group,
  Loader,
  Menu,
  NumberInput,
  Paper,
  Select,
  Stack,
  Table,
  Text,
  VisuallyHidden,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type KeyboardEvent, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { ServiceCategory, StaffMember } from '../../../api/generated/model'
import {
  getStaffCommissionRatesListQueryKey,
  useStaffCommissionRatesCreate,
  useStaffCommissionRatesList,
} from '../../../api/generated/staff/staff'
import { MoreButton } from '../../../components/MoreButton'
import { formatLongDay, formatRate } from '../../../lib/format'
import {
  DEFAULT_TARGET,
  parseTarget,
  plannedRates,
  rateHistory,
  ratesOn,
  type TargetKey,
  targetKey,
} from './commission'
import type { TreeCategory } from './serviceTree'

type Props = {
  person: StaffMember
  /** Every category with its services, archived ones too, for the names in the history. */
  categories: readonly ServiceCategory[]
  /** The active categories and services that can get a rate. */
  tree: readonly TreeCategory[]
}

/** The "Prowizje" tab of a profile. Each rate is saved at once, apart from the profile form. */
export function CommissionRates({ person, categories, tree }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const today = dayjs().format('YYYY-MM-DD')
  const rows = useStaffCommissionRatesList({ staff_member: person.id })
  const [target, setTarget] = useState<TargetKey>(DEFAULT_TARGET)
  const [rate, setRate] = useState<string | number>('')
  const [validFrom, setValidFrom] = useState<string | null>(today)
  const [wholeCategory, setWholeCategory] = useState(false)
  const [error, setError] = useState<string>()
  const [historyShown, setHistoryShown] = useState(false)

  const names = useMemo(() => {
    const map = new Map<TargetKey, string>([[DEFAULT_TARGET, t('staff.people.commission.default')]])
    for (const category of categories) {
      map.set(
        `c${category.id}`,
        t('staff.people.commission.wholeCategoryName', { name: category.name }),
      )
      for (const service of category.services) map.set(`s${service.id}`, service.name)
    }
    return map
  }, [categories, t])
  const order = [
    DEFAULT_TARGET,
    ...categories.flatMap((category) => [
      `c${category.id}`,
      ...category.services.map((service) => `s${service.id}`),
    ]),
  ]
  const nameOf = (key: TargetKey) => names.get(key) ?? key

  const save = useStaffCommissionRatesCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (row) => {
        notifications.show({
          color: 'green',
          message:
            row.rate === null
              ? t('staff.people.commission.removed', { target: nameOf(targetKey(row)) })
              : t('staff.people.commission.saved', { target: nameOf(targetKey(row)) }),
        })
        setRate('')
        setWholeCategory(false)
        void queryClient.invalidateQueries({ queryKey: getStaffCommissionRatesListQueryKey() })
      },
      onError: (failure) => {
        const messages = apiErrorMessages(failure)
        const lines = [messages.message, ...Object.values(messages.fields)].filter(Boolean)
        setError(lines.length ? lines.join(' ') : t('errors.generic'))
      },
    },
  })
  const send = (key: TargetKey, value: string | null, from: string, whole = false) => {
    setError(undefined)
    save.mutate({
      data: {
        staff_member: person.id,
        ...parseTarget(key),
        rate: value,
        valid_from: from,
        whole_category: whole,
      },
    })
  }
  const canSave = rate !== '' && validFrom !== null
  const submit = () => {
    if (canSave) send(target, Number(rate).toFixed(2), validFrom, wholeCategory)
  }
  // The tab sits inside the profile form: Enter saves the rate, not the profile.
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== 'Enter') return
    event.preventDefault()
    submit()
  }

  if (rows.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('staff.people.commission.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void rows.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (rows.isPending) return <Loader size="sm" />

  const current = ratesOn(rows.data, today)
  const shown = [...current].sort(([a], [b]) => order.indexOf(a) - order.indexOf(b))
  const planned = plannedRates(rows.data, today)
  const rateText = (value: string | null) =>
    value === null ? t('staff.people.commission.followsBroader') : formatRate(value)
  const targets = [
    {
      group: t('staff.people.commission.general'),
      items: [{ value: DEFAULT_TARGET, label: nameOf(DEFAULT_TARGET) }],
    },
    {
      group: t('staff.people.commission.categories'),
      items: tree.map(({ category }) => ({ value: `c${category.id}`, label: category.name })),
    },
    ...tree.map(({ category, services }) => ({
      group: category.name,
      items: services.map((service) => ({ value: `s${service.id}`, label: service.name })),
    })),
  ]

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        {t('staff.people.commission.hint')}
      </Text>
      {!current.has(DEFAULT_TARGET) && (
        <Alert color="orange">{t('staff.people.commission.noDefault')}</Alert>
      )}

      {shown.length > 0 && (
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('staff.people.commission.target')}</Table.Th>
              <Table.Th>{t('staff.people.commission.rate')}</Table.Th>
              <Table.Th>{t('staff.people.commission.validFrom')}</Table.Th>
              <Table.Th>
                <VisuallyHidden>{t('staff.people.commission.actions')}</VisuallyHidden>
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {shown.map(([key, row]) => (
              <Table.Tr key={key}>
                <Table.Td>{nameOf(key)}</Table.Td>
                <Table.Td>{rateText(row.rate)}</Table.Td>
                <Table.Td>{formatLongDay(row.valid_from)}</Table.Td>
                <Table.Td>
                  <Group justify="flex-end">
                    <Menu position="bottom-end" withinPortal>
                      <Menu.Target>
                        <MoreButton
                          type="button"
                          label={t('staff.people.commission.menu', { target: nameOf(key) })}
                        />
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item onClick={() => setTarget(key)}>
                          {t('staff.people.commission.change')}
                        </Menu.Item>
                        {key !== DEFAULT_TARGET && (
                          <Menu.Item color="red" onClick={() => send(key, null, today)}>
                            {t('staff.people.commission.removeOverride')}
                          </Menu.Item>
                        )}
                      </Menu.Dropdown>
                    </Menu>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}

      {planned.length > 0 && (
        <Stack gap={4}>
          <Text size="sm" fw={500}>
            {t('staff.people.commission.planned')}
          </Text>
          {planned.map((row) => (
            <Text key={row.id} size="sm">
              {t('staff.people.commission.plannedRow', {
                date: formatLongDay(row.valid_from),
                target: nameOf(targetKey(row)),
                rate: rateText(row.rate),
              })}
            </Text>
          ))}
        </Stack>
      )}

      <Paper withBorder p="sm" onKeyDown={onKeyDown}>
        <Stack gap="sm">
          <Text fw={500}>{t('staff.people.commission.set')}</Text>
          <Select
            label={t('staff.people.commission.target')}
            data={targets}
            value={target}
            onChange={(value) => {
              setTarget(value ?? DEFAULT_TARGET)
              setWholeCategory(false)
            }}
            allowDeselect={false}
            searchable
          />
          <Group grow align="flex-start">
            <NumberInput
              label={t('staff.people.commission.rate')}
              value={rate}
              onChange={setRate}
              min={0}
              max={100}
              clampBehavior="strict"
              decimalScale={2}
              decimalSeparator=","
              suffix="%"
            />
            <DatePickerInput
              label={t('staff.people.commission.validFrom')}
              valueFormat="DD.MM.YYYY"
              value={validFrom}
              onChange={setValidFrom}
            />
          </Group>
          {target.startsWith('c') && (
            <Checkbox
              label={t('staff.people.commission.wholeCategory')}
              checked={wholeCategory}
              onChange={(event) => setWholeCategory(event.currentTarget.checked)}
            />
          )}
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="flex-end">
            <Button type="button" disabled={!canSave} loading={save.isPending} onClick={submit}>
              {t('staff.people.commission.save')}
            </Button>
          </Group>
        </Stack>
      </Paper>

      {rows.data.length > 0 && (
        <Stack gap={4}>
          <Group>
            <Button
              type="button"
              variant="subtle"
              size="xs"
              onClick={() => setHistoryShown((value) => !value)}
            >
              {historyShown
                ? t('staff.people.commission.hideHistory')
                : t('staff.people.commission.showHistory')}
            </Button>
          </Group>
          <Collapse expanded={historyShown}>
            <Stack gap={2}>
              {rateHistory(rows.data).map((row) => (
                <Text key={row.id} size="sm" c="dimmed">
                  {t('staff.people.commission.historyRow', {
                    date: formatLongDay(row.valid_from),
                    target: nameOf(targetKey(row)),
                    rate: rateText(row.rate),
                  })}
                </Text>
              ))}
            </Stack>
          </Collapse>
        </Stack>
      )}
    </Stack>
  )
}
