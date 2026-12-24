import { Alert, Button, Group, Menu, Skeleton, Stack, Text, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import { useDownload } from '../../../api/download'
import type { SignedRow, TreatmentDecisionEnum } from '../../../api/generated/model'
import {
  getSignedFormsPdfRetrieveUrl,
  useSignedFormsDecisionCreate,
  useSignedFormsRetrieve,
} from '../../../api/generated/signed-forms/signed-forms'
import { MoreButton } from '../../../components/MoreButton'
import { SignedFormModal } from './SignedFormModal'
import { givenAnswers } from './formState'
import { VoidFormModal } from './VoidFormModal'

/** The answers to check, the decision and the whole form, for people with `treatment_records`. */
export function SignedFormDetails({ row, onChanged }: { row: SignedRow; onChanged: () => void }) {
  const { t } = useTranslation()
  const download = useDownload()
  const [viewing, setViewing] = useState(false)
  const [voiding, setVoiding] = useState(false)
  const [deciding, setDeciding] = useState(false)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string>()
  // Without anything to check the answers are read only when someone asks for them.
  const form = useSignedFormsRetrieve(row.id, {
    query: {
      enabled: viewing || row.needs_check || Boolean(row.decision),
      meta: { errorHandledInline: true },
    },
  })
  const decision = useSignedFormsDecisionCreate({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: () => {
        setDeciding(false)
        setNote('')
        onChanged()
      },
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(message ?? Object.values(fields)[0] ?? t('errors.generic'))
      },
    },
  })
  const decide = (value: TreatmentDecisionEnum) => {
    setError(undefined)
    decision.mutate({ id: row.id, data: { decision: value, note: note.trim() } })
  }
  const flagged = form.data ? givenAnswers(form.data).filter((given) => given.flagged) : []
  const open = row.needs_check || deciding

  if (form.isError) {
    return (
      <Group justify="space-between">
        <Text size="sm" c="red">
          {t('visitForms.loadFailed')}
        </Text>
        <Button variant="default" size="xs" onClick={() => void form.refetch()}>
          {t('common.retry')}
        </Button>
      </Group>
    )
  }
  return (
    <Stack gap="xs">
      {row.decision && form.data && !deciding && (
        <Text size="sm">
          {[form.data.decided_by, t(`visitForms.decisions.${row.decision}`).toLowerCase()]
            .filter(Boolean)
            .join(': ')}
          {form.data.decision_note && `, „${form.data.decision_note}”`}
        </Text>
      )}
      {open && !form.data && <Skeleton h={80} />}
      {open && form.data && (
        <>
          <Alert color="red" variant="light">
            <Stack gap="xs">
              <Text size="sm" fw={700}>
                {t('visitForms.toCheck', { count: flagged.length })}
              </Text>
              {flagged.map((given) => (
                <div key={given.id}>
                  <Text size="sm">
                    {given.question} <strong>{t(`signing.answers.${given.answer}`)}</strong>
                  </Text>
                  {given.details && <Text size="sm">„{given.details}”</Text>}
                </div>
              ))}
            </Stack>
          </Alert>
          <TextInput
            label={t('visitForms.note')}
            placeholder={t('visitForms.notePlaceholder')}
            value={note}
            onChange={(event) => setNote(event.currentTarget.value)}
            maxLength={500}
            error={error}
          />
          <Group gap="xs">
            <Button
              loading={decision.isPending && decision.variables?.data.decision === 'done'}
              onClick={() => decide('done')}
            >
              {t('visitForms.decisions.done')}
            </Button>
            <Button
              variant="default"
              c="red.8"
              loading={decision.isPending && decision.variables?.data.decision === 'not_done'}
              onClick={() => decide('not_done')}
            >
              {t('visitForms.decisions.not_done')}
            </Button>
          </Group>
        </>
      )}
      <Group gap="xs">
        <Button
          variant="default"
          size="xs"
          loading={form.isLoading}
          onClick={() => setViewing(true)}
        >
          {t('visitForms.show')}
        </Button>
        <Menu position="bottom-end">
          <Menu.Target>
            <MoreButton label={t('visitForms.more')} />
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item
              disabled={download.isPending}
              onClick={() => download.mutate(getSignedFormsPdfRetrieveUrl(row.id))}
            >
              {t('visitForms.pdf')}
            </Menu.Item>
            {row.decision && !deciding && (
              <Menu.Item onClick={() => setDeciding(true)}>
                {t('visitForms.changeDecision')}
              </Menu.Item>
            )}
            <Menu.Item color="red" onClick={() => setVoiding(true)}>
              {t('visitForms.void.button')}
            </Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </Group>
      {form.data && (
        <SignedFormModal form={form.data} opened={viewing} onClose={() => setViewing(false)} />
      )}
      <VoidFormModal
        form={row.id}
        opened={voiding}
        onClose={() => setVoiding(false)}
        onDone={onChanged}
      />
    </Stack>
  )
}
