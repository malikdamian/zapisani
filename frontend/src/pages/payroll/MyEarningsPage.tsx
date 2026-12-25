import {
  Alert,
  Center,
  Group,
  Loader,
  Paper,
  SegmentedControl,
  Stack,
  Text,
  Title,
} from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ApiError } from '../../api/client'
import type { MyPay } from '../../api/generated/model'
import { usePayrollMyRetrieve } from '../../api/generated/payroll/payroll'
import {
  formatDayMonth,
  formatMoney,
  formatMonth,
  formatMonthTitle,
  formatNumber,
  formatRate,
} from '../../lib/format'
import { serviceNotes } from './mine'

/** Moje zarobki (PAY-3, mockup "MojeZarobki"): this month so far and the approved months. */
export function MyEarningsPage() {
  const { t } = useTranslation()
  const [tab, setTab] = useState<'now' | 'past'>('now')
  const pay = usePayrollMyRetrieve({ query: { meta: { errorHandledInline: true }, retry: false } })

  return (
    <Stack maw={560} w="100%" mx="auto">
      <Title order={1} size="h2">
        {t('payroll.mine.title')}
      </Title>
      {pay.isError ? (
        <Alert color="gray">
          {pay.error instanceof ApiError && pay.error.status === 404
            ? t('payroll.mine.notLinked')
            : t('payroll.mine.loadFailed')}
        </Alert>
      ) : !pay.data ? (
        <Center py="xl">
          <Loader />
        </Center>
      ) : (
        <>
          <SegmentedControl
            fullWidth
            value={tab}
            onChange={(value) => setTab(value as 'now' | 'past')}
            data={[
              { value: 'now', label: t('payroll.mine.thisMonth') },
              { value: 'past', label: t('payroll.mine.earlier') },
            ]}
          />
          {tab === 'now' ? <ThisMonth pay={pay.data} /> : <Earlier pay={pay.data} />}
        </>
      )}
    </Stack>
  )
}

function ThisMonth({ pay }: { pay: MyPay }) {
  const { t } = useTranslation()
  const month = formatMonthTitle(pay.month)
  return (
    <Stack gap="md">
      <Paper bg="teal.8" c="white" p="md" radius="md">
        <Text size="sm" opacity={0.85}>
          {t('payroll.mine.soFar', { month, day: formatDayMonth(pay.today) })}
        </Text>
        <Text fw={700} fz={32}>
          {formatMoney(pay.commission)}
        </Text>
        <Text size="sm">
          {t('payroll.mine.commissionFrom', {
            count: pay.services_count,
            amount: formatMoney(pay.services_value),
          })}
        </Text>
        {pay.pace_commission && (
          <Text size="sm" mt="xs" opacity={0.9}>
            {pay.base_salary && Number(pay.base_salary) > 0
              ? t('payroll.mine.paceWithBase', {
                  commission: formatNumber(pay.pace_commission),
                  base: formatNumber(pay.base_salary),
                })
              : t('payroll.mine.pace', { commission: formatNumber(pay.pace_commission) })}
          </Text>
        )}
      </Paper>

      <Group grow gap="sm" align="stretch">
        {pay.base_salary && (
          <Paper withBorder p="sm" radius="md">
            <Text size="xs" c="dimmed">
              {t('payroll.mine.base')}
            </Text>
            <Text fw={700}>{formatMoney(pay.base_salary)}</Text>
          </Paper>
        )}
        {pay.rates.length > 0 && (
          <Paper withBorder p="sm" radius="md">
            <Text size="xs" c="dimmed">
              {t('payroll.mine.rates')}
            </Text>
            <Text fw={700} size="sm">
              {pay.rates
                .map((line) =>
                  line.name ? `${line.name} ${formatRate(line.rate)}` : formatRate(line.rate),
                )
                .join(' · ')}
            </Text>
          </Paper>
        )}
      </Group>

      <Text fw={600}>{t('payroll.mine.services')}</Text>
      {pay.services.length === 0 ? (
        <Text size="sm" c="dimmed">
          {t('payroll.mine.noServices')}
        </Text>
      ) : (
        <Stack gap={0}>
          {pay.services.map((item, index) => (
            <Group
              key={`${item.date}-${index}`}
              justify="space-between"
              wrap="nowrap"
              py={8}
              style={
                index > 0
                  ? { borderTop: '1px solid var(--mantine-color-default-border)' }
                  : undefined
              }
            >
              <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
                <Text size="sm" c="dimmed" w={42} style={{ flexShrink: 0 }}>
                  {formatDayMonth(item.date)}
                </Text>
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={500} truncate>
                    {item.kind === 'addon' && '+ '}
                    {item.name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {[
                      formatMoney(item.price),
                      item.is_free ? '–' : formatRate(item.commission_rate),
                      ...serviceNotes(item).map((note) =>
                        note.kind === 'discount'
                          ? t('payroll.mine.discount', { percent: note.percent })
                          : t(`payroll.mine.${note.kind}`),
                      ),
                    ].join(' · ')}
                  </Text>
                </div>
              </Group>
              <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
                {formatMoney(item.commission_amount)}
              </Text>
            </Group>
          ))}
        </Stack>
      )}
    </Stack>
  )
}

function Earlier({ pay }: { pay: MyPay }) {
  const { t } = useTranslation()
  return (
    <Stack gap="sm">
      {pay.months.length === 0 ? (
        <Text size="sm" c="dimmed">
          {t('payroll.mine.noMonths')}
        </Text>
      ) : (
        pay.months.map((month) => (
          <Paper key={month.month} withBorder p="sm" radius="md">
            <Group justify="space-between" wrap="nowrap">
              <div>
                <Text fw={600} tt="capitalize">
                  {formatMonth(month.month.slice(0, 7))}
                </Text>
                <Text size="xs" c="dimmed">
                  {t('payroll.mine.monthLine', {
                    count: month.services_count,
                    commission: formatMoney(month.commission),
                  })}
                </Text>
              </div>
              <div style={{ textAlign: 'right' }}>
                <Text fw={700}>{formatMoney(month.net)}</Text>
                <Text size="xs" c="dimmed">
                  {t('payroll.mine.net')}
                </Text>
              </div>
            </Group>
          </Paper>
        ))
      )}
      <Text size="xs" c="dimmed">
        {t('payroll.mine.onlyApproved')}
      </Text>
    </Stack>
  )
}
