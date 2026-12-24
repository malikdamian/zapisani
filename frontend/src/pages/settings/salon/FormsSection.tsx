import { Alert, Anchor, Button, Group, NumberInput, Skeleton, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import {
  getFormTemplatesListQueryKey,
  useFormTemplatesCreate,
  useFormTemplatesList,
} from '../../../api/generated/form-templates/form-templates'
import type { FormBlockRequest } from '../../../api/generated/model'
import {
  getTreatmentSettingsRetrieveQueryKey,
  useTreatmentSettingsPartialUpdate,
  useTreatmentSettingsRetrieve,
} from '../../../api/generated/treatments/treatments'
import { useCurrentUser } from '../../../auth/useMe'
import { FormDetails } from '../../services/forms/FormDetails'
import { PastRetentionSection } from './PastRetentionSection'
import { PinSection } from './PinSection'
import { LoadFailed, Section } from './Section'

const MAX_YEARS = 30

/** Ustawienia > Karty zabiegów: the start of every consent form and how long forms are kept. */
export function FormsSection() {
  const me = useCurrentUser()
  const changesSettings = me.permissions.includes('manage_settings')
  return (
    <Stack gap="lg">
      {changesSettings && <PinSection />}
      {changesSettings && <RetentionSection />}
      {me.permissions.includes('remove_client_data') && <PastRetentionSection />}
      {changesSettings && <CommonPart />}
    </Stack>
  )
}

function RetentionSection() {
  const { t } = useTranslation()
  const me = useCurrentUser()
  const queryClient = useQueryClient()
  const settings = useTreatmentSettingsRetrieve()
  const update = useTreatmentSettingsPartialUpdate({
    mutation: {
      onSuccess: (saved) => {
        queryClient.setQueryData(getTreatmentSettingsRetrieveQueryKey(), saved)
        notifications.show({ color: 'green', message: t('forms.settings.saved') })
      },
    },
  })
  const values = settings.data

  return (
    <Section title={t('forms.settings.title')} description={t('forms.settings.description')}>
      {settings.isError ? (
        <LoadFailed onRetry={() => void settings.refetch()} />
      ) : (
        <Stack>
          <NumberInput
            key={values?.retention_years}
            maw={420}
            label={t('forms.settings.retention')}
            description={t('forms.settings.retentionHint')}
            defaultValue={values?.retention_years}
            min={1}
            max={MAX_YEARS}
            allowDecimal={false}
            disabled={!values || update.isPending}
            onBlur={(event) => {
              const years = Number(event.currentTarget.value)
              if (years >= 1 && years <= MAX_YEARS && years !== values?.retention_years) {
                update.mutate({ data: { retention_years: years } })
              }
            }}
          />
          {values && !(values.placeholders.adres_salonu && values.placeholders.telefon_salonu) && (
            <Alert color="orange">
              {t('forms.settings.salonDataMissing')}{' '}
              {me.permissions.includes('manage_messaging') && (
                <Anchor component={Link} to="/messages/settings" inherit>
                  {t('visitForms.handOver.missing.fill')}
                </Anchor>
              )}
            </Alert>
          )}
        </Stack>
      )}
    </Section>
  )
}

function CommonPart() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const templates = useFormTemplatesList()
  const create = useFormTemplatesCreate({
    mutation: {
      onSuccess: (template) =>
        queryClient.setQueryData(getFormTemplatesListQueryKey(), [
          ...(templates.data ?? []),
          template,
        ]),
    },
  })
  if (templates.isError) return <LoadFailed onRetry={() => void templates.refetch()} />
  if (!templates.data) return <Skeleton h={320} />
  const common = templates.data.find((template) => template.kind === 'common')
  if (common) return <FormDetails key={common.id} template={common} templates={templates.data} />

  // Signing needs both consents, so they are there from the start (ADR 013).
  const consent = (id: string, signer: 'client' | 'guardian'): FormBlockRequest => ({
    type: 'statement',
    id,
    signer,
    required: true,
    text: t(`forms.starter.${signer}`),
  })
  return (
    <Section title={t('forms.settings.common')} description={t('forms.settings.commonHint')}>
      <Text size="sm">{t('forms.settings.commonEmpty')}</Text>
      <Group>
        <Button
          loading={create.isPending}
          onClick={() =>
            create.mutate({
              data: {
                kind: 'common',
                name: t('forms.settings.common'),
                blocks: [
                  consent('health_data', 'client'),
                  consent('guardian_health_data', 'guardian'),
                ],
              },
            })
          }
        >
          {t('forms.settings.addCommon')}
        </Button>
      </Group>
    </Section>
  )
}
