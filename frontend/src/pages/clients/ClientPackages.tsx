import {
  Box,
  Button,
  Collapse,
  Drawer,
  Group,
  Paper,
  Stack,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure, useMediaQuery } from '@mantine/hooks'
import { IconChevronDown, IconChevronRight, IconTicket } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import type { Client, Package } from '../../api/generated/model'
import { usePackagesList } from '../../api/generated/packages/packages'
import { useCurrentUser } from '../../auth/useMe'
import { Owed, PackageName, TreatmentsLeft, ValidUntil } from '../packages/PackageCells'
import { PackageDetails } from '../packages/PackageDetails'
import { byState, readsPackages, sellsPackages } from '../packages/packages'

/** Her karnety on the client card (PKG-5): what is left, until when, and what she still owes. */
export function ClientPackages({ client }: { client: Client }) {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const isPhone = useMediaQuery('(max-width: 47.99em)')
  const packages = usePackagesList(
    { client: client.id, status: 'all' },
    { query: { enabled: readsPackages(me) } },
  )
  const [selected, setSelected] = useState<number | null>(null)
  const [finishedOpened, finishedState] = useDisclosure()
  const { open, finished } = byState(packages.data ?? [])
  const sells = sellsPackages(me) && !client.is_archived && !client.merged_into

  if (!packages.data || (packages.data.length === 0 && !sells)) return null
  const row = (item: Package) => (
    <PackageRow key={item.id} item={item} onOpen={() => setSelected(item.id)} />
  )
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={600}>{t('packages.onCard.title')}</Text>
          {sells && (
            <Button
              component={Link}
              to={`/vouchers/packages/sell?client=${client.id}`}
              size="xs"
              variant="default"
              leftSection={<IconTicket size={16} />}
            >
              {t('packages.sell.title')}
            </Button>
          )}
        </Group>
        {open.length === 0 && (
          <Text size="sm" c="dimmed">
            {t('packages.onCard.empty')}
          </Text>
        )}
        {open.map(row)}
        {finished.length > 0 && (
          <>
            <UnstyledButton
              data-touch
              w="fit-content"
              aria-expanded={finishedOpened}
              onClick={finishedState.toggle}
            >
              <Group gap={4}>
                {finishedOpened ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                <Text size="sm" c="dimmed">
                  {t('packages.onCard.finished', { count: finished.length })}
                </Text>
              </Group>
            </UnstyledButton>
            <Collapse expanded={finishedOpened}>
              <Stack gap="xs">{finished.map(row)}</Stack>
            </Collapse>
          </>
        )}
      </Stack>
      <Drawer
        opened={selected !== null}
        onClose={() => setSelected(null)}
        position="right"
        withCloseButton={false}
        size={isPhone ? '100%' : 'md'}
      >
        {selected !== null && (
          <PackageDetails key={selected} id={selected} onClose={() => setSelected(null)} />
        )}
      </Drawer>
    </Paper>
  )
}

function PackageRow({ item, onOpen }: { item: Package; onOpen: () => void }) {
  const { t } = useTranslation()
  return (
    <UnstyledButton
      onClick={onOpen}
      py="xs"
      style={{ borderTop: '1px solid var(--mantine-color-gray-2)' }}
    >
      <Group gap="md" align="flex-start">
        <Box fw={600} flex="1 1 200px">
          <PackageName item={item} />
        </Box>
        <Box flex="1 1 150px">
          <TreatmentsLeft item={item} />
        </Box>
        <Box flex="1 1 120px">
          <Group gap={4}>
            <Text size="sm" c="dimmed">
              {t('packages.onCard.until')}
            </Text>
            <ValidUntil item={item} />
          </Group>
          <Owed item={item} />
        </Box>
      </Group>
    </UnstyledButton>
  )
}
