import {
  Alert,
  Anchor,
  Button,
  Group,
  Menu,
  Modal,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconCursorText, IconHistory, IconPlus } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import {
  getMessagingCareSetsListQueryKey,
  useMessagingCareSetsApproveCreate,
  useMessagingCareSetsHistoryList,
  useMessagingCareSetsPartialUpdate,
} from '../../../api/generated/messaging/messaging'
import type { CareSet } from '../../../api/generated/model'
import { useServicesCategoriesList } from '../../../api/generated/services/services'
import { HistoryDrawer } from '../../../components/HistoryDrawer'
import { MoreButton } from '../../../components/MoreButton'
import { StickyFooter } from '../../../components/StickyFooter'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { formatDate } from '../../../lib/format'
import type { Settings } from '../messaging'
import { messagesTabs } from '../tabs'
import {
  careState,
  type DraftMessage,
  draftOf,
  errorsOf,
  keyAfterSave,
  MAX_DAYS,
  MAX_HOURS,
  MAX_MESSAGES,
  missingSalonData,
  newMessage,
  type Problem,
  problemsOf,
  reminderProblem,
  requestOf,
  sameMessages,
} from './care'
import { CareNameModal } from './CareNameModal'
import { CareServicesModal } from './CareServicesModal'
import { MessageEditor } from './MessageEditor'

const SERVICES_SHOWN = 3

type Props = { careSet: CareSet; all: readonly CareSet[]; settings: Settings }

/** One set: its services, state and messages. Mount it with a key per set. */
export function CareDetails({ careSet, all, settings }: Props) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const saved = careSet.messages.map(draftOf)
  const [messages, setMessages] = useState(saved)
  const [shownKey, setShownKey] = useState<string | undefined>(saved[0]?.key)
  const [checked, setChecked] = useState(false)
  const [errors, setErrors] = useState<ReturnType<typeof apiErrorMessages>>({ fields: {} })
  const added = useRef(0)
  const [dialog, setDialog] = useState<'approve' | 'services' | 'name' | 'history'>()
  const [opened, dialogState] = useDisclosure()
  const open = (next: typeof dialog) => {
    setDialog(next)
    dialogState.open()
  }

  const store = (item: CareSet) =>
    queryClient.setQueryData<CareSet[]>(getMessagingCareSetsListQueryKey(), (sets) =>
      sets?.map((other) => (other.id === item.id ? item : other)),
    )
  const mutation = {
    meta: { errorHandledInline: true },
    onError: (error: unknown) => {
      const found = apiErrorMessages(error)
      const own = Object.keys(found.fields).some((key) => /^messages\.\d/.test(key))
      const message =
        found.message ??
        (own ? undefined : Object.values(found.fields).join(' ') || t('errors.generic'))
      setErrors({ ...found, message })
      const first = messages.findIndex((_, index) => hasErrors(errorsOf(found.fields, index)))
      if (first >= 0) setShownKey(messages[first].key)
    },
  }
  const update = useMessagingCareSetsPartialUpdate({ mutation })
  const approval = useMessagingCareSetsApproveCreate({ mutation })
  const history = useMessagingCareSetsHistoryList(careSet.id, {
    query: { enabled: opened && dialog === 'history' },
  })

  const dirty = !sameMessages(messages, saved)
  const busy = update.isPending || approval.isPending
  const state = careState(careSet)
  const shown = messages.find((message) => message.key === shownKey) ?? messages[0]
  const shownIndex = messages.findIndex((message) => message === shown)
  const reminder = reminderProblem(messages, settings)
  const missing = missingSalonData(messages, settings)

  const change = (next: DraftMessage[]) => {
    setMessages(next)
    // The backend's errors are about the texts as they were sent.
    setErrors({ fields: {} })
  }
  const reset = () => {
    change(saved)
    setChecked(false)
  }
  const addMessage = () => {
    added.current += 1
    const message = newMessage(`new-${added.current}`)
    change([...messages, message])
    setShownKey(message.key)
    setChecked(false)
  }
  /** False when something has to be corrected first; its message opens. */
  const isValid = (): boolean => {
    const wrong = messages.find((message) => hasErrors(problemsOf(message)))
    setChecked(Boolean(wrong))
    if (wrong) setShownKey(wrong.key)
    return !wrong
  }
  const saveMessages = async () => {
    const item = await update.mutateAsync({
      id: careSet.id,
      data: { messages: messages.map(requestOf) },
    })
    store(item)
    const next = item.messages.map(draftOf)
    setShownKey(keyAfterSave(shown, messages, next))
    change(next)
  }
  // A failed request is shown by onError; here it only stops what comes after it.
  const run = (work: () => Promise<unknown>) => void work().catch(() => undefined)
  const save = () => {
    if (!isValid()) return
    run(async () => {
      await saveMessages()
      notifications.show({ color: 'green', message: t('care.notify.saved') })
    })
  }
  const approve = () =>
    run(async () => {
      dialogState.close()
      if (dirty) await saveMessages()
      store(await approval.mutateAsync({ id: careSet.id }))
      notifications.show({
        color: 'green',
        message: t('care.notify.approved', { name: careSet.name }),
      })
    })
  const setActive = (is_active: boolean) =>
    run(async () => {
      store(await update.mutateAsync({ id: careSet.id, data: { is_active } }))
      notifications.show({
        color: 'green',
        message: t(is_active ? 'care.notify.on' : 'care.notify.off', { name: careSet.name }),
      })
    })

  const problemText = (problem: Problem | undefined) =>
    problem &&
    {
      required: t('validation.required'),
      days: t('care.daysInvalid', { max: MAX_DAYS }),
      hours: t('care.hoursInvalid', { max: MAX_HOURS }),
    }[problem]
  const fieldErrors = (message: DraftMessage, index: number) => {
    const problems = checked ? problemsOf(message) : {}
    return {
      ...Object.fromEntries(
        Object.entries(problems).map(([field, problem]) => [field, problemText(problem)]),
      ),
      ...errorsOf(errors.fields, index),
    }
  }
  const title = (message: DraftMessage): string => {
    if (message.moment !== 'before') return t(`care.title.${message.moment}`)
    return message.days === ''
      ? t('care.title.beforeEmpty')
      : t('care.title.before', { count: message.days })
  }
  const when = (message: DraftMessage): string => {
    if (message.moment === 'before') {
      return t('care.when.before', { time: settings.care_send_time.slice(0, 5) })
    }
    if (message.moment === 'after') {
      return message.hours
        ? t('care.when.afterHours', { count: message.hours })
        : t('care.when.afterNow')
    }
    return settings.reminders_enabled
      ? t(`messaging.when.reminderTimings.${settings.reminder_timing}`)
      : t('care.when.reminderOff')
  }

  return (
    <Paper withBorder radius="md" p="md" style={{ flex: '1 1 480px', minWidth: 0 }}>
      <Stack>
        <Group justify="space-between" align="flex-start">
          <div style={{ flex: '1 1 260px', minWidth: 0 }}>
            <Title order={3} size="h4">
              {careSet.name}
            </Title>
            <Text size="sm" c="dimmed">
              <ServiceNames services={careSet.services ?? []} />{' '}
              <Anchor component="button" size="sm" fw={600} onClick={() => open('services')}>
                {t('care.changeServices')}
              </Anchor>
            </Text>
            {careSet.approved_at && (
              <Text size="sm" c="dimmed">
                {t('care.approvedBy', {
                  date: formatDate(careSet.approved_at),
                  name: careSet.approved_by,
                })}
              </Text>
            )}
          </div>
          <Group gap="xs">
            {careSet.approved_at ? (
              <Button
                variant="default"
                loading={update.isPending}
                onClick={() => setActive(!careSet.is_active)}
              >
                {t(careSet.is_active ? 'care.turnOff' : 'care.turnOn')}
              </Button>
            ) : (
              <Button
                loading={busy}
                disabled={messages.length === 0}
                onClick={() => isValid() && open('approve')}
              >
                {t('care.approve')}
              </Button>
            )}
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <MoreButton label={t('common.menu', { name: careSet.name })} />
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item leftSection={<IconCursorText size={16} />} onClick={() => open('name')}>
                  {t('care.rename')}
                </Menu.Item>
                <Menu.Item leftSection={<IconHistory size={16} />} onClick={() => open('history')}>
                  {t('services.history')}
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>

        {state === 'example' && (
          <Alert color="orange">
            <strong>{t('care.exampleTitle')}</strong> {t('care.exampleNote')}
          </Alert>
        )}
        {state === 'draft' && <Alert color="orange">{t('care.draftNote')}</Alert>}
        {state === 'off' && <Alert color="gray">{t('care.offNote')}</Alert>}
        {state === 'noServices' && <Alert color="orange">{t('care.noServicesNote')}</Alert>}
        {reminder && (
          <Alert color="orange">
            {t(`care.reminder.${reminder}`)} <SettingsLink>{t('care.reminder.open')}</SettingsLink>
          </Alert>
        )}
        {missing.length > 0 && (
          <Alert color="orange">
            {t('care.missing', {
              names: missing.map((name) => t(`messaging.salonData.${name}`)).join(', '),
            })}{' '}
            <SettingsLink>{t('care.missingOpen')}</SettingsLink>
          </Alert>
        )}
        {errors.message && (
          <Alert color="red" role="alert">
            {errors.message}
          </Alert>
        )}

        <SimpleGrid
          cols={{ base: 1, xs: 2, lg: 3 }}
          spacing="xs"
          role="group"
          aria-label={t('care.tabs')}
        >
          {messages.map((message, index) => {
            const on = message === shown
            const wrong = hasErrors(fieldErrors(message, index))
            const color = wrong ? 'red' : 'brand'
            return (
              <UnstyledButton
                key={message.key}
                aria-pressed={on}
                onClick={() => setShownKey(message.key)}
                px="sm"
                py="xs"
                mih={60}
                bg={on ? 'var(--mantine-primary-color-light)' : undefined}
                style={{
                  borderRadius: 10,
                  border: `1px solid var(--mantine-color-${on || wrong ? `${color}-6` : 'default-border'})`,
                }}
              >
                <Text size="sm" fw={600}>
                  {title(message)}
                </Text>
                <Text size="xs" c="dimmed">
                  {when(message)}
                </Text>
              </UnstyledButton>
            )
          })}
          <Button
            variant="default"
            h={60}
            leftSection={<IconPlus size={16} />}
            disabled={messages.length >= MAX_MESSAGES}
            onClick={addMessage}
          >
            {t('care.addMessage')}
          </Button>
        </SimpleGrid>
        {messages.length >= MAX_MESSAGES && (
          <Text size="xs" c="dimmed">
            {t('care.maxMessages', { max: MAX_MESSAGES })}
          </Text>
        )}
        {shown ? (
          <MessageEditor
            key={shown.key}
            message={shown}
            settings={settings}
            reminderTaken={messages.some(
              (message) => message !== shown && message.moment === 'with_reminder',
            )}
            errors={fieldErrors(shown, shownIndex)}
            onChange={(changes) =>
              change(
                messages.map((message) =>
                  message === shown ? { ...message, ...changes } : message,
                ),
              )
            }
            onRemove={() => change(messages.filter((message) => message !== shown))}
          />
        ) : (
          <Text c="dimmed">{t('care.noMessages')}</Text>
        )}

        {dirty && (
          <StickyFooter justify="space-between">
            <Text size="sm" c="dimmed">
              {t('common.unsaved')}
            </Text>
            <Group gap="xs">
              <Button variant="default" onClick={reset}>
                {t('care.discard')}
              </Button>
              <Button loading={busy} onClick={save}>
                {t('common.save')}
              </Button>
            </Group>
          </StickyFooter>
        )}
      </Stack>

      <UnsavedGuard when={dirty} search />
      <Modal
        opened={opened && dialog === 'approve'}
        onClose={dialogState.close}
        title={t('care.approveTitle')}
      >
        <Stack>
          <Text size="sm">{t('care.approveText')}</Text>
          {!careSet.services?.length && <Alert color="orange">{t('care.approveNoServices')}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={dialogState.close}>
              {t('common.cancel')}
            </Button>
            <Button onClick={approve} data-autofocus>
              {t('care.approve')}
            </Button>
          </Group>
        </Stack>
      </Modal>
      <CareServicesModal
        opened={opened && dialog === 'services'}
        onClose={dialogState.close}
        careSet={careSet}
        all={all}
        onSaved={store}
      />
      <CareNameModal
        opened={opened && dialog === 'name'}
        onClose={dialogState.close}
        careSet={careSet}
        onSaved={store}
      />
      <HistoryDrawer
        opened={opened && dialog === 'history'}
        onClose={dialogState.close}
        subject={careSet.name}
        history={history}
      />
    </Paper>
  )
}

function hasErrors(errors: object): boolean {
  return Object.values(errors).some(Boolean)
}

function SettingsLink({ children }: { children: string }) {
  return (
    <Anchor component={Link} to={messagesTabs.settings.path} size="sm" fw={600}>
      {children}
    </Anchor>
  )
}

/** "Usługi: Laser pachy, Laser łydki, Laser bikini i jeszcze 6". */
function ServiceNames({ services }: { services: readonly number[] }) {
  const { t } = useTranslation()
  const categories = useServicesCategoriesList()
  if (services.length === 0) return t('care.servicesNone')
  const names = (categories.data ?? [])
    .flatMap((category) => category.services)
    .filter((service) => services.includes(service.id))
    .map((service) => service.name)
  const first = names.slice(0, SERVICES_SHOWN).join(', ')
  const more = names.length - SERVICES_SHOWN
  return t('care.services', {
    names: more > 0 ? t('care.andOthers', { names: first, count: more }) : first,
  })
}
