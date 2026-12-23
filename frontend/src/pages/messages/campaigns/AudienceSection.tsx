import {
  ActionIcon,
  Anchor,
  Box,
  Checkbox,
  Chip,
  Group,
  MultiSelect,
  NumberInput,
  Pagination,
  Paper,
  SegmentedControl,
  Skeleton,
  Stack,
  Text,
} from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import { keepPreviousData } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useClientsTagsList } from '../../../api/generated/clients/clients'
import {
  getMessagingCampaignsRecipientsListQueryKey,
  useMessagingCampaignsRecipientsList,
} from '../../../api/generated/messaging/messaging'
import type { Audience, CampaignPreview, CampaignRecipient } from '../../../api/generated/model'
import {
  useServicesCategoriesList,
  useServicesList,
} from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { formatDate, formatNumber, formatPhone } from '../../../lib/format'
import { pickerName } from '../../calendar/calendar'
import { serviceFilter } from '../../calendar/serviceFilter'
import { clientName } from '../../clients/clients'
import { ClientPicker } from '../../sales/ClientPicker'
import { type CampaignDraft, chosenServices, LAST_VISITS, toggled } from './campaigns'

const ANY = 'any'
const PAGE_SIZE = 20

type Props = {
  campaignId: number
  draft: CampaignDraft
  onChange: (changes: Partial<CampaignDraft>) => void
  preview: CampaignPreview | undefined
  /** Changes when the draft is saved: the list of clients comes from the saved one. */
  savedBody: string
  /** The salon's limit between two promotions, for the reasons. */
  minDays: number
}

/** "Do kogo": by filters, or clients picked one by one. */
export function AudienceSection(props: Props) {
  const { draft, onChange } = props
  const { t } = useTranslation()
  return (
    <Stack gap="md">
      <SegmentedControl
        value={draft.mode}
        onChange={(mode) => onChange({ mode: mode as CampaignDraft['mode'] })}
        data={[
          { value: 'filters', label: t('campaigns.to.filters') },
          { value: 'picked', label: t('campaigns.to.picked') },
        ]}
        w={{ base: '100%', xs: 'fit-content' }}
      />
      {draft.mode === 'filters' ? <Filters {...props} /> : <Picked {...props} />}
    </Stack>
  )
}

function Filters(props: Props) {
  const { draft, onChange, preview, minDays } = props
  const { t } = useTranslation()
  const services = useServicesList()
  const categories = useServicesCategoriesList()
  const staff = useStaffMembersList()
  const tags = useClientsTagsList()
  const [listed, setListed] = useState(false)
  const { audience } = draft
  const set = (changes: Partial<Audience>) => onChange({ audience: { ...audience, ...changes } })
  const anyService = audience.categories.length === 0 && audience.services.length === 0
  const people = staff.data ?? []
  const named = <T extends { id: number; is_archived?: boolean }>(
    items: T[] | undefined,
    chosen: number[],
  ) => (items ?? []).filter((item) => !item.is_archived || chosen.includes(item.id))

  return (
    <Stack gap="md">
      <Row label={t('campaigns.to.lastVisit')}>
        <Chip.Group
          value={audience.last_visit}
          onChange={(value) => set({ last_visit: value as Audience['last_visit'] })}
        >
          {LAST_VISITS.map((value) => (
            <Chip key={value} value={value}>
              {t(`campaigns.to.lastVisits.${value}`, { count: audience.last_visit_days })}
            </Chip>
          ))}
        </Chip.Group>
        {audience.last_visit !== 'any' && (
          <NumberInput
            aria-label={t('campaigns.to.days')}
            w={110}
            size="xs"
            min={1}
            max={3650}
            allowDecimal={false}
            suffix={` ${t('campaigns.to.daysSuffix')}`}
            value={audience.last_visit_days}
            onChange={(value) => typeof value === 'number' && set({ last_visit_days: value })}
          />
        )}
      </Row>
      <Row label={t('campaigns.to.service')}>
        {/* One field, not chips: a salon can have dozens of categories. */}
        <MultiSelect
          aria-label={t('campaigns.to.service')}
          placeholder={anyService ? t('campaigns.to.anyService') : undefined}
          w={{ base: '100%', xs: 420 }}
          searchable
          clearable
          nothingFoundMessage={t('visit.noServices')}
          filter={serviceFilter}
          data={[
            {
              group: t('campaigns.to.categories'),
              items: (categories.data ?? []).map((item) => ({
                value: `c${item.id}`,
                label: item.name,
              })),
            },
            {
              group: t('campaigns.to.services'),
              items: named(services.data, audience.services).map((item) => ({
                value: `s${item.id}`,
                label: item.name,
              })),
            },
          ]}
          value={[
            ...audience.categories.map((id) => `c${id}`),
            ...audience.services.map((id) => `s${id}`),
          ]}
          onChange={(values) => set(chosenServices(values))}
        />
      </Row>
      <Row label={t('campaigns.to.person')}>
        <AnyChips
          any={t('campaigns.to.anyPerson')}
          isAny={audience.staff_members.length === 0}
          options={people
            .filter((item) => item.is_active !== false || audience.staff_members.includes(item.id))
            .map((item) => ({ id: item.id, name: pickerName(item, people) }))}
          chosen={audience.staff_members}
          onChange={(ids) => set({ staff_members: ids })}
        />
      </Row>
      {named(tags.data, audience.tags).length > 0 && (
        <Row label={t('campaigns.to.tags')}>
          <AnyChips
            any={t('campaigns.to.anyTag')}
            isAny={audience.tags.length === 0}
            options={named(tags.data, audience.tags).map(({ id, name }) => ({ id, name }))}
            chosen={audience.tags}
            onChange={(ids) => set({ tags: ids })}
          />
        </Row>
      )}
      <Row label={t('campaigns.to.booked')}>
        <Checkbox
          label={t('campaigns.to.skipBooked')}
          checked={audience.no_upcoming_visit}
          onChange={(event) => set({ no_upcoming_visit: event.currentTarget.checked })}
        />
      </Row>
      {(!anyService || audience.staff_members.length > 0) && (
        <Text size="sm" c="dimmed">
          {t('campaigns.to.onlyZapisani')}
        </Text>
      )}
      <Paper bg="gray.0" radius="md" px="md" py="sm">
        <Stack gap={4}>
          <Numbers preview={preview} minDays={minDays} mode="filters" />
          <Anchor
            component="button"
            type="button"
            size="sm"
            fw={600}
            ta="left"
            onClick={() => setListed(!listed)}
          >
            {t(listed ? 'campaigns.to.hideList' : 'campaigns.to.showList')}
          </Anchor>
          {listed && <Recipients {...props} />}
        </Stack>
      </Paper>
    </Stack>
  )
}

/** Clients added by hand, each with what will happen to her. */
function Picked(props: Props) {
  const { draft, onChange, preview, minDays } = props
  const { t } = useTranslation()
  return (
    <Stack gap="sm">
      <ClientPicker
        // A new field after each client, so the next search starts empty.
        key={draft.picked.length}
        label={t('campaigns.to.addClient')}
        value={null}
        onChange={(client) => {
          if (client && !draft.picked.includes(client.id)) {
            onChange({ picked: [...draft.picked, client.id] })
          }
        }}
      />
      {draft.picked.length > 0 && (
        <>
          <Numbers preview={preview} minDays={minDays} mode="picked" />
          <Paper withBorder radius="md" px="md">
            <Recipients {...props} />
          </Paper>
        </>
      )}
      <Text size="sm" c="dimmed">
        {t('campaigns.to.pickHint')}
      </Text>
    </Stack>
  )
}

type NumbersProps = {
  preview: CampaignPreview | undefined
  minDays: number
  mode: CampaignDraft['mode']
}

/** "Dostanie 61 z 148", and always why the others do not. */
function Numbers({ preview, minDays, mode }: NumbersProps) {
  const { t } = useTranslation()
  if (!preview) return <Skeleton h={22} w={240} />
  return (
    <>
      <Text size="sm" fw={600}>
        {t(`campaigns.to.gets.${mode}`, {
          receiving: formatNumber(preview.receiving),
          matching: formatNumber(preview.matching),
        })}
      </Text>
      {preview.left_out.length > 0 && (
        <Text size="sm" c="dimmed">
          {t('campaigns.to.leftOut', {
            reasons: preview.left_out
              .map(({ reason, count }) =>
                t(`campaigns.leftOut.${reason}`, { count, days: minDays }),
              )
              .join(', '),
          })}
        </Text>
      )}
    </>
  )
}

function Recipients({ campaignId, draft, onChange, savedBody }: Props) {
  const { t } = useTranslation()
  const [page, setPage] = useState(1)
  const params = { page, page_size: PAGE_SIZE }
  const recipients = useMessagingCampaignsRecipientsList(campaignId, params, {
    query: {
      queryKey: [...getMessagingCampaignsRecipientsListQueryKey(campaignId, params), savedBody],
      placeholderData: keepPreviousData,
      retry: false,
      meta: { errorHandledInline: true },
    },
  })
  const picking = draft.mode === 'picked'
  const total = recipients.data?.count ?? 0
  const pages = Math.ceil(total / PAGE_SIZE)

  // Fewer clients fit now, and this page is gone.
  if (recipients.isError && page > 1) setPage(1)
  if (recipients.isError) {
    return (
      <Text size="sm" c="red" py="xs">
        {t('campaigns.to.listFailed')}
      </Text>
    )
  }
  if (!recipients.data) return <Skeleton h={120} my="xs" />
  const rows = recipients.data.results.filter(
    (client) => !picking || draft.picked.includes(client.id),
  )
  return (
    <Box py="xs">
      {rows.map((client) =>
        picking ? (
          <PickedRow
            key={client.id}
            client={client}
            onRemove={() => onChange({ picked: toggled(draft.picked, client.id) })}
          />
        ) : (
          <RecipientRow
            key={client.id}
            client={client}
            excluded={draft.excluded.includes(client.id)}
            onToggle={() => onChange({ excluded: toggled(draft.excluded, client.id) })}
          />
        ),
      )}
      {pages > 1 && (
        <Pagination
          total={pages}
          value={page}
          onChange={setPage}
          size="sm"
          mt="xs"
          getControlProps={(control) => ({ 'aria-label': t(`clients.pageControls.${control}`) })}
        />
      )}
      {!picking && (
        <Text size="sm" c="dimmed" mt="xs">
          {t('campaigns.to.untickHint')}
        </Text>
      )}
    </Box>
  )
}

/** What will happen to the client, for the lists. */
function useOutcome() {
  const { t } = useTranslation()
  return (client: CampaignRecipient): { text: string; color: string } => {
    if (client.reason) {
      return { text: t(`campaigns.outcome.${client.reason}`), color: 'red.8' }
    }
    if (client.recent_campaign_at) {
      const day = formatDate(client.recent_campaign_at)
      return { text: t('campaigns.outcome.getsAgain', { day }), color: 'orange.8' }
    }
    return { text: t('campaigns.outcome.gets'), color: 'green.8' }
  }
}

function PickedRow({ client, onRemove }: { client: CampaignRecipient; onRemove: () => void }) {
  const { t } = useTranslation()
  const { text, color } = useOutcome()(client)
  return (
    <Group justify="space-between" wrap="nowrap" py={6}>
      <Group gap="sm" style={{ flex: 1, rowGap: 0 }}>
        <Text size="sm" fw={600} flex="1 1 160px">
          {clientName(client)}
        </Text>
        <Text size="sm" c="dimmed" flex="1 1 110px">
          {client.phone ? formatPhone(client.phone) : '–'}
        </Text>
        <Text size="sm" c={color} flex="1 1 220px">
          {text}
        </Text>
      </Group>
      <ActionIcon
        variant="subtle"
        color="gray"
        aria-label={t('campaigns.to.remove', { name: clientName(client) })}
        onClick={onRemove}
      >
        <IconX size={16} />
      </ActionIcon>
    </Group>
  )
}

type RecipientRowProps = { client: CampaignRecipient; excluded: boolean; onToggle: () => void }

function RecipientRow({ client, excluded, onToggle }: RecipientRowProps) {
  const { t } = useTranslation()
  const outcome = useOutcome()
  // Unticking shows at once; the reason comes with the saved draft.
  const blocked = client.reason !== null && client.reason !== 'excluded'
  const text = blocked
    ? outcome(client).text
    : t(excluded ? 'campaigns.outcome.excluded' : 'campaigns.outcome.gets')
  return (
    <Group wrap="nowrap" gap="sm" py={6} c={blocked ? 'dimmed' : undefined}>
      <Checkbox
        aria-label={clientName(client)}
        checked={!blocked && !excluded}
        disabled={blocked}
        onChange={onToggle}
      />
      <Group gap="sm" style={{ flex: 1, rowGap: 0 }}>
        <Text size="sm" fw={500} flex="1 1 160px">
          {clientName(client)}
        </Text>
        <Text size="sm" flex="1 1 110px">
          {client.last_visit_at ? formatDate(client.last_visit_at) : t('campaigns.to.noVisit')}
        </Text>
        <Text size="sm" flex="1 1 200px">
          {text}
        </Text>
      </Group>
    </Group>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Group align="flex-start" gap="xs" role="group" aria-label={label}>
      <Text size="sm" fw={500} w={{ base: '100%', sm: 140 }} pt={{ base: 0, sm: 5 }}>
        {label}
      </Text>
      <Group gap={6} style={{ flex: '1 1 300px' }}>
        {children}
      </Group>
    </Group>
  )
}

type AnyChipsProps = {
  any: string
  isAny: boolean
  options: { id: number; name: string }[]
  chosen: number[]
  onChange: (ids: number[]) => void
}

/** Chips where the first one, "any", means nothing is chosen. */
function AnyChips({ any, isAny, options, chosen, onChange }: AnyChipsProps) {
  return (
    <Chip.Group
      multiple
      value={isAny ? [ANY] : chosen.map(String)}
      onChange={(values) => {
        const cleared = values.includes(ANY) && !isAny
        onChange(cleared ? [] : values.filter((value) => value !== ANY).map(Number))
      }}
    >
      <Chip value={ANY}>{any}</Chip>
      {options.map((option) => (
        <Chip key={option.id} value={String(option.id)}>
          {option.name}
        </Chip>
      ))}
    </Chip.Group>
  )
}
