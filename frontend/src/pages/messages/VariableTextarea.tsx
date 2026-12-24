import { Button, Group, Stack, Text, Textarea } from '@mantine/core'
import { type ReactNode, useRef } from 'react'
import { useTranslation } from 'react-i18next'

import { insertVariable } from './messaging'

type Props = {
  label: string
  value: string
  onChange: (value: string) => void
  variables: readonly string[]
  minRows: number
  error?: ReactNode
  /** Shown between the text and the variables. */
  note?: ReactNode
}

/** The text of a message, with buttons that put ``{variable}`` where the cursor is. */
export function VariableTextarea({
  label,
  value,
  onChange,
  variables,
  minRows,
  error,
  note,
}: Props) {
  const { t } = useTranslation()
  const textarea = useRef<HTMLTextAreaElement>(null)
  const insert = (variable: string) => {
    const field = textarea.current
    const result = insertVariable(
      value,
      variable,
      field?.selectionStart ?? value.length,
      field?.selectionEnd ?? value.length,
    )
    onChange(result.text)
    requestAnimationFrame(() => {
      field?.focus()
      field?.setSelectionRange(result.cursor, result.cursor)
    })
  }

  return (
    <Stack gap="xs">
      <Textarea
        ref={textarea}
        label={label}
        autosize
        minRows={minRows}
        value={value}
        error={error}
        onChange={(event) => onChange(event.currentTarget.value)}
      />
      {note && (
        <Text size="sm" c="dimmed">
          {note}
        </Text>
      )}
      <Group gap={6}>
        <Text size="xs" c="dimmed">
          {t('messaging.templates.insert')}
        </Text>
        {variables.map((variable) => (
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
    </Stack>
  )
}
