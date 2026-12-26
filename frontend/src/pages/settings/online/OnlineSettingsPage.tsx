import {
  Alert,
  Anchor,
  Box,
  Button,
  ColorInput,
  CopyButton,
  FileButton,
  Group,
  Image,
  List,
  NumberInput,
  SimpleGrid,
  Skeleton,
  Stack,
  Switch,
  Text,
  Textarea,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconCopy, IconPhoto } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import type { OnlineBookingSettings } from '../../../api/generated/model'
import {
  getOnlineSettingsLogoRetrieveUrl,
  getOnlineSettingsRetrieveQueryKey,
  useOnlineSettingsLogoCreate,
  useOnlineSettingsLogoDestroy,
  useOnlineSettingsPartialUpdate,
  useOnlineSettingsRetrieve,
} from '../../../api/generated/online/online'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { HEX_COLOR, readableWithWhiteText } from '../../staff/people/colors'
import { LoadFailed, Section } from '../salon/Section'
import {
  changedFields,
  type Draft,
  draftOf,
  LIMITS,
  LOGO_TYPES,
  logoProblem,
  MISSING_LINKS,
} from './online'

const MAX_WELCOME = 500
const MAX_TEXT = 20000

/** Ustawienia > Rezerwacja online (ONL-3): what the public page offers and says. */
export function OnlineSettingsPage() {
  const settings = useOnlineSettingsRetrieve()
  if (settings.isError) return <LoadFailed onRetry={() => void settings.refetch()} />
  if (!settings.data) return <Skeleton h={480} />
  return (
    <Stack gap="lg">
      <StatusSection saved={settings.data} />
      <LogoSection saved={settings.data} />
      {/* A new form for the saved values, so a save starts from what the server keeps. */}
      <SettingsForm key={JSON.stringify(draftOf(settings.data))} saved={settings.data} />
    </Stack>
  )
}

function useStoreSaved() {
  const queryClient = useQueryClient()
  return (saved: OnlineBookingSettings) =>
    queryClient.setQueryData(getOnlineSettingsRetrieveQueryKey(), saved)
}

function StatusSection({ saved }: { saved: OnlineBookingSettings }) {
  const { t } = useTranslation()
  const store = useStoreSaved()
  const update = useOnlineSettingsPartialUpdate({
    mutation: {
      onSuccess: (data) => {
        store(data)
        const key = data.is_enabled ? 'switchedOn' : 'switchedOff'
        notifications.show({ color: 'green', message: t(`onlineSettings.${key}`) })
      },
    },
  })
  const enabled = saved.is_enabled ?? false

  return (
    <Section title={t('onlineSettings.title')} description={t('onlineSettings.description')}>
      <Switch
        label={t('onlineSettings.enabled')}
        checked={enabled}
        disabled={update.isPending || (!enabled && saved.missing.length > 0)}
        onChange={(event) => update.mutate({ data: { is_enabled: event.currentTarget.checked } })}
      />
      {saved.missing.length > 0 && (
        <Alert
          color="orange"
          title={t(enabled ? 'onlineSettings.nothingToBook' : 'onlineSettings.fillIn')}
        >
          <List size="sm" spacing={4}>
            {saved.missing.map((item) => (
              <List.Item key={item}>
                <MissingLink to={MISSING_LINKS[item]}>
                  {t(`onlineSettings.missing.${item}`)}
                </MissingLink>
              </List.Item>
            ))}
          </List>
        </Alert>
      )}
      <Stack gap={4}>
        <Text size="sm" fw={500}>
          {t('onlineSettings.address')}
        </Text>
        <Group gap="xs">
          <Text style={{ overflowWrap: 'anywhere' }}>{saved.page_url}</Text>
          <CopyButton value={saved.page_url}>
            {({ copied, copy }) => (
              <Button
                size="compact-sm"
                variant="subtle"
                leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
                onClick={copy}
              >
                {t(copied ? 'onlineSettings.copied' : 'onlineSettings.copy')}
              </Button>
            )}
          </CopyButton>
        </Group>
        <Text size="xs" c="dimmed">
          {t(enabled ? 'onlineSettings.addressOn' : 'onlineSettings.addressOff')}
        </Text>
      </Stack>
    </Section>
  )
}

function MissingLink({ to, children }: { to: string; children: string }) {
  if (!to.startsWith('#')) {
    return (
      <Anchor component={Link} to={to} inherit>
        {children}
      </Anchor>
    )
  }
  return (
    <Anchor
      component="button"
      type="button"
      inherit
      ta="left"
      onClick={() => document.getElementById(to.slice(1))?.focus()}
    >
      {children}
    </Anchor>
  )
}

function LogoSection({ saved }: { saved: OnlineBookingSettings }) {
  const { t } = useTranslation()
  const store = useStoreSaved()
  const [problem, setProblem] = useState<string>()
  const upload = useOnlineSettingsLogoCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: store,
      onError: (error) => {
        const messages = apiErrorMessages(error)
        setProblem(messages.fields.file ?? messages.message ?? t('errors.generic'))
      },
    },
  })
  const remove = useOnlineSettingsLogoDestroy({ mutation: { onSuccess: store } })
  const choose = (file: File | null) => {
    if (!file) return
    const wrong = logoProblem(file)
    setProblem(wrong ? t(`onlineSettings.logo.${wrong}`) : undefined)
    if (!wrong) upload.mutate({ data: { file } })
  }

  return (
    <Section
      title={t('onlineSettings.logo.title')}
      description={t('onlineSettings.logo.description')}
    >
      {saved.logo_version && (
        <Image
          src={`${getOnlineSettingsLogoRetrieveUrl()}?v=${saved.logo_version}`}
          alt={t('onlineSettings.logo.alt')}
          h={80}
          w="auto"
          maw="100%"
          fit="contain"
          style={{ alignSelf: 'flex-start' }}
        />
      )}
      <Group gap="xs">
        <FileButton onChange={choose} accept={LOGO_TYPES.join(',')}>
          {(props) => (
            <Button
              {...props}
              variant="default"
              leftSection={<IconPhoto size={16} />}
              loading={upload.isPending}
            >
              {t(saved.logo_version ? 'onlineSettings.logo.change' : 'onlineSettings.logo.add')}
            </Button>
          )}
        </FileButton>
        {saved.logo_version && (
          <Button
            variant="subtle"
            color="red"
            loading={remove.isPending}
            onClick={() => remove.mutate()}
          >
            {t('onlineSettings.logo.remove')}
          </Button>
        )}
      </Group>
      {problem && (
        <Text size="sm" c="red" role="alert">
          {problem}
        </Text>
      )}
    </Section>
  )
}

function SettingsForm({ saved }: { saved: OnlineBookingSettings }) {
  const { t } = useTranslation()
  const store = useStoreSaved()
  const [draft, setDraft] = useState(() => draftOf(saved))
  const update = useOnlineSettingsPartialUpdate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: (data) => {
        store(data)
        notifications.show({ color: 'green', message: t('onlineSettings.saved') })
      },
    },
  })
  const errors = apiErrorMessages(update.error)
  const set = (changes: Partial<Draft>) => setDraft({ ...draft, ...changes })
  const changes = changedFields(saved, draft)
  const changed = Object.keys(changes).length > 0

  return (
    <>
      <UnsavedGuard when={changed} />
      <Section
        title={t('onlineSettings.limits.title')}
        description={t('onlineSettings.limits.description')}
      >
        <SimpleGrid cols={{ base: 1, md: 2 }} style={{ alignItems: 'end' }}>
          {LIMITS.map(({ field, min, max, unit }) => (
            <NumberInput
              key={field}
              label={t(`onlineSettings.limits.${field}`)}
              description={t(`onlineSettings.limits.${field}_hint`)}
              min={min}
              max={max}
              allowDecimal={false}
              allowNegative={false}
              suffix={
                unit ? ` ${t(`onlineSettings.limits.${unit}`, { count: draft[field] })}` : undefined
              }
              value={draft[field]}
              error={errors.fields[field]}
              onChange={(value) => set({ [field]: value === '' ? min : Number(value) })}
            />
          ))}
        </SimpleGrid>
      </Section>

      <Section title={t('onlineSettings.look.title')}>
        <ColorInput
          maw={420}
          label={t('onlineSettings.look.color')}
          description={t('onlineSettings.look.colorHint')}
          format="hex"
          value={draft.color}
          error={
            HEX_COLOR.test(draft.color)
              ? errors.fields.color
              : t('onlineSettings.look.colorInvalid')
          }
          onChange={(color) => set({ color: color.toUpperCase() })}
        />
        {HEX_COLOR.test(draft.color) && (
          <Group gap="sm">
            <Box
              px="md"
              py="xs"
              fw={600}
              bg={draft.color}
              c="white"
              style={{ borderRadius: 'var(--mantine-radius-md)' }}
            >
              {t('onlineSettings.look.sample')}
            </Box>
            {!readableWithWhiteText(draft.color) && (
              <Text size="sm" c="orange.8" role="status" style={{ flex: '1 1 14rem' }}>
                {t('onlineSettings.look.colorLight')}
              </Text>
            )}
          </Group>
        )}
        <Textarea
          label={t('onlineSettings.look.welcome')}
          description={t('onlineSettings.look.welcomeHint')}
          autosize
          minRows={2}
          maxLength={MAX_WELCOME}
          value={draft.welcome_text}
          error={errors.fields.welcome_text}
          onChange={(event) => set({ welcome_text: event.currentTarget.value })}
        />
      </Section>

      <Section
        title={t('onlineSettings.texts.title')}
        description={t('onlineSettings.texts.description')}
      >
        <Textarea
          id="online-terms"
          label={t('onlineSettings.texts.terms')}
          autosize
          minRows={4}
          maxRows={16}
          maxLength={MAX_TEXT}
          value={draft.terms}
          error={errors.fields.terms}
          onChange={(event) => set({ terms: event.currentTarget.value })}
        />
        <Textarea
          id="online-privacy-notice"
          label={t('onlineSettings.texts.privacyNotice')}
          autosize
          minRows={4}
          maxRows={16}
          maxLength={MAX_TEXT}
          value={draft.privacy_notice}
          error={errors.fields.privacy_notice}
          onChange={(event) => set({ privacy_notice: event.currentTarget.value })}
        />
      </Section>

      {errors.message && <Alert color="red">{errors.message}</Alert>}
      <Group justify="flex-end">
        <Button
          loading={update.isPending}
          disabled={!changed || !HEX_COLOR.test(draft.color)}
          onClick={() => update.mutate({ data: changes })}
        >
          {t('common.save')}
        </Button>
      </Group>
    </>
  )
}
