import { Chip, Group, Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'

import type { PaymentMethodEnum } from '../../api/generated/model'

const METHODS: readonly PaymentMethodEnum[] = ['card', 'cash', 'blik', 'transfer']

type Props = { value: PaymentMethodEnum; onChange: (method: PaymentMethodEnum) => void }

export function PaymentMethodChips({ value, onChange }: Props) {
  const { t } = useTranslation()
  return (
    <Stack gap={6}>
      <Text size="sm" fw={500}>
        {t('packages.sell.method')}
      </Text>
      <Chip.Group value={value} onChange={(method) => onChange(method as PaymentMethodEnum)}>
        <Group gap="xs" role="group" aria-label={t('packages.sell.method')}>
          {METHODS.map((method) => (
            <Chip key={method} value={method}>
              {t(`checkout.methods.${method}`)}
            </Chip>
          ))}
        </Group>
      </Chip.Group>
    </Stack>
  )
}
