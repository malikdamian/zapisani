import {
  Alert,
  Button,
  Group,
  Modal,
  NumberInput,
  Radio,
  Stack,
  Text,
  TextInput,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { useMediaQuery } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../api/client'
import type { EndPackageMethodEnum, PackageDetail } from '../../api/generated/model'
import {
  usePackagesCorrectCreate,
  usePackagesEndCreate,
  usePackagesPartialUpdate,
} from '../../api/generated/packages/packages'
import { formatDay, formatPrice } from '../../lib/format'
import { fromCents, toCents } from '../../lib/money'
import { centsOf } from '../sales/checkout'
import { todayInApp } from '../vouchers/vouchers'
import { useRefreshPackages } from './queries'

export type PackageChange = 'extend' | 'correct' | 'end'

type Props = { karnet: PackageDetail; change: PackageChange | null; onClose: () => void }

/** What `manage_finance` changes in a karnet (PKG-6, mockup "Karnety"). */
export function PackageChangeModal({ karnet, change, onClose }: Props) {
  const { t } = useTranslation()
  const isPhone = useMediaQuery('(max-width: 47.99em)')
  const form = { karnet, onDone: onClose }
  return (
    <Modal
      opened={change !== null}
      onClose={onClose}
      title={change && t(`packages.${change}.title`)}
      fullScreen={isPhone}
    >
      {change === 'extend' && <ExtendForm {...form} />}
      {change === 'correct' && <CorrectForm {...form} />}
      {change === 'end' && <EndForm {...form} />}
    </Modal>
  )
}

type FormProps = { karnet: PackageDetail; onDone: () => void }

/** Closes the form with a message, or shows what the API refused. */
function useSaving(onDone: () => void) {
  const { t } = useTranslation()
  const refresh = useRefreshPackages()
  const [error, setError] = useState<string>()
  return {
    error,
    saving: (message: string) => ({
      onSuccess: () => {
        notifications.show({ color: 'green', message })
        void refresh()
        onDone()
      },
      onError: (problem: unknown) => {
        const messages = apiErrorMessages(problem)
        setError(messages.message ?? Object.values(messages.fields)[0] ?? t('errors.generic'))
      },
    }),
  }
}

function ExtendForm({ karnet, onDone }: FormProps) {
  const { t } = useTranslation()
  const { error, saving } = useSaving(onDone)
  const save = usePackagesPartialUpdate({ mutation: { meta: { errorHandledInline: true } } })
  const [day, setDay] = useState<string | null>(null)
  return (
    <Stack>
      <DatePickerInput
        label={t('packages.extend.day')}
        description={t('packages.extend.now', { date: formatDay(karnet.valid_until) })}
        valueFormat="DD.MM.YYYY"
        minDate={todayInApp()}
        value={day}
        onChange={setDay}
      />
      <Footer
        error={error}
        onCancel={onDone}
        action={
          <Button
            disabled={!day || day === karnet.valid_until}
            loading={save.isPending}
            onClick={() =>
              day &&
              save.mutate(
                { id: karnet.id, data: { valid_until: day } },
                saving(t('packages.extend.saved', { date: formatDay(day) })),
              )
            }
          >
            {t('packages.extend.save')}
          </Button>
        }
      />
    </Stack>
  )
}

function CorrectForm({ karnet, onDone }: FormProps) {
  const { t } = useTranslation()
  const { error, saving } = useSaving(onDone)
  const save = usePackagesCorrectCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [left, setLeft] = useState<number | null>(karnet.left)
  const [note, setNote] = useState('')
  const ready = left !== null && left !== karnet.left && note.trim() !== ''
  return (
    <Stack>
      <NumberInput
        label={t('packages.correct.left')}
        description={t('packages.correct.range', { total: karnet.treatments })}
        value={left ?? ''}
        onChange={(value) => setLeft(value === '' ? null : Number(value))}
        min={0}
        max={karnet.treatments}
        clampBehavior="strict"
        allowDecimal={false}
        data-autofocus
      />
      <TextInput
        label={t('packages.correct.note')}
        placeholder={t('packages.correct.notePlaceholder')}
        required
        maxLength={500}
        value={note}
        onChange={(event) => setNote(event.currentTarget.value)}
      />
      <Footer
        error={error}
        onCancel={onDone}
        action={
          <Button
            disabled={!ready}
            loading={save.isPending}
            onClick={() =>
              left !== null &&
              save.mutate(
                { id: karnet.id, data: { left, note: note.trim() } },
                saving(t('packages.correct.saved', { count: left })),
              )
            }
          >
            {t('common.save')}
          </Button>
        }
      />
    </Stack>
  )
}

const METHODS: readonly EndPackageMethodEnum[] = ['cash', 'transfer']

function EndForm({ karnet, onDone }: FormProps) {
  const { t } = useTranslation()
  const { error, saving } = useSaving(onDone)
  const save = usePackagesEndCreate({ mutation: { meta: { errorHandledInline: true } } })
  const [refund, setRefund] = useState<number | null>(toCents(karnet.suggested_refund))
  const [method, setMethod] = useState<EndPackageMethodEnum>('cash')
  const [reason, setReason] = useState('')
  const tooMuch = refund !== null && refund > toCents(karnet.paid)
  const ready = refund !== null && !tooMuch && reason.trim() !== ''
  return (
    <Stack>
      <Text size="sm">{t('packages.end.question', { name: karnet.client_name })}</Text>
      <NumberInput
        label={t('packages.end.refund')}
        description={t('packages.end.refundHint')}
        value={refund === null ? '' : refund / 100}
        onChange={(value) => setRefund(centsOf(value))}
        min={0}
        decimalScale={2}
        decimalSeparator=","
        rightSection="zł"
        hideControls
        error={tooMuch && t('packages.end.tooMuch', { amount: formatPrice(karnet.paid) })}
      />
      {Boolean(refund) && (
        <Radio.Group
          label={t('packages.end.method')}
          value={method}
          onChange={(value) => setMethod(value as EndPackageMethodEnum)}
        >
          <Group mt={6}>
            {METHODS.map((value) => (
              <Radio key={value} value={value} label={t(`packages.end.methods.${value}`)} />
            ))}
          </Group>
        </Radio.Group>
      )}
      <TextInput
        label={t('packages.end.reason')}
        placeholder={t('packages.end.reasonPlaceholder')}
        required
        maxLength={500}
        value={reason}
        onChange={(event) => setReason(event.currentTarget.value)}
      />
      <Footer
        error={error}
        onCancel={onDone}
        action={
          <Button
            color="red"
            disabled={!ready}
            loading={save.isPending}
            onClick={() =>
              refund !== null &&
              save.mutate(
                {
                  id: karnet.id,
                  data: { refund: fromCents(refund), method, reason: reason.trim() },
                },
                saving(
                  refund
                    ? t('packages.end.savedRefund', { amount: formatPrice(fromCents(refund)) })
                    : t('packages.end.saved'),
                ),
              )
            }
          >
            {t('packages.end.save')}
          </Button>
        }
      />
    </Stack>
  )
}

type FooterProps = { error: string | undefined; onCancel: () => void; action: ReactNode }

function Footer({ error, onCancel, action }: FooterProps) {
  const { t } = useTranslation()
  return (
    <>
      {error && <Alert color="red">{error}</Alert>}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
        {action}
      </Group>
    </>
  )
}
