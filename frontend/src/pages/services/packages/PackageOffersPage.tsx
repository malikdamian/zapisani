import {
  Alert,
  Badge,
  Box,
  Button,
  Center,
  Group,
  Loader,
  Menu,
  Paper,
  Stack,
  Switch,
  Table,
  Text,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconArchive, IconHistory, IconPencil } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import type { PackageOffer } from '../../../api/generated/model'
import {
  getPackageOffersListQueryKey,
  usePackageOffersHistoryList,
  usePackageOffersList,
  usePackageOffersPartialUpdate,
} from '../../../api/generated/package-offers/package-offers'
import { useCurrentUser } from '../../../auth/useMe'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MainAction } from '../../../components/MainAction'
import { MoreButton } from '../../../components/MoreButton'
import { formatPrice } from '../../../lib/format'
import { PackageOfferModal } from './PackageOfferModal'

type Dialog = { kind: 'edit'; offer?: PackageOffer } | { kind: 'history'; offer: PackageOffer }

/** Usługi › Karnety (PKG-3): the kinds of karnety the salon sells. */
export function PackageOffersPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const canManage = me.permissions.includes('manage_services')
  const queryClient = useQueryClient()
  const offers = usePackageOffersList()
  const [showArchived, setShowArchived] = useState(false)
  // The dialog stays set while it closes, so its content does not vanish mid-animation.
  const [dialog, setDialog] = useState<Dialog>()
  const [opened, dialogState] = useDisclosure()
  const open = (next: Dialog) => {
    setDialog(next)
    dialogState.open()
  }
  const refresh = () => queryClient.invalidateQueries({ queryKey: getPackageOffersListQueryKey() })
  const update = usePackageOffersPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (offer) => {
        notifications.show({
          color: 'green',
          message: t(offer.is_archived ? 'packages.offers.archived' : 'packages.offers.restored', {
            name: offer.name,
          }),
        })
        void refresh()
      },
      // E.g. the VAT rates of its services differ now, so it cannot come back.
      onError: (problem) => {
        const messages = apiErrorMessages(problem)
        notifications.show({
          color: 'red',
          message: messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'),
        })
      },
    },
  })
  const history = usePackageOffersHistoryList(dialog?.offer?.id ?? 0, {
    query: { enabled: opened && dialog?.kind === 'history' },
  })
  const menu = (offer: PackageOffer) => (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <MoreButton label={t('common.menu', { name: offer.name })} />
      </Menu.Target>
      <Menu.Dropdown>
        {canManage && (
          <Menu.Item
            leftSection={<IconPencil size={16} />}
            onClick={() => open({ kind: 'edit', offer })}
          >
            {t('packages.offers.edit')}
          </Menu.Item>
        )}
        <Menu.Item
          leftSection={<IconHistory size={16} />}
          onClick={() => open({ kind: 'history', offer })}
        >
          {t('services.history')}
        </Menu.Item>
        {canManage && (
          <Menu.Item
            leftSection={<IconArchive size={16} />}
            color={offer.is_archived ? undefined : 'red'}
            onClick={() =>
              update.mutate({ id: offer.id, data: { is_archived: !offer.is_archived } })
            }
          >
            {t(offer.is_archived ? 'common.restore' : 'common.archive')}
          </Menu.Item>
        )}
      </Menu.Dropdown>
    </Menu>
  )

  const all = offers.data ?? []
  const shown = all.filter((offer) => showArchived || !offer.is_archived)

  return (
    <Stack>
      <Group justify="space-between">
        <Text size="sm" c="dimmed" maw={560}>
          {t('packages.offers.intro')}
        </Text>
        <Group>
          <Switch
            label={t('packages.offers.showArchived')}
            checked={showArchived}
            onChange={(event) => setShowArchived(event.currentTarget.checked)}
          />
          {canManage && (
            <MainAction onClick={() => open({ kind: 'edit' })}>
              {t('packages.offers.add')}
            </MainAction>
          )}
        </Group>
      </Group>

      {offers.isPending && (
        <Center p="xl">
          <Loader />
        </Center>
      )}
      {offers.isError && (
        <Alert color="red">
          <Group justify="space-between">
            {t('packages.sell.loadFailed')}
            <Button variant="white" color="red" size="xs" onClick={() => void offers.refetch()}>
              {t('common.retry')}
            </Button>
          </Group>
        </Alert>
      )}
      {offers.data && shown.length === 0 && (
        <Paper withBorder p="xl">
          <Text c="dimmed">{t('packages.offers.empty')}</Text>
        </Paper>
      )}
      {shown.length > 0 && (
        <>
          <Paper withBorder visibleFrom="sm">
            <Table verticalSpacing="sm" horizontalSpacing="md">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('packages.offers.name')}</Table.Th>
                  <Table.Th ta="right">{t('packages.offers.treatments')}</Table.Th>
                  <Table.Th ta="right">{t('packages.offers.price')}</Table.Th>
                  <Table.Th ta="right">{t('packages.details.oneTreatment')}</Table.Th>
                  <Table.Th>{t('packages.offers.validity')}</Table.Th>
                  <Table.Th w={50} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {shown.map((offer) => (
                  <Table.Tr key={offer.id} c={offer.is_archived ? 'dimmed' : undefined}>
                    <Table.Td>
                      <OfferName offer={offer} />
                    </Table.Td>
                    <Table.Td ta="right">{offer.treatments}</Table.Td>
                    <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                      {formatPrice(offer.price)}
                    </Table.Td>
                    <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                      {formatPrice(offer.treatment_price)}
                    </Table.Td>
                    <Table.Td>
                      {t('packages.months', { count: offer.validity_months ?? 18 })}
                    </Table.Td>
                    <Table.Td>{menu(offer)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Paper>
          <Stack hiddenFrom="sm" gap="xs">
            {shown.map((offer) => (
              <Paper key={offer.id} withBorder p="sm" opacity={offer.is_archived ? 0.6 : 1}>
                <Group justify="space-between" wrap="nowrap" align="flex-start">
                  <Box style={{ minWidth: 0 }}>
                    <OfferName offer={offer} />
                    <Text size="sm" mt={4}>
                      {[
                        t('packages.treatments', { count: offer.treatments }),
                        formatPrice(offer.price),
                        t('packages.validFor', { count: offer.validity_months ?? 18 }),
                      ].join(' · ')}
                    </Text>
                    <Text size="sm" c="dimmed">
                      {t('packages.offers.perTreatment', {
                        amount: formatPrice(offer.treatment_price),
                      })}
                    </Text>
                  </Box>
                  {menu(offer)}
                </Group>
              </Paper>
            ))}
          </Stack>
        </>
      )}

      <PackageOfferModal
        opened={opened && dialog?.kind === 'edit'}
        offer={dialog?.kind === 'edit' ? dialog.offer : undefined}
        onSaved={refresh}
        onClose={dialogState.close}
      />
      <HistoryDrawer
        opened={opened && dialog?.kind === 'history'}
        onClose={dialogState.close}
        subject={dialog?.offer?.name}
        history={history}
      />
    </Stack>
  )
}

function OfferName({ offer }: { offer: PackageOffer }) {
  const { t } = useTranslation()
  return (
    <>
      <Group gap="xs">
        <Text size="sm" fw={600}>
          {offer.name}
        </Text>
        {offer.is_archived && (
          <Badge color="gray" variant="light">
            {t('packages.offers.archivedBadge')}
          </Badge>
        )}
      </Group>
      <Text size="xs" c="dimmed">
        {offer.service_names.join(', ')}
      </Text>
    </>
  )
}
