import {
  Alert,
  Checkbox,
  List,
  Modal,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useMediaQuery } from '@mantine/hooks'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { QuestionBlock } from '../../../api/generated/model'
import { useTreatmentSettingsRetrieve } from '../../../api/generated/treatments/treatments'
import { contentOf, fillText, type FormContent, lines } from './forms'

type Props = {
  opened: boolean
  onClose: () => void
  name: string
  content: FormContent
  /** The start of every form; empty until someone approves it. */
  common: FormContent | undefined
}

const NOTHING = contentOf([])

/** What the client reads and answers, on one page. Nothing is saved. */
export function FormPreview({ opened, onClose, name, content, common = NOTHING }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 48em)')
  const settings = useTreatmentSettingsRetrieve({ query: { enabled: opened } })
  const fill = (text: string) =>
    fillText(text, {
      ...settings.data?.placeholders,
      zabieg: name.toLocaleLowerCase('pl'),
    })
  const statements = (of: FormContent) =>
    of.statements
      .filter((block) => block.signer === 'client')
      .map((block) => <Checkbox key={block.id} size="md" label={fill(block.text)} />)
  const advice = (when: 'before' | 'after') => {
    const items = lines(content[when].text)
    return (
      items.length > 0 && (
        <Stack gap={4}>
          <Text fw={600}>{t(`forms.sections.${when}`)}</Text>
          <List spacing={4}>
            {items.map((item, index) => (
              <List.Item key={index}>{fill(item)}</List.Item>
            ))}
          </List>
        </Stack>
      )
    )
  }

  return (
    <Modal
      opened={opened}
      onClose={onClose}
      title={t('forms.preview.title')}
      size="lg"
      fullScreen={isPhone}
    >
      <Stack gap="lg">
        <Alert color="gray">{t('forms.preview.note')}</Alert>
        <Title order={3}>{name}</Title>
        {common.texts.map((block) => (
          <Text key={block.id}>{fill(block.text)}</Text>
        ))}
        {statements(common)}
        {content.questions.map((block) => (
          <PreviewQuestion key={block.id} block={block} />
        ))}
        {content.texts.map((block) => (
          <div key={block.id}>
            {block.title && <Text fw={600}>{block.title}</Text>}
            <Text style={{ whiteSpace: 'pre-line' }}>{fill(block.text)}</Text>
          </div>
        ))}
        {advice('before')}
        {advice('after')}
        {statements(content)}
      </Stack>
    </Modal>
  )
}

function PreviewQuestion({ block }: { block: QuestionBlock }) {
  const { t } = useTranslation()
  const [answer, setAnswer] = useState('')
  return (
    <Stack gap="xs">
      <Text fw={600}>{block.text}</Text>
      <SegmentedControl
        aria-label={block.text}
        value={answer}
        onChange={setAnswer}
        data={(['yes', 'no', 'unknown'] as const).map((value) => ({
          value,
          label: t(`forms.answers.${value}`),
        }))}
      />
      {answer === 'yes' && block.details && <TextInput label={block.details} />}
    </Stack>
  )
}
