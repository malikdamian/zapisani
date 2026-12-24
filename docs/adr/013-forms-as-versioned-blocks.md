# ADR 013: Forms are versioned lists of blocks, signed forms are frozen copies

Status: proposed (2026-12-24)

## Context
The salon edits its consent forms and the fields of its treatment records itself, without a
developer. A text can change at any time, but a form signed last year must show exactly what the
client read and answered then. The texts of the salon are not known yet, so nothing about their
content may be in the code.

Options:
1. A table for every part: questions, statements, advice, fields, answers. Every new kind of block
   needs a migration, and showing an old form needs the old state of many rows.
2. A template as one JSON list of blocks per version, and a signed form that only points to its
   version.
3. As 2, but the signed form also keeps its own copy of everything the client saw.

## Decision
Option 3.
- `FormTemplate` has a kind (`common`, `consent`, `record`), a name and its services.
  `FormVersion` holds `blocks`, a JSON list checked on every save. A draft has no number;
  publishing gives it the next one, and a published version cannot be changed.
- Every block has a `type` and an `id`:

  | Type | Fields |
  | --- | --- |
  | `text` | `text`, optional `title` |
  | `question` | `text`, optional `details` (asked after "yes"), `flag`: `yes`, `no` or `null` |
  | `advice` | `when`: `before` or `after`, `items` |
  | `statement` | `text`, `required`, `signer`: `client` or `guardian` |
  | `field` | `label`, `value`: `number`, `text` or `choice`, `unit`, `choices`, `required`, `match` |

- The `id` is unique in a template and stays the same in the next version. The same `id` in two
  templates means the same question, so a client with two services answers it once.
- Two identifiers have a fixed meaning: `health_data` and `guardian_health_data`, the consents to
  store health information. The common part cannot be published without both, and both are required.
- Going back to the content in use drops the draft, so a draft always differs from it.
- `match` marks the one field that tells records of the same template apart, e.g. the body area
  for laser. The previous record with the same value is shown first.
- A signed form (`SignedForm`) stores the texts with the placeholders filled in, the answers, the
  ticks and the flags as one JSON document with its SHA-256. A treatment record stores the labels
  and units next to the values.
- A database trigger refuses changes to the frozen columns of a signed form. Voiding, the decision,
  sealing and removing a client's data are the only changes allowed.

## Consequences
- A new kind of block is a change of the validation and of the screens, not of the tables.
- An old form reads the same after any change of the template, the service's name or the salon's
  address.
- The database does not know what is inside the blocks, so a report such as "how many clients take
  medicines" would need its own code. None is planned: it is health data.
- Removing a client's data has to get past the trigger. It does so in one named place, which is
  tested.
