import { NumberInput, Select, Stack, Switch } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

import { type PatchedSalesSettingsRequest, PaymentMethodEnum } from '../../../api/generated/model'
import {
  getSalesSettingsRetrieveQueryKey,
  useSalesSettingsPartialUpdate,
  useSalesSettingsRetrieve,
} from '../../../api/generated/sales/sales'
import { LoadFailed, Section } from './Section'

/** The salon's checkout settings: commission on free services, bulk closing and vouchers. */
export function CheckoutSection() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const settings = useSalesSettingsRetrieve()
  const update = useSalesSettingsPartialUpdate({
    mutation: {
      onSuccess: (saved) => {
        queryClient.setQueryData(getSalesSettingsRetrieveQueryKey(), saved)
        notifications.show({ color: 'green', message: t('salon.checkout.saved') })
      },
    },
  })
  const save = (data: PatchedSalesSettingsRequest) => update.mutate({ data })
  const values = settings.data

  return (
    <Section title={t('salon.checkout.title')} description={t('salon.checkout.description')}>
      {settings.isError ? (
        <LoadFailed onRetry={() => void settings.refetch()} />
      ) : (
        <Stack gap="md" maw={420}>
          <Switch
            label={t('salon.checkout.freeItemsEarnCommission')}
            description={t('salon.checkout.freeItemsEarnCommissionHint')}
            checked={values?.free_items_earn_commission ?? false}
            disabled={!values || update.isPending}
            onChange={(event) => save({ free_items_earn_commission: event.currentTarget.checked })}
          />
          <Select
            label={t('salon.checkout.bulkPaymentMethod')}
            description={t('salon.checkout.bulkPaymentMethodHint')}
            data={Object.values(PaymentMethodEnum).map((method) => ({
              value: method,
              label: t(`checkout.methods.${method}`),
            }))}
            value={values?.bulk_payment_method ?? null}
            disabled={!values || update.isPending}
            allowDeselect={false}
            onChange={(value) => value && save({ bulk_payment_method: value as PaymentMethodEnum })}
          />
          <NumberInput
            key={values?.voucher_validity_months}
            label={t('salon.checkout.voucherValidity')}
            description={t('salon.checkout.voucherValidityHint')}
            defaultValue={values?.voucher_validity_months}
            min={1}
            max={120}
            allowDecimal={false}
            disabled={!values || update.isPending}
            onBlur={(event) => {
              const months = Number(event.currentTarget.value)
              if (months >= 1 && months <= 120 && months !== values?.voucher_validity_months) {
                save({ voucher_validity_months: months })
              }
            }}
          />
        </Stack>
      )}
    </Section>
  )
}
