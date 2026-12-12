import { Button } from '@mantine/core'
import { IconArrowsSort, IconCheck } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

/** Turns a list's "Zmień kolejność" mode on, and "Gotowe" off. */
export function ReorderButton({ on, onChange }: { on: boolean; onChange: (on: boolean) => void }) {
  const { t } = useTranslation()
  return (
    <Button
      variant={on ? 'filled' : 'default'}
      leftSection={on ? <IconCheck size={16} /> : <IconArrowsSort size={16} />}
      onClick={() => onChange(!on)}
    >
      {on ? t('common.reorderDone') : t('common.reorder')}
    </Button>
  )
}
