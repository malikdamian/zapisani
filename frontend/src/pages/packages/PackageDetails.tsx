import {
  Alert,
  Badge,
  Button,
  CloseButton,
  Divider,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconHistory } from '@tabler/icons-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { PackageDetail, PackageUse } from '../../api/generated/model'
import { usePackagesHistoryList, usePackagesRetrieve } from '../../api/generated/packages/packages'
import { useCurrentUser } from '../../auth/useMe'
import { HistoryDrawer } from '../../components/HistoryDrawer'
import { formatDay, formatPrice } from '../../lib/format'
import { ClientLink } from '../clients/ClientLink'
import { InstalmentForm } from './InstalmentForm'
import { type PackageChange, PackageChangeModal } from './PackageChangeModal'
import { PackageDots } from './PackageDots'
import {
  owesMoney,
  PACKAGE_STATUS_COLOR,
  type PackageEvent,
  packageHistory,
  sellsPackages,
} from './packages'

type Props = { id: number; onClose: () => void }

/** A karnet's side panel (mockup "Karnety"): what is left, the money and the history. */
export function PackageDetails({ id, onClose }: Props) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const karnet = usePackagesRetrieve(id, { query: { meta: { errorHandledInline: true } } })
  const [paying, setPaying] = useState(false)
  const [change, setChange] = useState<PackageChange | null>(null)
  const [historyOpened, historyState] = useDisclosure()
  const changes = usePackagesHistoryList(id, { query: { enabled: historyOpened } })

  if (karnet.isPending) return <Loader size="sm" />
  if (karnet.isError) {
    return (
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Alert color="red">{t('packages.loadFailed')}</Alert>
        <CloseButton aria-label={t('common.close')} onClick={onClose} />
      </Group>
    )
  }
  const data = karnet.data
  const owes = owesMoney(data)

  return (
    <Stack gap="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div style={{ minWidth: 0 }}>
          <Text fw={700} size="lg">
            {t('packages.nameWithCount', {
              name: data.name,
              treatments: t('packages.treatments', { count: data.treatments }),
            })}
          </Text>
          <ClientLink id={data.client} fw={600}>
            {data.client_name}
          </ClientLink>
        </div>
        <CloseButton aria-label={t('common.close')} onClick={onClose} />
      </Group>
      <Group gap="sm">
        <Text fw={700}>{t('packages.left', { left: data.left, count: data.treatments })}</Text>
        <PackageDots treatments={data.treatments} left={data.left} />
        {data.status !== 'active' && (
          <Badge color={PACKAGE_STATUS_COLOR[data.status]} variant="light">
            {t(`packages.status.${data.status}`)}
          </Badge>
        )}
      </Group>
      {data.status === 'ended' && data.end_reason && (
        <Text size="sm" c="dimmed">
          {t('packages.endedBecause', { reason: data.end_reason })}
        </Text>
      )}
      <Divider />
      <Stack gap={6}>
        <Line label={t('packages.details.services')}>{data.service_names.join(', ')}</Line>
        <Line label={t('packages.details.price')}>{formatPrice(data.price)}</Line>
        <Line label={t('packages.details.paid')}>
          {formatPrice(data.paid)}
          {Number(data.paid_before) > 0 && (
            <Text size="xs" c="dimmed">
              {t('packages.details.paidBefore', { amount: formatPrice(data.paid_before) })}
            </Text>
          )}
        </Line>
        {data.next_value !== null && (
          <Line label={t('packages.details.oneTreatment')}>{formatPrice(data.next_value)}</Line>
        )}
        <Line label={t('packages.columns.validUntil')}>{formatDay(data.valid_until)}</Line>
      </Stack>
      {data.note && <Text size="sm">{data.note}</Text>}
      {owes && !paying && (
        <Paper bg="orange.0" p="sm" radius="md">
          <Group justify="space-between" gap="sm">
            <Text fw={700} c="orange.9">
              {t('packages.owed', { amount: formatPrice(data.owed) })}
            </Text>
            {sellsPackages(me) && (
              <Button variant="default" onClick={() => setPaying(true)}>
                {t('packages.instalment.button')}
              </Button>
            )}
          </Group>
        </Paper>
      )}
      {paying && <InstalmentForm karnet={data} onDone={() => setPaying(false)} />}
      <Divider />
      <History karnet={data} />
      <Divider />
      <Group gap="xs">
        {me.permissions.includes('manage_finance') && data.status !== 'ended' && (
          <>
            <Button variant="default" onClick={() => setChange('extend')}>
              {t('packages.extend.button')}
            </Button>
            <Button variant="default" onClick={() => setChange('correct')}>
              {t('packages.correct.button')}
            </Button>
            <Button variant="default" c="red.8" onClick={() => setChange('end')}>
              {t('packages.end.button')}
            </Button>
          </>
        )}
        <Button
          variant="subtle"
          leftSection={<IconHistory size={16} />}
          onClick={historyState.open}
        >
          {t('history.title')}
        </Button>
      </Group>
      <PackageChangeModal karnet={data} change={change} onClose={() => setChange(null)} />
      <HistoryDrawer
        opened={historyOpened}
        onClose={historyState.close}
        subject={data.name}
        history={changes}
      />
    </Stack>
  )
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Group justify="space-between" wrap="nowrap" align="flex-start">
      <Text size="sm" c="dimmed" style={{ flexShrink: 0 }}>
        {label}
      </Text>
      <Text size="sm" ta="right" component="div">
        {children}
      </Text>
    </Group>
  )
}

function History({ karnet }: { karnet: PackageDetail }) {
  const { t } = useTranslation()
  const history = packageHistory(karnet)
  return (
    <Stack gap="xs">
      <Text fw={600}>{t('packages.history.title')}</Text>
      {history.length === 0 && (
        <Text size="sm" c="dimmed">
          {t('packages.history.empty')}
        </Text>
      )}
      {history.map((event) => (
        <Group
          key={
            event.kind === 'use'
              ? `use-${event.use.id}`
              : event.kind === 'payment'
                ? `payment-${event.payment.sale}`
                : 'refund'
          }
          gap="sm"
          wrap="nowrap"
          align="flex-start"
        >
          <Text size="sm" c="dimmed" w={80} style={{ flexShrink: 0 }}>
            {formatDay(event.date)}
          </Text>
          <EventText event={event} treatments={karnet.treatments} />
          {event.kind !== 'use' && (
            <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>
              {event.kind === 'payment'
                ? formatPrice(event.payment.amount)
                : `−${formatPrice(event.refund.amount)}`}
            </Text>
          )}
        </Group>
      ))}
    </Stack>
  )
}

function EventText({ event, treatments }: { event: PackageEvent; treatments: number }) {
  const { t } = useTranslation()
  const describeUse = (use: PackageUse) => {
    const place = { number: use.number, count: treatments }
    if (use.kind === 'treatment') return t('packages.history.treatment', place)
    if (use.kind === 'no_show') return t('packages.history.noShow', place)
    if (use.kind === 'earlier') return t('packages.history.earlier', { count: use.count })
    return use.count > 0
      ? t('packages.history.takenOff', { count: use.count })
      : t('packages.history.givenBack', { count: -use.count })
  }
  let what: string
  let who: string | null
  if (event.kind === 'use') {
    what = describeUse(event.use)
    const { use } = event
    const marked =
      (use.kind === 'no_show' || use.kind === 'correction') &&
      use.created_by_name &&
      t('packages.history.markedBy', { name: use.created_by_name })
    who = [use.service_name, use.staff_member_name, use.note, marked].filter(Boolean).join(' · ')
  } else if (event.kind === 'refund') {
    what = t('packages.history.refund', {
      method: t(`checkout.methods.${event.refund.method}`),
    })
    who = null
  } else {
    const { payment } = event
    // In a checkout a karnet can pay for a service of the same sale, never for another karnet.
    const methods = payment.methods
      .filter((method) => method !== 'package')
      .map((method) => t(`checkout.methods.${method}`))
      .join(', ')
    what = t(payment.is_sale ? 'packages.history.sale' : 'packages.history.instalment', { methods })
    who = payment.received_by_name && t('visitPanel.receivedBy', { name: payment.received_by_name })
  }
  return (
    <div style={{ flex: 1, minWidth: 0 }}>
      <Text size="sm">{what}</Text>
      {who && (
        <Text size="xs" c="dimmed">
          {who}
        </Text>
      )}
    </div>
  )
}
