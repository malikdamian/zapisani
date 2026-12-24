import {
  Alert,
  Anchor,
  Button,
  Group,
  NavLink,
  Paper,
  Select,
  Skeleton,
  Stack,
  Switch,
  Text,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'

import {
  getFormTemplatesListQueryKey,
  useFormTemplatesList,
  useFormTemplatesLoadExamplesCreate,
} from '../../../api/generated/form-templates/form-templates'
import type { FormTemplate } from '../../../api/generated/model'
import { useCurrentUser } from '../../../auth/useMe'
import { settingsTabs } from '../../settings/tabs'
import { FormDetails } from './FormDetails'
import { FormNameModal } from './FormNameModal'
import { useFormStateLabel } from './useFormStateLabel'

const KINDS = ['consent', 'record'] as const

/** Usługi > Wzory kart (docs/mockups/step10/WzoryKart.dc.html). */
export function FormTemplatesPage() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const templates = useFormTemplatesList()
  const stateLabel = useFormStateLabel()
  const [params, setParams] = useSearchParams()
  const [showArchived, setShowArchived] = useState(false)
  const [adding, add] = useDisclosure()
  const setAll = (all: FormTemplate[]) =>
    queryClient.setQueryData(getFormTemplatesListQueryKey(), all)
  const examples = useFormTemplatesLoadExamplesCreate({ mutation: { onSuccess: setAll } })

  if (templates.isError) {
    return (
      <Alert color="red">
        <Group justify="space-between">
          {t('forms.loadFailed')}
          <Button variant="white" color="red" size="xs" onClick={() => void templates.refetch()}>
            {t('common.retry')}
          </Button>
        </Group>
      </Alert>
    )
  }
  if (!templates.data) return <Skeleton h={520} />

  const all = templates.data
  const common = all.find((template) => template.kind === 'common')
  const shown = all.filter(
    (template) => template.kind !== 'common' && (showArchived || !template.is_archived),
  )
  const selected = shown.find((template) => String(template.id) === params.get('form')) ?? shown[0]
  const select = (id: number) => setParams({ form: String(id) }, { replace: true })
  const buttons = (
    <>
      <Button variant="default" onClick={add.open}>
        {t('forms.addTemplate')}
      </Button>
      <Button variant="default" loading={examples.isPending} onClick={() => examples.mutate()}>
        {t('forms.loadExamples')}
      </Button>
    </>
  )

  return (
    <Stack>
      {common?.current ? null : (
        <Alert color="orange">
          {t(common ? 'forms.commonNotApproved' : 'forms.commonMissing')}{' '}
          {common && me.permissions.includes('manage_settings') && (
            <Anchor component={Link} to={settingsTabs.forms.path} size="sm">
              {t('forms.openCommon')}
            </Anchor>
          )}
        </Alert>
      )}
      {all.some((template) => template.is_archived) && (
        <Switch
          label={t('forms.showArchived')}
          checked={showArchived}
          onChange={(event) => setShowArchived(event.currentTarget.checked)}
        />
      )}
      {shown.length === 0 ? (
        <Paper withBorder p="xl" radius="md">
          <Stack align="flex-start">
            <Text>{t('forms.empty')}</Text>
            <Group>{buttons}</Group>
          </Stack>
        </Paper>
      ) : (
        <Group align="flex-start" gap="md" wrap="wrap">
          <Stack w={{ base: '100%', sm: 260 }} gap="xs">
            <Select
              hiddenFrom="sm"
              label={t('forms.choose')}
              allowDeselect={false}
              value={selected ? String(selected.id) : null}
              onChange={(id) => id && select(Number(id))}
              data={KINDS.map((kind) => ({
                group: t(`forms.groups.${kind}`),
                items: shown
                  .filter((template) => template.kind === kind)
                  .map((template) => ({
                    value: String(template.id),
                    label: `${template.name} (${stateLabel(template)})`,
                  })),
              }))}
            />
            <Paper withBorder radius="md" p={6} visibleFrom="sm">
              {KINDS.map((kind) => {
                const group = shown.filter((template) => template.kind === kind)
                return (
                  group.length > 0 && (
                    <div key={kind}>
                      <Text size="xs" c="dimmed" fw={600} px="sm" pt="xs" pb={4}>
                        {t(`forms.groups.${kind}`)}
                      </Text>
                      {group.map((template) => (
                        <NavLink
                          key={template.id}
                          active={template === selected}
                          onClick={() => select(template.id)}
                          label={template.name}
                          description={stateLabel(template)}
                          opacity={template.is_archived ? 0.6 : 1}
                        />
                      ))}
                    </div>
                  )
                )
              })}
            </Paper>
            {buttons}
          </Stack>
          {selected && <FormDetails key={selected.id} template={selected} templates={all} />}
        </Group>
      )}
      <FormNameModal
        opened={adding}
        onClose={add.close}
        onSaved={(template) => {
          setAll([...all, template])
          select(template.id)
        }}
      />
    </Stack>
  )
}
