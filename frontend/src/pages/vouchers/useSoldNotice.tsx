import { notifications } from '@mantine/notifications'
import { useTranslation } from 'react-i18next'

import type { Sale } from '../../api/generated/model'
import { vouchersRetrieve } from '../../api/generated/vouchers/vouchers'
import { formatMoney } from '../../lib/format'
import { SoldVoucher } from './SoldVoucher'

/** Shows the code of every voucher a sale sold: it has to go on the paper the client takes. */
export function useSoldNotice() {
  const { t } = useTranslation()
  return async (sale: Sale) => {
    const ids = sale.items.flatMap((item) => item.voucher ?? [])
    const found = await Promise.allSettled(ids.map((id) => vouchersRetrieve(id)))
    for (const result of found) {
      if (result.status === 'fulfilled') {
        const voucher = result.value
        notifications.show({
          color: 'green',
          // Stays until it is closed, so there is time to write the code down.
          autoClose: false,
          title: t('vouchers.sell.sold', { amount: formatMoney(voucher.value) }),
          message: <SoldVoucher voucher={voucher} />,
        })
      } else {
        // The sale is saved; only its code could not be read.
        notifications.show({ color: 'green', message: t('vouchers.sell.soldNoCode') })
      }
    }
  }
}
