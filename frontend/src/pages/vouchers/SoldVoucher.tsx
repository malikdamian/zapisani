import { Button, CopyButton, Group, Text } from '@mantine/core'
import { IconCheck, IconCopy } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

import type { VoucherDetail } from '../../api/generated/model'
import { formatCode } from './vouchers'

/** The code to copy, in the message after a sale. */
export function SoldVoucher({ voucher }: { voucher: VoucherDetail }) {
  const { t } = useTranslation()
  return (
    <>
      {voucher.recipient_name && (
        <Text size="sm">{t('vouchers.forWhom', { name: voucher.recipient_name })}</Text>
      )}
      <Group gap="xs">
        <Text fw={700} c="var(--mantine-color-text)" style={{ letterSpacing: 1 }}>
          {formatCode(voucher.code)}
        </Text>
        <CopyButton value={formatCode(voucher.code)}>
          {({ copied, copy }) => (
            <Button
              size="compact-sm"
              variant="subtle"
              leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
              onClick={copy}
            >
              {copied ? t('clients.card.copied') : t('clients.card.copy')}
            </Button>
          )}
        </CopyButton>
      </Group>
    </>
  )
}
