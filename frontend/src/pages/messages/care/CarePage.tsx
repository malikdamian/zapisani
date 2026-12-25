import { Alert, Button, Group, NavLink, Paper, Select, Skeleton, Stack, Text } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'

import {
  getMessagingCareSetsListQueryKey,
  useMessagingCareSetsList,
  useMessagingCareSetsLoadExamplesCreate,
  useMessagingSettingsRetrieve,
} from '../../../api/generated/messaging/messaging'
import type { CareSet } from '../../../api/generated/model'
import type { Settings } from '../messaging'
import { careState } from './care'
import { CareDetails } from './CareDetails'
import { CareNameModal } from './CareNameModal'

/** SMS i e-mail > Zalecenia (docs/mockups/step11/Zalecenia.dc.html). */
export function CarePage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const sets = useMessagingCareSetsList()
  const settings = useMessagingSettingsRetrieve()
  const [params, setParams] = useSearchParams()
  const [adding, add] = useDisclosure()
  const setAll = (all: CareSet[]) =>
    queryClient.setQueryData(getMessagingCareSetsListQueryKey(), all)
  const examples = useMessagingCareSetsLoadExamplesCreate({ mutation: { onSuccess: setAll } })

  if (sets.isError || settings.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('care.loadFailed')}
          <Button
            variant="white"
            color="red"
            size="xs"
            onClick={() => {
              void sets.refetch()
              void settings.refetch()
            }}
          >
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (!sets.data || !settings.data) return <Skeleton h={520} />

  const all = sets.data
  const selected = all.find((set) => String(set.id) === params.get('set')) ?? all[0]
  const select = (id: number) => setParams({ set: String(id) }, { replace: true })
  const describe = (set: CareSet): string =>
    t('care.listItem', {
      state: t(`care.states.${careState(set)}`),
      messages: t('care.messages', { count: set.messages.length }),
    })
  const buttons = (
    <>
      <Button variant="default" onClick={add.open}>
        {t('care.addSet')}
      </Button>
      <Button variant="default" loading={examples.isPending} onClick={() => examples.mutate()}>
        {t('care.loadExamples')}
      </Button>
    </>
  )

  return (
    <>
      {selected ? (
        <Group align="flex-start" gap="md" wrap="wrap">
          <Stack w={{ base: '100%', md: 270 }} gap="xs">
            <Select
              hiddenFrom="md"
              label={t('care.choose')}
              allowDeselect={false}
              value={String(selected.id)}
              onChange={(id) => id && select(Number(id))}
              data={all.map((set) => ({
                value: String(set.id),
                label: `${set.name} (${t(`care.states.${careState(set)}`)})`,
              }))}
            />
            <Paper withBorder radius="md" p={6} visibleFrom="md">
              {all.map((set) => (
                <NavLink
                  key={set.id}
                  active={set === selected}
                  onClick={() => select(set.id)}
                  label={set.name}
                  description={describe(set)}
                  styles={{ root: { borderRadius: 8 } }}
                />
              ))}
            </Paper>
            {buttons}
          </Stack>
          <CareDetails
            key={selected.id}
            careSet={selected}
            all={all}
            settings={settings.data as Settings}
          />
        </Group>
      ) : (
        <Paper withBorder p="xl" radius="md">
          <Stack align="flex-start">
            <Text>{t('care.empty')}</Text>
            <Group>{buttons}</Group>
          </Stack>
        </Paper>
      )}
      <CareNameModal
        opened={adding}
        onClose={add.close}
        onSaved={(set) => {
          setAll([...all, set])
          select(set.id)
        }}
      />
    </>
  )
}
