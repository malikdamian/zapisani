# ADR 011: Messages go through an outbox

Status: accepted (2026-12-16)

## Context
Step 5 sends SMS and e-mails about visits: reminders, after-visit messages, moved and cancelled
visits, manual messages. A client must never get the same reminder twice, a message must not go
out for a visit that was cancelled a minute ago, and a provider that is down for an hour must not
lose messages. The salon also wants to see what was sent and why something was not.

Options:
1. Send from the request (or a Celery task started from it) when something happens, and
   schedule reminders as Celery tasks with an ETA.
2. Write every message as a `Message` row first (the outbox) and let one periodic task send the
   rows that are due.

## Decision
Use an outbox. `Message` is both the queue and the log:

- Changes to visits create or cancel `Message` rows in the same database transaction as the change,
  so a rolled-back change leaves no message behind. Reminders and after-visit messages are created
  by a beat task when they become due, from the visit as it is then.
- Celery beat runs every 5 minutes: create due reminders and after-visit messages, then send rows
  whose `due_at` has passed, in small batches picked with `select_for_update(skip_locked=True)`, so
  two workers never take the same row.
- Right before sending, the row is checked again (visit still active, consent, contact); a row that
  fails the check becomes skipped with the reason.
- A partial unique index on (booking, kind, channel) for automatic kinds, excluding cancelled rows,
  makes a second reminder for the same visit impossible.
- Provider errors retry 3 times with backoff; permanent errors (wrong number, rejected sender) end
  as failed. SMSAPI delivery reports update the row by `idx` (the message id).

## Consequences
- No Celery ETA tasks to revoke when a visit moves: the beat task reads the current visit.
- A message can go out up to 5 minutes after it is due; for reminders and thank-you messages this
  does not matter. The moved-visit message waits 2 minutes on purpose, so "Cofnij" sends nothing.
- The log screen reads the same table, so what the salon sees is what was sent.
- Beat must run in production (it already does for recurring expenses).
