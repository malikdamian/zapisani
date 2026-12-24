import {
  ActionIcon,
  Box,
  Button,
  Group,
  List,
  Paper,
  Stack,
  Text,
  Textarea,
  Title,
} from '@mantine/core'
import { IconArrowDown, IconArrowUp, IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { FormKindEnum, StatementBlock } from '../../../api/generated/model'
import { BlockFields, BlockSummary } from './BlockFields'
import {
  FIXED_STATEMENTS,
  type FormContent,
  type ListBlock,
  type ListKey,
  lines,
  moved,
  newId,
} from './forms'

// A longer list shows its first rows until someone asks for all.
const FOLD_ABOVE = 6
const FOLDED = 5

type Props = {
  kind: FormKindEnum
  content: FormContent
  readOnly: boolean
  onChange: (content: FormContent) => void
}

/** The content of a form in sections. A row opens for editing; one at a time. */
export function ContentEditor({ kind, content, readOnly, onChange }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState<string>()
  const list = (section: ListKey, name: SectionName, only?: StatementBlock['signer']) => (
    <BlockSection
      name={name}
      section={section}
      only={only}
      content={content}
      readOnly={readOnly}
      onChange={onChange}
      open={open}
      onOpen={setOpen}
    />
  )
  const advice = (when: 'before' | 'after') => (
    <Section title={t(`forms.sections.${when}`)}>
      {readOnly ? (
        <List size="sm" spacing={4}>
          {lines(content[when].text).map((item, index) => (
            <List.Item key={index}>{item}</List.Item>
          ))}
        </List>
      ) : (
        <Textarea
          aria-label={t(`forms.sections.${when}`)}
          description={t('forms.adviceHint')}
          autosize
          minRows={3}
          value={content[when].text}
          onChange={(event) =>
            onChange({
              ...content,
              [when]: { ...content[when], text: event.currentTarget.value },
            })
          }
        />
      )}
    </Section>
  )

  if (kind === 'record') return list('fields', 'fields')
  if (kind === 'common') {
    return (
      <Stack gap="lg">
        {list('texts', 'privacy')}
        {list('statements', 'clientStatements', 'client')}
        {list('statements', 'guardianStatements', 'guardian')}
      </Stack>
    )
  }
  return (
    <Stack gap="lg">
      {list('texts', 'texts')}
      {list('questions', 'questions')}
      {advice('before')}
      {advice('after')}
      {list('statements', 'statements', 'client')}
    </Stack>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Stack gap="xs">
      <Title order={4} size="h5">
        {title}
      </Title>
      {children}
    </Stack>
  )
}

type SectionName =
  | 'texts'
  | 'questions'
  | 'statements'
  | 'fields'
  | 'privacy'
  | 'clientStatements'
  | 'guardianStatements'

type BlockSectionProps = Omit<Props, 'kind'> & {
  name: SectionName
  section: ListKey
  /** Statements are shown separately for each person who signs. */
  only?: StatementBlock['signer']
  open: string | undefined
  onOpen: (id: string | undefined) => void
}

function BlockSection({
  name,
  section,
  only,
  content,
  readOnly,
  onChange,
  open,
  onOpen,
}: BlockSectionProps) {
  const { t } = useTranslation()
  const [showAll, setShowAll] = useState(false)
  const mine = (block: ListBlock) => !only || block.type !== 'statement' || block.signer === only
  const all: ListBlock[] = content[section]
  const blocks = all.filter(mine)
  const folded = blocks.length > FOLD_ABOVE && !showAll
  const shown = folded ? blocks.slice(0, FOLDED) : blocks
  const save = (next: ListBlock[]) =>
    onChange({ ...content, [section]: [...all.filter((block) => !mine(block)), ...next] })
  const add = () => {
    const block = emptyBlock(section, content, only)
    save([...blocks, block])
    setShowAll(true)
    onOpen(block.id)
  }

  return (
    <Section title={t(`forms.sections.${name}`)}>
      {blocks.length === 0 && (
        <Text size="sm" c="dimmed">
          {t('forms.sectionEmpty')}
        </Text>
      )}
      {shown.map((block, index) => {
        const editing = !readOnly && open === block.id
        const label = t('forms.blockName', {
          number: index + 1,
          section: t(`forms.sections.${name}`),
        })
        return (
          <Paper key={block.id} withBorder p="sm" radius="md">
            <Group align="flex-start" wrap="nowrap" gap="sm">
              <Text size="sm" c="dimmed" w={20} ta="right" style={{ flexShrink: 0 }}>
                {index + 1}
              </Text>
              <Box style={{ flex: 1, minWidth: 0 }}>
                {editing ? (
                  <Stack gap="sm">
                    <BlockFields
                      block={block}
                      onChange={(changed) =>
                        save(blocks.map((item) => (item.id === block.id ? changed : item)))
                      }
                    />
                    <Group>
                      <Button size="xs" variant="default" onClick={() => onOpen(undefined)}>
                        {t('forms.done')}
                      </Button>
                    </Group>
                  </Stack>
                ) : (
                  <BlockSummary block={block} />
                )}
              </Box>
              {!readOnly && !editing && (
                <Group gap={2} wrap="wrap" justify="flex-end" maw={{ base: 92, sm: 'none' }}>
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={t('common.moveUp', { name: label })}
                    disabled={index === 0}
                    onClick={() => save(moved(blocks, index, -1))}
                  >
                    <IconArrowUp size={16} />
                  </ActionIcon>
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={t('common.moveDown', { name: label })}
                    disabled={index === blocks.length - 1}
                    onClick={() => save(moved(blocks, index, 1))}
                  >
                    <IconArrowDown size={16} />
                  </ActionIcon>
                  <ActionIcon
                    variant="subtle"
                    color="gray"
                    aria-label={t('forms.editBlock', { name: label })}
                    onClick={() => onOpen(block.id)}
                  >
                    <IconPencil size={16} />
                  </ActionIcon>
                  <ActionIcon
                    variant="subtle"
                    color="red"
                    aria-label={t('forms.removeBlock', { name: label })}
                    disabled={FIXED_STATEMENTS.includes(block.id)}
                    onClick={() => save(blocks.filter((item) => item.id !== block.id))}
                  >
                    <IconTrash size={16} />
                  </ActionIcon>
                </Group>
              )}
            </Group>
          </Paper>
        )
      })}
      <Group gap="xs">
        {blocks.length > FOLD_ABOVE && (
          <Button variant="default" size="xs" onClick={() => setShowAll(!showAll)}>
            {folded ? t('forms.showAll', { count: blocks.length }) : t('forms.showLess')}
          </Button>
        )}
        {!readOnly && (
          <Button variant="default" size="xs" leftSection={<IconPlus size={16} />} onClick={add}>
            {t(`forms.add.${section}`)}
          </Button>
        )}
      </Group>
    </Section>
  )
}

function emptyBlock(
  section: ListKey,
  content: FormContent,
  signer: StatementBlock['signer'] = 'client',
): ListBlock {
  switch (section) {
    case 'texts':
      return { type: 'text', id: newId('text', content), title: null, text: '' }
    case 'questions':
      return {
        type: 'question',
        id: newId('question', content),
        text: '',
        details: null,
        flag: 'yes',
      }
    case 'statements':
      return {
        type: 'statement',
        id: newId('statement', content),
        text: '',
        required: true,
        signer,
      }
    case 'fields':
      return {
        type: 'field',
        id: newId('field', content),
        label: '',
        value: 'text',
        unit: null,
        choices: [],
        required: false,
        match: false,
      }
  }
}
