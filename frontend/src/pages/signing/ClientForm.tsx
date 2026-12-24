import { Alert, Button, Checkbox, List, Paper, Progress, TextInput, Title } from '@mantine/core'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { ClientContent, SignRequest, TextBlock } from '../../api/generated/model'
import { formatDayInText } from '../../lib/format'
import { lines } from '../services/forms/forms'
import {
  answersFrom,
  commonPart,
  type Entered,
  type FormSection,
  isMinor,
  isSigned,
  missingStatements,
  nothingEntered,
  type Previous,
  previousOf,
  sectionsOf,
  signRequest,
  type Statement,
  type Step,
  stepsOf,
} from './steps'
import { toPng } from './signature'
import { SignatureField } from './SignatureField'
import classes from './signing.module.css'

/** Two long labels side by side have to fit a phone. */
const SIDES = 'clamp(12px, 3vw, 28px)'

type Props = {
  content: ClientContent
  /** Shown in the header: which question it is. */
  onWhere: (where: string) => void
  onSign: (data: SignRequest) => void
  onNoGuardian: () => void
  sending: boolean
  /** Why the last attempt to send failed; everything entered stays. */
  problem: string | null
}

export function ClientForm({ content, onWhere, onSign, onNoGuardian, sending, problem }: Props) {
  const { t } = useTranslation()
  const [entered, setEntered] = useState<Entered>(nothingEntered)
  const [index, setIndex] = useState(0)
  const [error, setError] = useState<string | null>(null)
  // Statements are highlighted only after an attempt to go on.
  const [attempts, setAttempts] = useState(0)
  const checked = attempts > 0
  const main = useRef<HTMLDivElement>(null)

  const steps = stepsOf(content, entered)
  const step: Step = steps[Math.min(index, steps.length - 1)]
  const minor = isMinor(content, entered) === true
  const common = commonPart(content, minor)
  const previous = previousOf(content)
  const sections = sectionsOf(content)

  const where =
    step.name === 'question'
      ? t('signing.where.question', { number: step.number, of: step.of })
      : t(`signing.where.${step.name}`)
  useEffect(() => onWhere(where), [onWhere, where])
  useEffect(() => {
    if (!attempts) return
    // On a phone the highlighted statement can be far above the button.
    main.current?.querySelector('[data-missing]')?.scrollIntoView({ block: 'center' })
  }, [attempts])
  useEffect(() => {
    // A new step starts at its top, also for a screen reader.
    window.scrollTo(0, 0)
    main.current?.querySelector('h1')?.focus({ preventScroll: true })
  }, [index])

  const set = (change: Partial<Entered>) => {
    setEntered((now) => ({ ...now, ...change }))
    setError(null)
  }
  const go = (to: number) => {
    setIndex(to)
    setError(null)
    setAttempts(0)
  }
  const next = () => go(index + 1)
  const back = () => go(index - 1)
  const toggle = (key: string) =>
    set({
      ticked: entered.ticked.includes(key)
        ? entered.ticked.filter((other) => other !== key)
        : [...entered.ticked, key],
    })

  const complete = (statements: Statement[], message?: string): boolean => {
    const missing = missingStatements(statements, entered.ticked)
    if (!missing.length) return true
    setAttempts(attempts + 1)
    setError(
      message ??
        t('signing.errors.statements', {
          count: missing.length,
          first: missing[0].text,
        }),
    )
    return false
  }

  const begin = (change: Partial<Entered> = {}) => {
    if (!complete(common.health, t('signing.errors.health'))) return
    set(change)
    next()
  }

  const toQuestions = () => {
    if (!entered.guardianName.trim()) return setError(t('signing.errors.guardianName'))
    if (!entered.guardianRole) return setError(t('signing.errors.guardianRole'))
    if (complete(common.guardian)) next()
  }

  const toNextQuestion = (id: string) => {
    if (!entered.answers[id]) return setError(t('signing.errors.answer'))
    next()
  }

  const finish = () => {
    const statements = [...sections.flatMap((form) => form.statements), ...common.others]
    if (!complete(statements)) return
    if (!isSigned(entered.signature) || (minor && !isSigned(entered.guardianSignature)))
      return setError(t(minor ? 'signing.errors.signatures' : 'signing.errors.signature'))
    onSign(
      signRequest(
        content,
        entered,
        toPng(entered.signature),
        minor ? toPng(entered.guardianSignature) : '',
      ),
    )
  }

  const statementList = (statements: Statement[]) =>
    statements.map((block) => (
      <StatementRow
        key={block.key}
        text={block.text}
        checked={entered.ticked.includes(block.key)}
        missing={checked && block.required && !entered.ticked.includes(block.key)}
        onToggle={() => toggle(block.key)}
      />
    ))
  const message = (text: string | null) =>
    text && (
      <Alert
        color="red"
        role="alert"
        styles={{ message: { fontSize: 17, whiteSpace: 'pre-line' } }}
      >
        {text}
      </Alert>
    )
  const treatments = (
    <p>
      {t('signing.start.before')} <strong>{content.treatments.join(', ')}</strong>
    </p>
  )

  return (
    <main ref={main} className={classes.main}>
      {step.name === 'age' && (
        <>
          <Heading>{t('signing.start.hello', { name: content.first_name })}</Heading>
          {treatments}
          <Paper withBorder p="lg" radius="lg">
            <Title order={2} size="h4" mb="md">
              {t('signing.age.question')}
            </Title>
            <div className={classes.answers}>
              <Button variant="outline" onClick={() => (set({ adult: true }), next())}>
                {t('signing.answers.yes')}
              </Button>
              <Button variant="outline" onClick={() => (set({ adult: false }), next())}>
                {t('signing.answers.no')}
              </Button>
            </div>
          </Paper>
        </>
      )}

      {step.name === 'guardian' && (
        <>
          <Heading>{t('signing.guardian.title')}</Heading>
          <p>{t('signing.guardian.intro')}</p>
          {treatments}
          <Texts blocks={common.texts} />
          <TextInput
            label={t('signing.guardian.name')}
            value={entered.guardianName}
            onChange={(event) => set({ guardianName: event.currentTarget.value })}
            maxLength={200}
            autoComplete="off"
            size="lg"
            styles={{ input: { height: 60 } }}
          />
          <div className={classes.answers} role="group" aria-label={t('signing.guardian.role')}>
            {(['parent', 'legal_guardian'] as const).map((role) => (
              <Button
                key={role}
                variant={entered.guardianRole === role ? 'filled' : 'outline'}
                aria-pressed={entered.guardianRole === role}
                onClick={() => set({ guardianRole: role })}
              >
                {t(`signing.guardian.roles.${role}`)}
              </Button>
            ))}
          </div>
          <div>{statementList(common.guardian)}</div>
          {message(error ?? problem)}
          <Navigation onBack={index > 0 ? back : undefined}>
            <BigButton onClick={toQuestions}>{t('signing.next')}</BigButton>
          </Navigation>
          <Button variant="subtle" h={60} fz={17} loading={sending} onClick={onNoGuardian}>
            {t('signing.guardian.absent')}
          </Button>
        </>
      )}

      {step.name === 'start' && (
        <>
          <Heading>{t('signing.start.hello', { name: content.first_name })}</Heading>
          {!minor && (
            <>
              {treatments}
              <Texts blocks={common.texts} />
              <Paper withBorder radius="lg" px="sm" py={4}>
                {statementList(common.health)}
              </Paper>
            </>
          )}
          {previous && (
            <PreviousCard
              previous={previous}
              sections={sections}
              onSame={() =>
                begin({ answers: answersFrom(previous), unchanged: true, usePrevious: true })
              }
              onChange={() =>
                begin({
                  // Coming back to this step keeps what she has corrected since.
                  answers: { ...answersFrom(previous), ...entered.answers },
                  unchanged: false,
                  usePrevious: true,
                })
              }
            />
          )}
          {message(error)}
          {(!previous || index > 0) && (
            <Navigation onBack={index > 0 ? back : undefined}>
              {!previous && <BigButton onClick={() => begin()}>{t('signing.next')}</BigButton>}
            </Navigation>
          )}
        </>
      )}

      {step.name === 'question' && (
        <>
          <Progress
            value={(step.number / step.of) * 100}
            size="md"
            aria-label={t('signing.question.progress')}
          />
          <Heading>{step.question.text}</Heading>
          <div className={classes.answers} role="group" aria-label={step.question.text}>
            {(['yes', 'no', 'unknown'] as const).map((value) => {
              const given = entered.answers[step.question.id]
              return (
                <Button
                  key={value}
                  variant={given?.answer === value ? 'filled' : 'outline'}
                  aria-pressed={given?.answer === value}
                  onClick={() =>
                    set({
                      answers: {
                        ...entered.answers,
                        [step.question.id]: { answer: value, details: given?.details ?? '' },
                      },
                    })
                  }
                >
                  {t(`signing.answers.${value}`)}
                </Button>
              )
            })}
          </div>
          {step.question.details && entered.answers[step.question.id]?.answer === 'yes' && (
            <TextInput
              label={step.question.details}
              value={entered.answers[step.question.id].details}
              onChange={(event) =>
                set({
                  answers: {
                    ...entered.answers,
                    [step.question.id]: { answer: 'yes', details: event.currentTarget.value },
                  },
                })
              }
              maxLength={500}
              autoComplete="off"
              size="lg"
              styles={{ input: { height: 60 } }}
            />
          )}
          {message(error)}
          <div style={{ flex: 1 }} />
          <Navigation onBack={back}>
            <BigButton onClick={() => toNextQuestion(step.question.id)}>
              {t('signing.next')}
            </BigButton>
          </Navigation>
        </>
      )}

      {step.name === 'sign' && (
        <>
          <Heading>{t(minor ? 'signing.sign.titleTwo' : 'signing.sign.title')}</Heading>
          {sections.map((form) => (
            <Section key={form.version} form={form} named={sections.length > 1}>
              {statementList(form.statements)}
            </Section>
          ))}
          {common.others.length > 0 && <div>{statementList(common.others)}</div>}
          <SignatureField
            label={t('signing.sign.of', { name: content.first_name })}
            value={entered.signature}
            onChange={(change) => {
              setEntered((now) => ({ ...now, signature: change(now.signature) }))
              setError(null)
            }}
          />
          {minor && (
            <SignatureField
              label={t('signing.sign.of', { name: entered.guardianName.trim() })}
              value={entered.guardianSignature}
              onChange={(change) => {
                setEntered((now) => ({ ...now, guardianSignature: change(now.guardianSignature) }))
                setError(null)
              }}
            />
          )}
          <p>
            {t('signing.sign.hint', {
              count: sections.length,
              names: sections.map((form) => form.name).join(', '),
            })}
          </p>
          {message(error ?? problem)}
          <Navigation onBack={sending ? undefined : back}>
            <BigButton onClick={finish} loading={sending}>
              {t(
                problem
                  ? 'signing.sign.again'
                  : minor
                    ? 'signing.sign.submitTwo'
                    : 'signing.sign.submit',
              )}
            </BigButton>
          </Navigation>
        </>
      )}
    </main>
  )
}

function Heading({ children }: { children: ReactNode }) {
  return (
    <Title order={1} tabIndex={-1}>
      {children}
    </Title>
  )
}

function BigButton(props: { onClick: () => void; loading?: boolean; children: ReactNode }) {
  return <Button h={60} fz={18} radius="lg" px={SIDES} miw={140} {...props} />
}

function Navigation({ onBack, children }: { onBack?: () => void; children: ReactNode }) {
  const { t } = useTranslation()
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
      {onBack ? (
        <Button variant="default" h={60} fz={18} radius="lg" px={SIDES} onClick={onBack}>
          {t('signing.back')}
        </Button>
      ) : (
        <span />
      )}
      {children}
    </div>
  )
}

function Texts({ blocks }: { blocks: TextBlock[] }) {
  return blocks.map((block) => (
    <div key={block.id}>
      {block.title && <strong>{block.title}</strong>}
      <p style={{ fontSize: 16 }}>{block.text}</p>
    </div>
  ))
}

function StatementRow(props: {
  text: string
  checked: boolean
  missing: boolean
  onToggle: () => void
}) {
  return (
    <label className={classes.statement} data-missing={props.missing || undefined}>
      <Checkbox
        size="lg"
        checked={props.checked}
        onChange={props.onToggle}
        error={props.missing}
        aria-invalid={props.missing}
      />
      <span>{props.text}</span>
    </label>
  )
}

function Section(props: { form: FormSection; named: boolean; children: ReactNode }) {
  const { t } = useTranslation()
  const { content, name } = props.form
  return (
    <>
      {props.named && (
        <Title order={2} size="h3">
          {name}
        </Title>
      )}
      <Texts blocks={content.texts} />
      {(['before', 'after'] as const).map((when) => {
        const items = lines(content[when].text)
        return (
          items.length > 0 && (
            <Paper key={when} withBorder radius="lg" p="lg">
              <strong>{t(`forms.sections.${when}`)}</strong>
              <List mt={8} spacing={5} fz={16}>
                {items.map((item) => (
                  <List.Item key={item}>{item}</List.Item>
                ))}
              </List>
            </Paper>
          )
        )
      })}
      <div>{props.children}</div>
    </>
  )
}

function PreviousCard(props: {
  previous: Previous
  sections: FormSection[]
  onSame: () => void
  onChange: () => void
}) {
  const { t } = useTranslation()
  const [all, setAll] = useState(false)
  const { answers, signedOn } = props.previous
  const others = answers.filter((row) => row.answer !== 'no')
  const texts = new Map(
    props.sections.flatMap((form) => form.content.questions.map((row) => [row.id, row.text])),
  )
  const shown = all ? answers : others

  return (
    <Paper withBorder radius="lg" p="lg">
      <Title order={2} size="h4" mb="xs">
        {t('signing.previous.title', { day: formatDayInText(signedOn) })}
      </Title>
      <p>{t(others.length ? 'signing.previous.exceptions' : 'signing.previous.allNo')}</p>
      {shown.map((row) => (
        <div
          key={row.question}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            gap: 24,
            padding: '9px 0',
            borderBottom: '1px solid var(--mantine-color-gray-2)',
            fontSize: 16,
          }}
        >
          <span>{texts.get(row.question)}</span>
          <strong style={{ textAlign: 'right' }}>
            {t(`signing.answers.${row.answer}`)}
            {row.details && `: ${row.details}`}
          </strong>
        </div>
      ))}
      {others.length < answers.length && (
        <Button
          variant="transparent"
          h={60}
          px={0}
          fz={17}
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {t(all ? 'signing.previous.hide' : 'signing.previous.show')}
        </Button>
      )}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, marginTop: 14 }}>
        <Button h={60} fz={18} radius="lg" flex="1 1 240px" onClick={props.onSame}>
          {t('signing.previous.same')}
        </Button>
        <Button
          variant="outline"
          h={60}
          fz={18}
          radius="lg"
          flex="1 1 240px"
          onClick={props.onChange}
        >
          {t('signing.previous.change')}
        </Button>
      </div>
    </Paper>
  )
}
