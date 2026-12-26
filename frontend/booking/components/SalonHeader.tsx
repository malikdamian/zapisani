import { Anchor, Box, Group, Text } from '@mantine/core'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'

import { formatPhone } from '../../src/lib/format'
import { getOnlineLogoRetrieveUrl } from '../api/generated/endpoints'
import classes from '../page.module.css'
import { phoneLink, useSalon } from '../salon'

function initials(name: string): string {
  const words = name.split(/\s+/).filter(Boolean)
  return words
    .slice(0, 2)
    .map((word) => word.charAt(0).toLocaleUpperCase('pl'))
    .join('')
}

export function SalonHeader({ action }: { action?: ReactNode }) {
  const { t } = useTranslation()
  const { slug, salon } = useSalon()
  return (
    <header className={classes.salonHeader}>
      <Box className={classes.headerRow} px={20} py={16} style={{ gap: 12 }}>
        <Box
          className={classes.logo}
          data-image={salon.logo_version ? true : undefined}
          aria-hidden
        >
          {salon.logo_version ? (
            <img src={`${getOnlineLogoRetrieveUrl(slug)}?v=${salon.logo_version}`} alt="" />
          ) : (
            initials(salon.name)
          )}
        </Box>
        <Box style={{ flex: 1, minWidth: 0 }}>
          <Group justify="space-between" wrap="nowrap" gap={12}>
            <Text fw={700} fz={18} lh={1.35}>
              {salon.name}
            </Text>
            <Box className={classes.headerAction}>
              {action === undefined ? (
                <Link className={classes.textButton} to={`/${slug}/visits`}>
                  {t('visits.title')}
                </Link>
              ) : (
                action
              )}
            </Box>
          </Group>
          {salon.address && (
            <Text size="sm" lh={1.35}>
              {salon.address}
            </Text>
          )}
          <Box style={{ display: 'flex', flexWrap: 'wrap', columnGap: 16 }}>
            {salon.phone && (
              <Anchor className={classes.link} size="sm" href={phoneLink(salon.phone)}>
                {formatPhone(salon.phone)}
              </Anchor>
            )}
            {salon.review_link && (
              <Anchor
                className={classes.link}
                size="sm"
                href={salon.review_link}
                target="_blank"
                rel="noopener noreferrer"
              >
                {t('header.reviews')}
              </Anchor>
            )}
          </Box>
        </Box>
      </Box>
    </header>
  )
}
