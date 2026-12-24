import { Autocomplete, Select, SimpleGrid, TextInput } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { FieldBlock, TreatmentRecord } from '../../../api/generated/model'
import { valuesOf } from './record'

type Props = {
  blocks: readonly FieldBlock[]
  values: Record<string, string>
  onChange: (values: Record<string, string>) => void
  previous: TreatmentRecord | undefined
  /** Body areas of earlier records. */
  areas: string[]
  errors: Record<string, string>
}

/** The settings, each with its previous value; a changed one stands out. */
export function RecordFields({ blocks, values, onChange, previous, areas, errors }: Props) {
  const { t } = useTranslation()
  const before = previous ? valuesOf(previous) : {}
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, lg: 3 }}>
      {blocks.map((block) => {
        const value = values[block.id] ?? ''
        const last = before[block.id]
        const changed = Boolean(value && last && value !== last)
        const props = {
          label: [block.label, block.unit].filter(Boolean).join(', '),
          required: block.required,
          description: last ? t('treatment.previously', { value: last }) : undefined,
          inputWrapperOrder: ['label', 'input', 'description', 'error'] as (
            'label' | 'input' | 'description' | 'error'
          )[],
          error: errors[`values.${block.id}`],
          styles: changed ? { input: { borderColor: 'var(--mantine-color-brand-8)' } } : undefined,
        }
        const set = (next: string) => onChange({ ...values, [block.id]: next })
        if (block.value === 'choice') {
          return (
            <Select
              key={block.id}
              {...props}
              data={block.choices}
              clearable={!block.required}
              value={value || null}
              onChange={(next) => set(next ?? '')}
            />
          )
        }
        return block.match ? (
          <Autocomplete key={block.id} {...props} data={areas} value={value} onChange={set} />
        ) : (
          <TextInput
            key={block.id}
            {...props}
            autoComplete="off"
            inputMode={block.value === 'number' ? 'decimal' : undefined}
            value={value}
            onChange={(event) => set(event.currentTarget.value)}
          />
        )
      })}
    </SimpleGrid>
  )
}
