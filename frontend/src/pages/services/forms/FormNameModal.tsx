import { Button, Group, Modal, SegmentedControl, Stack, TextInput } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  useFormTemplatesCreate,
  useFormTemplatesPartialUpdate,
} from '../../../api/generated/form-templates/form-templates'
import type { FormTemplate } from '../../../api/generated/model'

type Props = {
  opened: boolean
  onClose: () => void
  /** Undefined: a new form. */
  template?: FormTemplate
  onSaved: (template: FormTemplate) => unknown
}

/** Adds an empty form or changes the name of one. */
export function FormNameModal(props: Props) {
  const { t } = useTranslation()
  return (
    <Modal
      opened={props.opened}
      onClose={props.onClose}
      title={t(props.template ? 'forms.rename' : 'forms.addTitle')}
    >
      <NameForm {...props} />
    </Modal>
  )
}

function NameForm({ onClose, template, onSaved }: Props) {
  const { t } = useTranslation()
  const [name, setName] = useState(template?.name ?? '')
  const [kind, setKind] = useState<'consent' | 'record'>('consent')
  const mutation = {
    meta: { errorHandledInline: true },
    onSuccess: (saved: FormTemplate) => {
      void onSaved(saved)
      onClose()
    },
  }
  const create = useFormTemplatesCreate({ mutation })
  const update = useFormTemplatesPartialUpdate({ mutation })
  const failure = create.error ?? update.error
  const messages = apiErrorMessages(failure)

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        if (!name.trim()) return
        if (template) update.mutate({ id: template.id, data: { name: name.trim() } })
        else create.mutate({ data: { kind, name: name.trim() } })
      }}
    >
      <Stack>
        {!template && (
          <SegmentedControl
            fullWidth
            aria-label={t('forms.kind')}
            value={kind}
            onChange={(value) => setKind(value as typeof kind)}
            data={[
              { value: 'consent', label: t('forms.kinds.consent') },
              { value: 'record', label: t('forms.kinds.record') },
            ]}
          />
        )}
        <TextInput
          label={t('forms.name')}
          placeholder={t('forms.namePlaceholder')}
          required
          data-autofocus
          autoComplete="off"
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.currentTarget.value)}
          error={failure && (messages.fields.name ?? messages.message ?? t('errors.generic'))}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            type="submit"
            disabled={!name.trim()}
            loading={create.isPending || update.isPending}
          >
            {t(template ? 'common.save' : 'common.add')}
          </Button>
        </Group>
      </Stack>
    </form>
  )
}
