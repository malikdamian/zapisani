import { notifications } from '@mantine/notifications'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router'

import {
  getMessagingCampaignsListQueryKey,
  getMessagingCampaignsMessagesListQueryKey,
  getMessagingCampaignsRetrieveQueryKey,
  messagingCampaignsPartialUpdate,
  messagingCampaignsPreviewCreate,
  useMessagingCampaignsCreate,
} from '../../../api/generated/messaging/messaging'
import type {
  Campaign,
  CampaignPreviewInputRequest,
  PatchedCampaignRequest,
} from '../../../api/generated/model'
import { todayInApp } from '../../vouchers/vouchers'
import {
  type CampaignDraft,
  copyOf,
  draftDay,
  draftRequest,
  newCampaign,
  startDraft,
} from './campaigns'

const SAVE_AFTER = 600
export const PREVIEW_KEY = 'campaign-preview'

/** Keeps a changed campaign in the cache, so its page and the list show it at once. */
export function useKeepCampaign(): (campaign: Campaign) => void {
  const queryClient = useQueryClient()
  return useCallback(
    (campaign) => {
      queryClient.setQueryData(getMessagingCampaignsRetrieveQueryKey(campaign.id), campaign)
      void queryClient.invalidateQueries({ queryKey: getMessagingCampaignsListQueryKey() })
      void queryClient.invalidateQueries({
        queryKey: getMessagingCampaignsMessagesListQueryKey(campaign.id),
      })
    },
    [queryClient],
  )
}

/** Makes a draft, with the given clients or for the filters, and opens it. */
export function useNewCampaign() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const keep = useKeepCampaign()
  const create = useMessagingCampaignsCreate({
    mutation: {
      onSuccess: (campaign) => {
        keep(campaign)
        void navigate(`/messages/campaigns/${campaign.id}`)
      },
    },
  })
  return {
    isPending: create.isPending,
    copy: (campaign: Campaign) =>
      create.mutate({ data: copyOf(campaign, t('campaigns.results.copySuffix')) }),
    open: (picked?: number[]) =>
      create.mutate({
        data: newCampaign(t('campaigns.defaultName', { day: draftDay(todayInApp()) }), picked),
      }),
  }
}

/** The numbers of a draft as it is on the screen, saved or not. */
export function useCampaignPreview(request: CampaignPreviewInputRequest) {
  return useQuery({
    queryKey: [PREVIEW_KEY, request],
    queryFn: ({ signal }) => messagingCampaignsPreviewCreate(request, { signal }),
    placeholderData: keepPreviousData,
    staleTime: 0,
    retry: false,
    meta: { errorHandledInline: true },
  })
}

/** A draft that saves itself shortly after a change, and when the page is left. */
export function useCampaignDraft(campaign: Campaign) {
  const { id } = campaign
  const keep = useKeepCampaign()
  const [draft, setDraft] = useState<CampaignDraft>(() => startDraft(campaign, todayInApp()))
  const [savedBody, setSavedBody] = useState(() => JSON.stringify(draftRequest(draft)))
  const [error, setError] = useState<unknown>(null)
  const latest = useRef(draft)
  const saved = useRef(savedBody)
  const running = useRef<Promise<boolean> | null>(null)

  const change = useCallback((changes: Partial<CampaignDraft>) => {
    latest.current = { ...latest.current, ...changes }
    setDraft(latest.current)
  }, [])

  /** Saves what is not saved yet; false when the server refused it. One request at a time, so an
   * older version never overwrites a newer one. */
  const save = useCallback((): Promise<boolean> => {
    const run = async () => {
      for (;;) {
        const body = JSON.stringify(draftRequest(latest.current))
        if (body === saved.current) return true
        try {
          const result = await messagingCampaignsPartialUpdate(
            id,
            JSON.parse(body) as PatchedCampaignRequest,
          )
          saved.current = body
          setSavedBody(body)
          setError(null)
          keep(result)
        } catch (failure) {
          setError(failure)
          return false
        }
      }
    }
    running.current ??= run().finally(() => {
      running.current = null
    })
    return running.current
  }, [id, keep])

  useEffect(() => {
    const timer = setTimeout(() => void save(), SAVE_AFTER)
    return () => clearTimeout(timer)
  }, [draft, save])
  useEffect(() => () => void save(), [save])

  return {
    draft,
    change,
    save,
    error,
    /** Changes with every save, for what the server works out from the saved draft. */
    savedBody,
    isSaved: savedBody === JSON.stringify(draftRequest(draft)),
  }
}

export function useNotifySaved() {
  return (message: string) => notifications.show({ color: 'green', message })
}
