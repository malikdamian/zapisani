import { Box, Text, Title, UnstyledButton } from '@mantine/core'
import { IconCheck, IconMinus, IconPlus } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { formatLongDuration, formatPrice } from '../../src/lib/format'
import type { OnlineService } from '../api/generated/model'
import { chosenServices, MAX_SERVICES, peopleFor, toggleService } from '../choice'
import { Message } from '../components/Message'
import { StepPage } from '../components/StepPage'
import classes from '../page.module.css'
import { useChoice, useSalon } from '../salon'

export function ServicesStep() {
  const { t } = useTranslation()
  const { salon } = useSalon()
  const [choice, change] = useChoice()
  const [category, setCategory] = useState<number | null>(null)
  const chosen = chosenServices(salon, choice)

  if (salon.categories.length === 0) {
    return (
      <StepPage title={t('services.title')}>
        <Message
          title={t('services.emptyTitle')}
          text={[t('services.empty'), salon.phone].filter(Boolean).join(' ')}
        />
      </StepPage>
    )
  }

  const problem = (service: OnlineService): string | null => {
    if (choice.services.includes(service.id)) return null
    if (peopleFor(salon, [...chosen, service]).length === 0) return t('services.otherPerson')
    if (chosen.length >= MAX_SERVICES) return t('services.tooMany', { count: MAX_SERVICES })
    return null
  }
  const shown = salon.categories.filter(({ id }) => category === null || id === category)

  return (
    <StepPage title={t('services.title')} next={{ step: 'time', label: t('services.next') }}>
      {salon.welcome_text && (
        <Text c="dimmed" style={{ whiteSpace: 'pre-line' }}>
          {salon.welcome_text}
        </Text>
      )}
      {salon.categories.length > 1 && (
        <Box className={classes.categories} role="group" aria-label={t('services.categories')}>
          {[{ id: null, name: t('services.all') }, ...salon.categories].map(({ id, name }) => (
            <UnstyledButton
              key={id}
              className={classes.category}
              aria-pressed={category === id}
              onClick={() => setCategory(id)}
            >
              {name}
            </UnstyledButton>
          ))}
        </Box>
      )}
      {shown.map(({ id, name, services }) => (
        <section key={id} aria-labelledby={`category-${id}`}>
          <Title order={2} fz={15} c="dimmed" id={`category-${id}`}>
            {name}
          </Title>
          {services.map((service) => {
            const isChosen = choice.services.includes(service.id)
            const why = problem(service)
            const Icon = isChosen ? IconCheck : why ? IconMinus : IconPlus
            return (
              <UnstyledButton
                key={service.id}
                className={classes.service}
                aria-pressed={isChosen}
                disabled={why !== null}
                onClick={() => change(toggleService(choice, service.id))}
              >
                <Box style={{ flex: 1, minWidth: 0 }}>
                  <Text fw={600}>{service.name}</Text>
                  <Text size="sm" c="dimmed">
                    {why ?? formatLongDuration(service.duration_minutes)}
                  </Text>
                </Box>
                <Text fw={600} style={{ whiteSpace: 'nowrap' }}>
                  {formatPrice(service.price, service.price_max)}
                </Text>
                <Box className={classes.mark} aria-hidden>
                  <Icon size={16} />
                </Box>
              </UnstyledButton>
            )
          })}
        </section>
      ))}
    </StepPage>
  )
}
