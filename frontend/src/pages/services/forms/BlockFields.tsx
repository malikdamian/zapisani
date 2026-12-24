import {
  Badge,
  Checkbox,
  Group,
  Select,
  SimpleGrid,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type {
  FieldBlock,
  QuestionBlock,
  StatementBlock,
  TextBlock,
} from '../../../api/generated/model'
import { FIXED_STATEMENTS, type ListBlock } from './forms'

const NO_FLAG = 'none'

type BlockProps<B extends ListBlock> = { block: B; onChange: (block: B) => void }

/** The fields of one block that is open for editing. */
export function BlockFields({ block, onChange }: BlockProps<ListBlock>) {
  switch (block.type) {
    case 'text':
      return <TextFields block={block} onChange={onChange} />
    case 'question':
      return <QuestionFields block={block} onChange={onChange} />
    case 'statement':
      return <StatementFields block={block} onChange={onChange} />
    case 'field':
      return <RecordFieldFields block={block} onChange={onChange} />
  }
}

function TextFields({ block, onChange }: BlockProps<TextBlock>) {
  const { t } = useTranslation()
  return (
    <>
      <TextInput
        label={t('forms.block.title')}
        value={block.title ?? ''}
        onChange={(event) => onChange({ ...block, title: event.currentTarget.value || null })}
      />
      <Textarea
        label={t('forms.block.text')}
        required
        autosize
        minRows={3}
        value={block.text}
        onChange={(event) => onChange({ ...block, text: event.currentTarget.value })}
      />
    </>
  )
}

function QuestionFields({ block, onChange }: BlockProps<QuestionBlock>) {
  const { t } = useTranslation()
  return (
    <>
      <Textarea
        label={t('forms.block.question')}
        required
        autosize
        data-autofocus
        value={block.text}
        onChange={(event) => onChange({ ...block, text: event.currentTarget.value })}
      />
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput
          label={t('forms.block.details')}
          description={t('forms.block.detailsHint')}
          value={block.details ?? ''}
          onChange={(event) => onChange({ ...block, details: event.currentTarget.value || null })}
        />
        <Select
          label={t('forms.block.flag')}
          description={t('forms.block.flagHint')}
          allowDeselect={false}
          data={[
            { value: 'yes', label: t('forms.flags.yes') },
            { value: 'no', label: t('forms.flags.no') },
            { value: NO_FLAG, label: t('forms.flags.none') },
          ]}
          value={block.flag ?? NO_FLAG}
          onChange={(value) =>
            onChange({ ...block, flag: value === 'yes' || value === 'no' ? value : null })
          }
        />
      </SimpleGrid>
    </>
  )
}

function StatementFields({ block, onChange }: BlockProps<StatementBlock>) {
  const { t } = useTranslation()
  const fixed = FIXED_STATEMENTS.includes(block.id)
  return (
    <>
      <Textarea
        label={t('forms.block.statement')}
        required
        autosize
        value={block.text}
        onChange={(event) => onChange({ ...block, text: event.currentTarget.value })}
      />
      <Checkbox
        label={t('forms.block.requiredStatement')}
        description={fixed ? t('forms.block.fixedStatement') : undefined}
        checked={block.required}
        disabled={fixed}
        onChange={(event) => onChange({ ...block, required: event.currentTarget.checked })}
      />
    </>
  )
}

function RecordFieldFields({ block, onChange }: BlockProps<FieldBlock>) {
  const { t } = useTranslation()
  return (
    <>
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <TextInput
          label={t('forms.block.label')}
          required
          value={block.label}
          onChange={(event) => onChange({ ...block, label: event.currentTarget.value })}
        />
        <Select
          label={t('forms.block.value')}
          allowDeselect={false}
          data={(['text', 'number', 'choice'] as const).map((value) => ({
            value,
            label: t(`forms.values.${value}`),
          }))}
          value={block.value}
          onChange={(value) => value && onChange({ ...block, value: value as FieldBlock['value'] })}
        />
        {block.value === 'number' && (
          <TextInput
            label={t('forms.block.unit')}
            placeholder={t('forms.block.unitPlaceholder')}
            value={block.unit ?? ''}
            onChange={(event) => onChange({ ...block, unit: event.currentTarget.value || null })}
          />
        )}
      </SimpleGrid>
      {block.value === 'choice' && (
        <Textarea
          label={t('forms.block.choices')}
          description={t('forms.block.choicesHint')}
          autosize
          minRows={3}
          // Empty lines are dropped on the backend, so typing a new line works here.
          value={block.choices.join('\n')}
          onChange={(event) =>
            onChange({ ...block, choices: event.currentTarget.value.split('\n') })
          }
        />
      )}
      <Checkbox
        label={t('forms.block.requiredField')}
        checked={block.required}
        onChange={(event) => onChange({ ...block, required: event.currentTarget.checked })}
      />
      <Checkbox
        label={t('forms.block.match')}
        description={t('forms.block.matchHint')}
        checked={block.match}
        onChange={(event) => onChange({ ...block, match: event.currentTarget.checked })}
      />
    </>
  )
}

/** One block as text. */
export function BlockSummary({ block }: { block: ListBlock }) {
  const { t } = useTranslation()
  if (block.type === 'text') {
    return (
      <>
        {block.title && (
          <Text size="sm" fw={600}>
            {block.title}
          </Text>
        )}
        <Words text={block.text} />
      </>
    )
  }
  if (block.type === 'question') {
    return (
      <>
        <Words text={block.text} />
        <Text size="xs" c="dimmed">
          {[
            block.details && t('forms.detailsAfterYes', { details: block.details }),
            t(`forms.flags.${block.flag === null ? 'none' : (block.flag as 'yes' | 'no')}`),
          ]
            .filter(Boolean)
            .join(' · ')}
        </Text>
      </>
    )
  }
  if (block.type === 'statement') {
    return (
      <>
        <Words text={block.text} />
        {!block.required && (
          <Text size="xs" c="dimmed">
            {t('forms.optional')}
          </Text>
        )}
      </>
    )
  }
  return (
    <Group gap="xs">
      <Words text={[block.label, block.unit].filter(Boolean).join(', ')} />
      <Text size="xs" c="dimmed">
        {block.value === 'choice'
          ? block.choices.filter(Boolean).join(' / ')
          : t(`forms.values.${block.value}`)}
      </Text>
      {block.required && (
        <Badge size="sm" variant="light" color="gray">
          {t('forms.requiredBadge')}
        </Badge>
      )}
      {block.match && (
        <Badge size="sm" variant="light" color="gray">
          {t('forms.matchBadge')}
        </Badge>
      )}
    </Group>
  )
}

function Words({ text }: { text: string }) {
  const { t } = useTranslation()
  return text.trim() ? (
    <Text size="sm" style={{ whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>
      {text}
    </Text>
  ) : (
    <Text size="sm" c="red">
      {t('forms.noText')}
    </Text>
  )
}
