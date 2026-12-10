import { Loader, TextInput } from '@mantine/core'
import { IconCheck } from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { cellText, parseCell } from './amounts'

const SAVED_TICK_MS = 2000

type Props = {
  label: string
  /** Show the label above the field (cards) instead of only to screen readers (table). */
  withLabel?: boolean
  amount: string
  onSave: (amount: string) => Promise<void>
}

/** A spreadsheet-like cell: saves when the person leaves it or presses Enter; Esc undoes. */
export function AmountInput({ label, withLabel = false, amount, onSave }: Props) {
  const { t } = useTranslation()
  // What the person is typing; null shows the saved amount.
  const [draft, setDraft] = useState<string | null>(null)
  const [error, setError] = useState<string>()
  const [saving, setSaving] = useState(false)
  // A tick for a moment after saving, as nothing else shows that the cell was saved.
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (!saved) return
    const timer = setTimeout(() => setSaved(false), SAVED_TICK_MS)
    return () => clearTimeout(timer)
  }, [saved])

  const commit = async () => {
    if (draft === null) return
    const parsed = parseCell(draft)
    if (parsed === null) {
      setError(t('finance.staffCosts.invalidAmount'))
      return
    }
    setError(undefined)
    if (parsed === amount) {
      setDraft(null)
      return
    }
    setSaving(true)
    try {
      await onSave(parsed)
      setDraft(null)
      setSaved(true)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t('errors.generic'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <TextInput
      label={withLabel ? label : undefined}
      aria-label={withLabel ? undefined : label}
      value={draft ?? cellText(amount)}
      placeholder="0"
      inputMode="decimal"
      autoComplete="off"
      error={error}
      rightSection={
        saving ? (
          <Loader size="xs" />
        ) : saved ? (
          <IconCheck
            size={16}
            color="var(--mantine-color-green-7)"
            role="img"
            aria-label={t('finance.staffCosts.saved')}
          />
        ) : (
          'zł'
        )
      }
      styles={{ input: { textAlign: 'right' } }}
      onChange={(event) => setDraft(event.currentTarget.value)}
      onBlur={() => void commit()}
      onKeyDown={(event) => {
        if (event.key === 'Enter') event.currentTarget.blur()
        if (event.key === 'Escape') {
          setDraft(null)
          setError(undefined)
        }
      }}
    />
  )
}
