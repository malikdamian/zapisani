import {
  Alert,
  Anchor,
  Badge,
  Button,
  Chip,
  Divider,
  Group,
  Menu,
  Modal,
  Paper,
  Stack,
  Text,
  Textarea,
  TextInput,
  ThemeIcon,
  Title,
} from '@mantine/core'
import { DatePickerInput, TimePicker } from '@mantine/dates'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { IconTrash } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'

import { apiErrorMessages } from '../../../api/client'
import {
  getMessagingCampaignsListQueryKey,
  useMessagingCampaignsDestroy,
  useMessagingSettingsRetrieve,
  useMessagingStatusRetrieve,
} from '../../../api/generated/messaging/messaging'
import type { Campaign, CampaignPreview } from '../../../api/generated/model'
import { MoreButton } from '../../../components/MoreButton'
import { UnsavedGuard } from '../../../components/UnsavedGuard'
import { formatMoney, formatNumber, formatPhone } from '../../../lib/format'
import { todayInApp } from '../../vouchers/vouchers'
import { insertVariable, type Settings } from '../messaging'
import { TestMessageModal } from '../TestMessageModal'
import { AudienceSection } from './AudienceSection'
import {
  blocker,
  CAMPAIGN_VARIABLES,
  type CampaignDraft,
  previewRequest,
  sendAt,
  smsCounter,
} from './campaigns'
import { BackLink, SmsBubble } from './CampaignSummary'
import { ConfirmCampaignModal } from './ConfirmCampaignModal'
import { useCampaignDraft, useCampaignPreview } from './queries'

/** Do kogo, Treść, Kiedy on one page (docs/mockups/step7/NowaPromocja.dc.html). */
export function CampaignEditor({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const { draft, change, save, error, savedBody, isSaved } = useCampaignDraft(campaign)
  // A string, so the same draft does not count as a change on every render.
  const [request] = useDebouncedValue(JSON.stringify(previewRequest(draft)), 300)
  const preview = useCampaignPreview(JSON.parse(request) as ReturnType<typeof previewRequest>)
  const settings = useMessagingSettingsRetrieve().data as Settings | undefined
  const balance = useMessagingStatusRetrieve().data?.sms.balance ?? null
  const [dialog, setDialog] = useState<'confirm' | 'test' | null>(null)
  const errors = apiErrorMessages(error)
  const textError = apiErrorMessages(preview.error).fields.text ?? errors.fields.text
  // Numbers of an older draft are shown until the new ones come, but not agreed to.
  const current =
    !preview.isPlaceholderData && request === JSON.stringify(previewRequest(draft))
      ? preview.data
      : undefined
  const reason = current && settings ? blocker(draft, current, settings, balance) : null
  const ready = Boolean(current && settings) && reason === null && !error

  /** The server works with the saved draft, so it is saved first. */
  const open = async (next: 'confirm' | 'test') => {
    if (await save()) setDialog(next)
  }
  const action = (
    <Button size="md" disabled={!ready} onClick={() => void open('confirm')}>
      {t(draft.later ? 'campaigns.editor.plan' : 'campaigns.editor.send')}
    </Button>
  )

  return (
    <Stack gap="md">
      <UnsavedGuard when={Boolean(error) && !isSaved} />
      <Group gap="sm">
        <BackLink />
        <TextInput
          aria-label={t('campaigns.editor.name')}
          value={draft.name}
          maxLength={100}
          w={{ base: '100%', xs: 340 }}
          error={errors.fields.name}
          onChange={(event) => change({ name: event.currentTarget.value })}
        />
        <Text size="sm" c={error ? 'red' : 'dimmed'} aria-live="polite">
          {error
            ? t('campaigns.editor.notSaved')
            : t(isSaved ? 'campaigns.editor.saved' : 'campaigns.editor.saving')}
        </Text>
        <DraftMenu campaign={campaign} />
      </Group>
      {errors.message && <Alert color="red">{errors.message}</Alert>}
      <Group align="flex-start" gap="lg" wrap="nowrap">
        <Stack gap="md" style={{ flex: 1, minWidth: 0 }}>
          <Section number={1} title={t('campaigns.editor.to')}>
            <AudienceSection
              campaignId={campaign.id}
              draft={draft}
              onChange={change}
              preview={preview.data}
              savedBody={savedBody}
              minDays={settings?.campaign_min_days ?? 0}
            />
          </Section>
          <Section number={2} title={t('campaigns.editor.text')}>
            <TextSection
              draft={draft}
              onChange={change}
              preview={preview.data}
              settings={settings}
              error={textError}
              onTest={() => void open('test')}
            />
          </Section>
          <Section number={3} title={t('campaigns.editor.when')}>
            <TimeSection
              draft={draft}
              onChange={change}
              settings={settings}
              error={
                reason === 'past' || reason === 'quiet' || reason === 'time'
                  ? t(`campaigns.blockers.${reason}`)
                  : errors.fields.send_at
              }
            />
          </Section>
        </Stack>
        <Stack w={300} gap="md" visibleFrom="md" style={{ position: 'sticky', top: 76 }}>
          <Paper withBorder radius="md" p="md">
            <Stack gap="xs">
              <SummaryLine label={t('campaigns.editor.clients')} value={preview.data?.receiving} />
              <SummaryLine label={t('campaigns.editor.parts')} value={preview.data?.parts} />
              <Divider />
              <Group justify="space-between" fz="lg">
                <span>{t('campaigns.results.cost')}</span>
                <strong>
                  <Cost preview={preview.data} />
                </strong>
              </Group>
              {balance !== null && (
                <Text size="sm" c="dimmed">
                  {t('campaigns.editor.balance', { amount: formatMoney(balance) })}
                </Text>
              )}
              {action}
              {reason && <Reason reason={reason} />}
            </Stack>
          </Paper>
          {preview.data && (
            <Paper withBorder radius="md" p="md">
              <Stack gap="xs">
                <Text size="sm" c="dimmed">
                  {t('campaigns.editor.preview', { name: preview.data.sample.first_name })}
                </Text>
                <SmsBubble text={preview.data.sample.text} />
              </Stack>
            </Paper>
          )}
        </Stack>
      </Group>
      <Paper
        hiddenFrom="md"
        withBorder
        radius="md"
        p="sm"
        shadow="md"
        style={{ position: 'sticky', bottom: 8, zIndex: 2 }}
      >
        <Group justify="space-between" wrap="nowrap">
          <div>
            <Text size="sm" fw={600}>
              {t('campaigns.audience.clients', { count: preview.data?.receiving ?? 0 })}
            </Text>
            <Text size="sm" c="dimmed">
              {formatNumber(preview.data?.parts ?? 0)} SMS · <Cost preview={preview.data} />
            </Text>
          </div>
          {action}
        </Group>
        {reason && <Reason reason={reason} />}
      </Paper>
      {dialog === 'confirm' && current && (
        <ConfirmCampaignModal
          campaignId={campaign.id}
          preview={current}
          sendAt={sendAt(draft)}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === 'test' && (
        <TestMessageModal channel="sms" campaign={campaign.id} onClose={() => setDialog(null)} />
      )}
    </Stack>
  )
}

function Cost({ preview }: { preview: CampaignPreview | undefined }) {
  const { t } = useTranslation()
  return <>{preview ? t('campaigns.about', { cost: formatMoney(preview.cost) }) : '–'}</>
}

function SummaryLine({ label, value }: { label: string; value: number | undefined }) {
  return (
    <Group justify="space-between" fz="sm">
      <span>{label}</span>
      <strong>{value === undefined ? '–' : formatNumber(value)}</strong>
    </Group>
  )
}

function Reason({ reason }: { reason: NonNullable<ReturnType<typeof blocker>> }) {
  const { t } = useTranslation()
  return (
    <Text size="sm" c="orange.8">
      {t(`campaigns.blockers.${reason}`)}{' '}
      {reason === 'salonData' && (
        <Anchor component={Link} to="/messages/settings" size="sm">
          {t('campaigns.editor.openSettings')}
        </Anchor>
      )}
    </Text>
  )
}

type SectionProps = { number: number; title: string; children: ReactNode }

function Section({ number, title, children }: SectionProps) {
  return (
    <Paper withBorder radius="md" p="md" component="section" aria-label={title}>
      <Stack gap="md">
        <Group gap="xs">
          <ThemeIcon size={24} radius="xl" variant="light" fz="sm" fw={700}>
            {number}
          </ThemeIcon>
          <Title order={2} size="h5">
            {title}
          </Title>
        </Group>
        {children}
      </Stack>
    </Paper>
  )
}

type TextSectionProps = {
  draft: CampaignDraft
  onChange: (changes: Partial<CampaignDraft>) => void
  preview: CampaignPreview | undefined
  settings: Settings | undefined
  error: string | undefined
  onTest: () => void
}

function TextSection({ draft, onChange, preview, settings, error, onTest }: TextSectionProps) {
  const { t } = useTranslation()
  const textarea = useRef<HTMLTextAreaElement>(null)
  const counter = preview && smsCounter(preview)
  const insert = (variable: string) => {
    const field = textarea.current
    const end = draft.text.length
    const result = insertVariable(
      draft.text,
      variable,
      field?.selectionStart ?? end,
      field?.selectionEnd ?? end,
    )
    onChange({ text: result.text })
    requestAnimationFrame(() => {
      field?.focus()
      field?.setSelectionRange(result.cursor, result.cursor)
    })
  }
  return (
    <Stack gap="sm">
      <Textarea
        ref={textarea}
        aria-label={t('campaigns.editor.text')}
        placeholder={t('campaigns.editor.placeholder')}
        autosize
        minRows={4}
        value={draft.text}
        error={error}
        onChange={(event) => onChange({ text: event.currentTarget.value })}
      />
      <Group gap={6}>
        <Text size="xs" c="dimmed">
          {t('messaging.templates.insert')}
        </Text>
        {CAMPAIGN_VARIABLES.map((variable) => (
          <Button
            key={variable}
            size="compact-xs"
            radius="xl"
            variant="light"
            onClick={() => insert(variable)}
          >
            {`{${variable}}`}
          </Button>
        ))}
      </Group>
      <Text size="sm" c="dimmed">
        {settings?.salon_phone
          ? t('campaigns.editor.resign', { phone: formatPhone(settings.salon_phone) })
          : t('campaigns.editor.resignNoPhone')}
      </Text>
      <Group gap="sm">
        {counter && (
          <>
            <Badge
              size="lg"
              variant="light"
              tt="none"
              color={counter.parts > 1 ? 'orange' : 'green'}
            >
              {t('campaigns.editor.count', {
                characters: counter.characters,
                parts: counter.parts,
              })}
            </Badge>
            <Text size="sm" c="dimmed">
              {counter.longerParts
                ? t('campaigns.editor.longer', { parts: counter.longerParts })
                : t('campaigns.editor.fits')}
            </Text>
          </>
        )}
        <Button variant="default" ml="auto" disabled={!draft.text.trim()} onClick={onTest}>
          {t('messaging.test.titleSms')}
        </Button>
      </Group>
      {/* On a wide screen the preview is next to the form. */}
      {preview && (
        <Stack gap={4} hiddenFrom="md">
          <Text size="sm" c="dimmed">
            {t('campaigns.editor.preview', { name: preview.sample.first_name })}
          </Text>
          <SmsBubble text={preview.sample.text} />
        </Stack>
      )}
    </Stack>
  )
}

type TimeSectionProps = {
  draft: CampaignDraft
  onChange: (changes: Partial<CampaignDraft>) => void
  settings: Settings | undefined
  error: string | undefined
}

function TimeSection({ draft, onChange, settings, error }: TimeSectionProps) {
  const { t } = useTranslation()
  return (
    <Stack gap="sm">
      <Group gap="sm">
        <Chip.Group
          value={draft.later ? 'later' : 'now'}
          onChange={(value) => onChange({ later: value === 'later' })}
        >
          <Group gap={6}>
            <Chip value="now">{t('campaigns.editor.now')}</Chip>
            <Chip value="later">{t('campaigns.editor.later')}</Chip>
          </Group>
        </Chip.Group>
        {draft.later && (
          <Group gap="xs" wrap="nowrap">
            <DatePickerInput
              aria-label={t('campaigns.editor.day')}
              value={draft.day}
              onChange={(value) => value && onChange({ day: value })}
              minDate={todayInApp()}
              valueFormat="dd DD.MM.YYYY"
              w={150}
            />
            <TimePicker
              aria-label={t('campaigns.editor.hour')}
              value={draft.time}
              onChange={(value) => onChange({ time: value })}
            />
          </Group>
        )}
      </Group>
      {error && (
        <Text size="sm" c="red">
          {error}
        </Text>
      )}
      {settings && (
        <Text size="sm" c="dimmed">
          {settings.quiet_hours_start === settings.quiet_hours_end
            ? t('campaigns.editor.order')
            : t('campaigns.editor.quiet', {
                from: settings.quiet_hours_start.slice(0, 5),
                until: settings.quiet_hours_end.slice(0, 5),
              })}
        </Text>
      )}
    </Stack>
  )
}

function DraftMenu({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [opened, dialog] = useDisclosure()
  const remove = useMessagingCampaignsDestroy({
    mutation: {
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: getMessagingCampaignsListQueryKey() })
        void navigate('/messages/campaigns')
      },
    },
  })
  return (
    <>
      <Menu position="bottom-end" withinPortal>
        <Menu.Target>
          <MoreButton label={t('campaigns.editor.more')} style={{ marginLeft: 'auto' }} />
        </Menu.Target>
        <Menu.Dropdown>
          <Menu.Item color="red" leftSection={<IconTrash size={16} />} onClick={dialog.open}>
            {t('campaigns.editor.delete')}
          </Menu.Item>
        </Menu.Dropdown>
      </Menu>
      <Modal opened={opened} onClose={dialog.close} title={t('campaigns.editor.deleteTitle')}>
        <Stack>
          <Text size="sm">{t('campaigns.editor.deleteText', { name: campaign.name })}</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={dialog.close}>
              {t('common.cancel')}
            </Button>
            <Button
              color="red"
              loading={remove.isPending}
              onClick={() => remove.mutate({ id: campaign.id })}
            >
              {t('campaigns.editor.delete')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
