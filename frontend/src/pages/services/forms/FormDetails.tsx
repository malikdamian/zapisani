import { Alert, Badge, Button, Group, Menu, Modal, Paper, Stack, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconArchive,
  IconArrowBackUp,
  IconCursorText,
  IconEye,
  IconHistory,
} from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  getFormTemplatesListQueryKey,
  useFormTemplatesHistoryList,
  useFormTemplatesPartialUpdate,
  useFormTemplatesPublishCreate,
} from '../../../api/generated/form-templates/form-templates'
import type { FormTemplate, PatchedFormTemplateRequest } from '../../../api/generated/model'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MoreButton } from '../../../components/MoreButton'
import { StickyFooter } from '../../../components/StickyFooter'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { formatDate } from '../../../lib/format'
import { ServicePicker } from '../ServicePicker'
import { ContentEditor } from './ContentEditor'
import { FormNameModal } from './FormNameModal'
import { FormPreview } from './FormPreview'
import {
  blocksOf,
  contentOf,
  formState,
  sameContent,
  shareQuestions,
  shownVersion,
  takenServices,
} from './forms'

type Props = { template: FormTemplate; templates: readonly FormTemplate[] }

/** One form: its content, versions and services. Mount it with a key per template. */
export function FormDetails({ template, templates }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const version = shownVersion(template)
  const saved = contentOf(version?.blocks ?? [])
  const savedServices = new Set(template.services)
  const [content, setContent] = useState(saved)
  const [services, setServices] = useState<ReadonlySet<number>>(savedServices)
  // The version in use opens for reading, so nobody starts a new one by accident.
  const [editing, setEditing] = useState(template.draft !== null)
  const [error, setError] = useState<string>()
  const [dialog, setDialog] = useState<'approve' | 'preview' | 'name' | 'history'>()
  const [opened, dialogState] = useDisclosure()
  const open = (next: typeof dialog) => {
    setDialog(next)
    dialogState.open()
  }

  const store = (item: FormTemplate) =>
    queryClient.setQueryData<FormTemplate[]>(getFormTemplatesListQueryKey(), (all) =>
      all?.map((other) => (other.id === item.id ? item : other)),
    )
  const failed = (problem: unknown) => {
    const messages = apiErrorMessages(problem)
    setError(messages.message ?? (Object.values(messages.fields).join(' ') || t('errors.generic')))
  }
  const mutation = { meta: { errorHandledInline: true }, onError: failed }
  const update = useFormTemplatesPartialUpdate({ mutation })
  const publish = useFormTemplatesPublishCreate({ mutation })
  const history = useFormTemplatesHistoryList(template.id, {
    query: { enabled: opened && dialog === 'history' },
  })

  const changedContent = !sameContent(content, saved)
  const changedServices =
    services.size !== savedServices.size || [...services].some((id) => !savedServices.has(id))
  const dirty = changedContent || changedServices
  const busy = update.isPending || publish.isPending

  const save = async (data: PatchedFormTemplateRequest) => {
    setError(undefined)
    const item = await update.mutateAsync({ id: template.id, data })
    store(item)
    setContent(contentOf(shownVersion(item)?.blocks ?? []))
    setServices(new Set(item.services))
    return item
  }
  const changes = (): PatchedFormTemplateRequest => ({
    ...(changedContent && { blocks: blocksOf(shareQuestions(content, template, templates)) }),
    ...(changedServices && { services: [...services] }),
  })
  // A failed save is shown by onError; here it only stops what comes after it.
  const run = (work: () => Promise<unknown>) => void work().catch(() => undefined)
  const saveChanges = () =>
    run(async () => {
      const item = await save(changes())
      setEditing(item.draft !== null)
      notifications.show({
        color: 'green',
        message: t(changedContent ? 'forms.notify.draftSaved' : 'forms.notify.servicesSaved'),
      })
    })
  const approve = () =>
    run(async () => {
      dialogState.close()
      if (dirty) await save(changes())
      const item = await publish.mutateAsync({ id: template.id })
      store(item)
      setEditing(false)
      notifications.show({
        color: 'green',
        message: t('forms.notify.approved', { number: item.current?.number }),
      })
    })
  const dropDraft = () =>
    run(async () => {
      await save({ blocks: [...(template.current?.blocks ?? [])] })
      setEditing(false)
    })
  const setArchived = (is_archived: boolean) =>
    run(async () => {
      await save({ is_archived })
      notifications.show({
        color: 'green',
        message: t(is_archived ? 'forms.notify.archived' : 'forms.notify.restored', {
          name: template.name,
        }),
      })
    })

  const state = formState(template)
  const isCommon = template.kind === 'common'
  const readOnly = !editing || Boolean(template.is_archived)
  const common = templates.find((item) => item.kind === 'common')?.current

  return (
    <Group align="flex-start" gap="md" wrap="wrap" style={{ flex: 1, minWidth: 0 }}>
      <Paper withBorder radius="md" p="md" style={{ flex: '1 1 460px', minWidth: 0 }}>
        <Stack>
          <Group justify="space-between" align="flex-start" wrap="wrap">
            <div style={{ flex: '1 1 240px', minWidth: 0 }}>
              <Group gap="xs">
                <Title order={3} size="h4">
                  {template.name}
                </Title>
                {template.is_archived && (
                  <Badge color="gray" variant="light">
                    {t('forms.archivedBadge')}
                  </Badge>
                )}
              </Group>
              <Text size="sm" c="dimmed">
                {template.current?.published_at
                  ? t('forms.approvedBy', {
                      number: template.current.number,
                      date: formatDate(template.current.published_at),
                      name: template.current.published_by,
                    })
                  : t('forms.neverApproved')}
              </Text>
            </div>
            <Group gap="xs">
              {!template.is_archived &&
                (editing ? (
                  <Button
                    disabled={!template.draft && !changedContent}
                    loading={busy}
                    onClick={() => open('approve')}
                  >
                    {t('forms.approve')}
                  </Button>
                ) : (
                  <Button variant="default" onClick={() => setEditing(true)}>
                    {t('forms.newVersion')}
                  </Button>
                ))}
              <Menu position="bottom-end" withinPortal>
                <Menu.Target>
                  <MoreButton label={t('common.menu', { name: template.name })} />
                </Menu.Target>
                <Menu.Dropdown>
                  {!isCommon && (
                    <Menu.Item
                      leftSection={<IconCursorText size={16} />}
                      onClick={() => open('name')}
                    >
                      {t('forms.rename')}
                    </Menu.Item>
                  )}
                  <Menu.Item
                    leftSection={<IconHistory size={16} />}
                    onClick={() => open('history')}
                  >
                    {t('services.history')}
                  </Menu.Item>
                  {template.current && template.draft && (
                    <Menu.Item
                      leftSection={<IconArrowBackUp size={16} />}
                      color="red"
                      disabled={busy}
                      onClick={dropDraft}
                    >
                      {t('forms.dropDraft')}
                    </Menu.Item>
                  )}
                  {!isCommon && (
                    <Menu.Item
                      leftSection={<IconArchive size={16} />}
                      color={template.is_archived ? undefined : 'red'}
                      disabled={busy || dirty}
                      onClick={() => setArchived(!template.is_archived)}
                    >
                      {t(template.is_archived ? 'common.restore' : 'common.archive')}
                    </Menu.Item>
                  )}
                </Menu.Dropdown>
              </Menu>
            </Group>
          </Group>
          {template.is_example && <Alert color="orange">{t('forms.exampleNote')}</Alert>}
          {state.key === 'inUseWithDraft' && (
            <Alert color="blue">{t('forms.draftNote', { number: state.number })}</Alert>
          )}
          {error && (
            <Alert color="red" role="alert">
              {error}
            </Alert>
          )}
          <ContentEditor
            kind={template.kind}
            content={content}
            readOnly={readOnly}
            onChange={setContent}
          />
          {dirty && (
            <StickyFooter justify="space-between">
              <Text size="sm" c="dimmed">
                {t('common.unsaved')}
              </Text>
              <Group gap="xs">
                <Button
                  variant="default"
                  onClick={() => {
                    setContent(saved)
                    setServices(savedServices)
                    setError(undefined)
                  }}
                >
                  {t('forms.discard')}
                </Button>
                <Button loading={busy} onClick={saveChanges}>
                  {t(changedContent ? 'forms.saveDraft' : 'common.save')}
                </Button>
              </Group>
            </StickyFooter>
          )}
        </Stack>
      </Paper>
      {!isCommon && (
        <Paper withBorder radius="md" p="md" w={{ base: '100%', md: 280 }}>
          <Stack gap="sm">
            {template.kind === 'consent' && (
              <Button
                variant="default"
                leftSection={<IconEye size={16} />}
                onClick={() => open('preview')}
              >
                {t('forms.preview.open')}
              </Button>
            )}
            <Title order={4} size="h5">
              {t('forms.services', { count: services.size })}
            </Title>
            {!template.is_archived && (
              <ServicePicker
                selected={services}
                taken={takenServices(template, templates)}
                takenLabel={(name) => t('forms.takenBy', { name })}
                onChange={setServices}
              />
            )}
          </Stack>
        </Paper>
      )}

      <UnsavedGuard when={dirty} search />
      <Modal
        opened={opened && dialog === 'approve'}
        onClose={dialogState.close}
        title={t('forms.approveTitle')}
      >
        <Stack>
          <Text size="sm">
            {t(template.kind === 'record' ? 'forms.approveRecord' : 'forms.approveText')}
          </Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={dialogState.close}>
              {t('common.cancel')}
            </Button>
            <Button onClick={approve} data-autofocus>
              {t('forms.approve')}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <FormPreview
        opened={opened && dialog === 'preview'}
        onClose={dialogState.close}
        name={template.name}
        content={content}
        common={common ? contentOf(common.blocks) : undefined}
      />
      <FormNameModal
        opened={opened && dialog === 'name'}
        onClose={dialogState.close}
        template={template}
        onSaved={store}
      />
      <HistoryDrawer
        opened={opened && dialog === 'history'}
        onClose={dialogState.close}
        subject={template.name}
        history={history}
      />
    </Group>
  )
}
