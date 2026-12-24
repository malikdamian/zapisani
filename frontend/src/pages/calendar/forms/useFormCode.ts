import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { apiErrorMessages } from '../../../api/client'
import {
  getBookingsFormsRetrieveQueryKey,
  useBookingsFormsHandOver,
} from '../../../api/generated/bookings/bookings'
import type { HandedOver } from '../../../api/generated/model'

export type FormCode = {
  shown: HandedOver | null
  error: string | undefined
  loading: boolean
  /** Ends an earlier code of this visit. */
  request: () => void
}

/** The QR code of the visit's form. The server gives its address only once, so the code lives as
 * long as the panel. */
export function useFormCode(booking: number): FormCode {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [shown, setShown] = useState<HandedOver | null>(null)
  const [error, setError] = useState<string>()
  const handOver = useBookingsFormsHandOver({
    mutation: {
      meta: { errorHandledInline: true },
      onSuccess: async (code) => {
        // The dialog compares the code with the waiting form, so that is read first.
        await queryClient.invalidateQueries({
          queryKey: getBookingsFormsRetrieveQueryKey(booking),
        })
        setShown(code)
      },
      onError: (problem) => {
        const { message, fields } = apiErrorMessages(problem)
        setError(message ?? Object.values(fields)[0] ?? t('errors.generic'))
      },
    },
  })
  return {
    shown,
    error,
    loading: handOver.isPending,
    request: () => {
      setShown(null)
      setError(undefined)
      handOver.mutate({ id: booking, data: { mode: 'code' } })
    },
  }
}
