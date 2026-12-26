import { ActionIcon, Box, Button, Divider, Group, Text, Title } from '@mantine/core'
import { IconChevronLeft } from '@tabler/icons-react'
import { type ReactNode, useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router'

import classes from '../page.module.css'
import { type Step, useGoTo, useSalon, useStepLink } from '../salon'
import { useSummary } from '../summary'
import { SalonHeader } from './SalonHeader'

type Props = {
  title: string
  icon?: ReactNode
  /** Without it the page starts with the salon's own header. */
  back?: { step: Step; label: string }
  /** In the corner of the salon's header, instead of the link to "Twoje wizyty". */
  action?: ReactNode
  /** Goes to a step, or sends the form with this id. */
  next?: {
    label: string
    disabled?: boolean
    isLoading?: boolean
  } & ({ step: Step } | { form: string })
  /** The hour in the address is not free (any more). */
  hideTime?: boolean
  children: ReactNode
}

/** One step of the booking: the header, the content and the summary with the button that goes on,
 * at the bottom on a phone and on the right on a wide screen. */
export function StepPage({ title, icon, back, action, next, hideTime = false, children }: Props) {
  const { t } = useTranslation()
  const { salon } = useSalon()
  const link = useStepLink()
  const goTo = useGoTo()
  const summary = useSummary()
  const hasServices = summary.services.length > 0
  const when = hideTime ? null : summary.when
  const heading = useRef<HTMLHeadingElement>(null)
  // "default" is the entry the page was opened with.
  const isFirstPage = useLocation().key === 'default'
  useEffect(() => {
    // A screen reader hears that the step has changed.
    if (!isFirstPage) heading.current?.focus({ preventScroll: true })
    // Only when the step opens; a choice inside it must not move the focus.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const button = next && (
    <Button
      size="md"
      mih={52}
      radius={14}
      className={classes.next}
      disabled={next.disabled || !hasServices}
      loading={next.isLoading}
      {...('form' in next
        ? { type: 'submit' as const, form: next.form }
        : { onClick: () => goTo(next.step) })}
    >
      {next.label}
    </Button>
  )

  return (
    <Box className={classes.page}>
      {back ? (
        <header className={classes.stepHeader}>
          <Box className={classes.headerRow} px={20} py={8} style={{ gap: 4 }}>
            <ActionIcon
              component={Link}
              to={link(back.step)}
              variant="transparent"
              color="black"
              size={44}
              ml={-12}
              aria-label={t('back')}
            >
              <IconChevronLeft size={24} />
            </ActionIcon>
            <Text fw={700} style={{ flex: 1 }}>
              {salon.name}
            </Text>
            <Text size="sm" c="dimmed">
              {back.label}
            </Text>
          </Box>
        </header>
      ) : (
        <SalonHeader action={action} />
      )}
      <Box className={classes.columns}>
        <main className={classes.main}>
          <Box className={classes.content}>
            {icon}
            <Title order={1} fz={26} lh={1.2} ref={heading} tabIndex={-1} className={classes.title}>
              {title}
            </Title>
            {children}
          </Box>
        </main>
        {(next || hasServices) && (
          <aside className={classes.aside} aria-label={t('summary.title')}>
            <Box className={classes.summary}>
              <Text fw={700} fz={20}>
                {t('summary.title')}
              </Text>
              {hasServices ? (
                <>
                  <Text>{summary.names}</Text>
                  <Text>{summary.person}</Text>
                  {when && (
                    <Text fw={700} fz={18}>
                      {when}
                    </Text>
                  )}
                  <Divider color="var(--line)" />
                  <Group justify="space-between">
                    <Text>{summary.length}</Text>
                    <Text fw={700}>{summary.total}</Text>
                  </Group>
                </>
              ) : (
                <Text c="dimmed">{t('summary.empty')}</Text>
              )}
              <Box style={{ display: 'flex' }}>{button}</Box>
              <Text size="sm" c="dimmed">
                {t('summary.payment')}
              </Text>
            </Box>
          </aside>
        )}
      </Box>
      {hasServices && next && (
        <footer className={classes.bar}>
          {'step' in next && (
            <Box style={{ flex: 1, minWidth: 0 }}>
              <Text fw={700} fz={15} lh={1.35}>
                {when ? summary.whenShort : summary.total}
              </Text>
              <Text fz={15} lh={1.35} c="dimmed">
                {when ? summary.person : summary.length}
              </Text>
            </Box>
          )}
          {button}
        </footer>
      )}
    </Box>
  )
}
