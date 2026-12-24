import { Badge, Button, Group, Modal, Stack, Text, Title } from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { IconDownload } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import { useDownload } from '../../../api/download'
import type { SignedForm } from '../../../api/generated/model'
import { getSignedFormsPdfRetrieveUrl } from '../../../api/generated/signed-forms/signed-forms'
import { formatDate, formatDateTime } from '../../../lib/format'
import { givenAnswers, tickedStatements } from './formState'

type Props = { form: SignedForm; opened: boolean; onClose: () => void }

/** The answers and the ticked statements, exactly as the client signed them. */
export function SignedFormModal({ form, opened, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const download = useDownload()
  const { client, form: template, treatments } = form.content
  const facts = [
    [t('visitForms.view.client'), client.name],
    [t('visitForms.view.treatment'), treatments.join(', ')],
    [
      t('visitForms.view.age'),
      client.birth_date
        ? t('visitForms.view.born', { day: formatDate(client.birth_date) })
        : t(client.said_adult ? 'visitForms.view.adult' : 'visitForms.view.minor'),
    ],
    form.is_minor && [
      t(`visitForms.view.guardian.${form.guardian_role || 'parent'}`),
      form.guardian_name,
    ],
    [t('visitForms.view.signed'), formatDateTime(form.signed_at)],
    [t('visitForms.view.handedOverBy'), form.handed_over_by],
    form.decision && [
      t(`visitForms.decisions.${form.decision}`),
      [form.decided_by, form.decision_note].filter(Boolean).join(': '),
    ],
  ].filter((fact): fact is [string, string] => Array.isArray(fact))

  return (
    <Modal opened={opened} onClose={onClose} title={template.name} size="lg" fullScreen={isPhone}>
      <Stack gap="lg">
        <Stack gap={4}>
          {facts.map(([name, value]) => (
            <Text key={name} size="sm">
              <Text span c="dimmed" inherit>
                {name}:{' '}
              </Text>
              {value}
            </Text>
          ))}
        </Stack>
        <Stack gap="sm">
          <Title order={3} size="h4">
            {t('visitForms.view.answers')}
          </Title>
          {givenAnswers(form).map((given) => (
            <div key={given.id}>
              <Text size="sm">{given.question}</Text>
              <Group gap="xs">
                <Text fw={600}>{t(`signing.answers.${given.answer}`)}</Text>
                {given.flagged && (
                  <Badge color="red" variant="light" tt="none">
                    {t('visitForms.view.flagged')}
                  </Badge>
                )}
              </Group>
              {given.details && <Text style={{ whiteSpace: 'pre-line' }}>{given.details}</Text>}
            </div>
          ))}
        </Stack>
        <Stack gap="sm">
          <Title order={3} size="h4">
            {t('visitForms.view.statements')}
          </Title>
          {tickedStatements(form).map((block) => (
            <Text key={block.id} size="sm">
              {block.text}
            </Text>
          ))}
        </Stack>
        <Button
          variant="default"
          w="fit-content"
          leftSection={<IconDownload size={16} />}
          loading={download.isPending}
          onClick={() => download.mutate(getSignedFormsPdfRetrieveUrl(form.id))}
        >
          {t('visitForms.pdf')}
        </Button>
      </Stack>
    </Modal>
  )
}
