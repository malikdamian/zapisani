import { useTranslation } from 'react-i18next'

import { useClientsTagsList } from '../../../api/generated/clients/clients'
import type { Campaign } from '../../../api/generated/model'
import {
  useServicesCategoriesList,
  useServicesList,
} from '../../../api/generated/services/services'
import { useStaffMembersList } from '../../../api/generated/staff/staff'
import { clientName } from '../../clients/clients'
import { EVERYONE } from './campaigns'

/** Whom a campaign is for, in a few words: "Laser · ponad 60 dni temu". */
export function useAudienceText(): (campaign: Campaign) => string {
  const { t } = useTranslation()
  const services = useServicesList()
  const categories = useServicesCategoriesList()
  const staff = useStaffMembersList()
  const tags = useClientsTagsList()
  const names = <T extends { id: number }>(
    items: T[] | undefined,
    ids: number[],
    name: (item: T) => string,
  ) => (items ?? []).filter((item) => ids.includes(item.id)).map(name)

  return (campaign) => {
    if (campaign.audience_mode === 'picked') {
      return t('campaigns.audience.picked', { count: campaign.picked_clients?.length ?? 0 })
    }
    const audience = { ...EVERYONE, no_upcoming_visit: false, ...campaign.audience }
    const parts = [
      ...names(categories.data, audience.categories, (item) => item.name),
      ...names(services.data, audience.services, (item) => item.name),
      ...names(staff.data, audience.staff_members, clientName),
      ...names(tags.data, audience.tags, (item) => item.name),
    ]
    if (audience.last_visit !== 'any') {
      parts.push(
        t(`campaigns.audience.${audience.last_visit}`, { count: audience.last_visit_days }),
      )
    }
    if (audience.no_upcoming_visit) parts.push(t('campaigns.audience.noUpcoming'))
    return parts.join(' · ') || t('campaigns.audience.everyone')
  }
}
