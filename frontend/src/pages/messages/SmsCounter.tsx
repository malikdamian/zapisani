import { Alert, Badge, Checkbox, Group, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { Preview } from '../../api/generated/model'
import { formatMoney } from '../../lib/format'
import type { Settings } from './messaging'

type CounterProps = {
  preview: Pick<Preview, 'sample' | 'longest'> | undefined
  settings: Settings
  /** What makes the longest text, e.g. "długie imię i dwie usługi". */
  longestCase: string
  /** Without it the salon's setting cannot be changed here. */
  onStrip?: (strip: boolean) => void
}

/** Characters, parts and cost of an SMS, also in its longest case. */
export function SmsCounter({ preview, settings, longestCase, onStrip }: CounterProps) {
  const { t } = useTranslation()
  const sample = preview?.sample.sms
  const longest = preview?.longest.sms
  const warning = !sample
    ? undefined
    : !settings.strip_diacritics && sample.parts > 1
      ? t('messaging.templates.polishLetters', { count: sample.parts })
      : longest && longest.parts > 1
        ? t('messaging.templates.longest', { count: longest.parts })
        : undefined

  return (
    <Stack gap={6}>
      {sample && (
        <Group gap="sm">
          <Badge size="lg" variant="light" color={sample.parts > 1 ? 'orange' : 'green'} tt="none">
            {t('messaging.templates.count', {
              characters: sample.characters,
              parts: sample.parts,
              cost: formatMoney(sample.cost),
            })}
          </Badge>
          {longest && (
            <Text size="sm" c="dimmed">
              {t('messaging.templates.longestCount', {
                longest: longestCase,
                characters: longest.characters,
                parts: longest.parts,
              })}
            </Text>
          )}
        </Group>
      )}
      {onStrip && (
        <Checkbox
          size="xs"
          label={t('messaging.templates.strip')}
          checked={settings.strip_diacritics}
          onChange={(event) => onStrip(event.currentTarget.checked)}
        />
      )}
      {sample && sample.unicode_characters.length > 0 && (
        <Text size="xs" c="orange.8">
          {t('messaging.templates.unicode', { characters: sample.unicode_characters.join(' ') })}
        </Text>
      )}
      {warning && (
        <Alert color="orange" p="xs">
          {warning}
        </Alert>
      )}
    </Stack>
  )
}
