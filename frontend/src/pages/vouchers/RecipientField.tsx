import { Autocomplete } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useTranslation } from 'react-i18next'

import { useClientsList } from '../../api/generated/clients/clients'
import { formatPhone } from '../../lib/format'
import { clientName } from '../clients/clients'

export type Recipient = { name: string; client: number | null }

type Props = {
  value: Recipient
  onChange: (value: Recipient) => void
  label?: string
  error?: string
  size?: 'xs' | 'sm'
}

/** "Dla kogo" of a voucher sold (FIX-4): a first and last name, typed or taken from a client, so
 * the voucher can be found by it at checkout. */
export function RecipientField({ value, onChange, label, error, size = 'sm' }: Props) {
  const { t } = useTranslation()
  const [query] = useDebouncedValue(value.name.trim(), 250)
  const found = useClientsList(
    { search: query, is_archived: false, page_size: 5 },
    { query: { enabled: value.client === null && query.length >= 2 } },
  )
  const clients = value.client === null ? (found.data?.results ?? []) : []
  const option = (client: (typeof clients)[number]) =>
    [clientName(client), client.phone ? formatPhone(client.phone) : ''].filter(Boolean).join(' · ')

  return (
    <Autocomplete
      label={label}
      aria-label={t('vouchers.recipient.label')}
      // Without a label above it, the field says itself what it is for.
      placeholder={t(label ? 'vouchers.recipient.placeholder' : 'vouchers.recipient.label')}
      description={label ? t('vouchers.recipient.hint') : undefined}
      value={value.name}
      onChange={(name) => {
        const picked = clients.find((client) => option(client) === name)
        onChange(picked ? { name: clientName(picked), client: picked.id } : { name, client: null })
      }}
      data={clients.map(option)}
      filter={({ options }) => options}
      error={error}
      size={size}
      required={Boolean(label)}
    />
  )
}
