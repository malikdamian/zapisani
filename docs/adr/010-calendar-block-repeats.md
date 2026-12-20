# ADR 010: Calendar block repeats are rules computed on read

Status: accepted (2026-12-16)

## Context
Step 3b adds internal calendar blocks: a team meeting, a break, a training. Many of them repeat:
the team meeting on the last Monday of the month, a daily break, a weekly training. Today the
salon fakes them in Beautymanago with price list entries. Editing or deleting a repeating block
asks "Tylko ten", "Ten i następne" or "Wszystkie", and one occurrence can be moved by drag and
drop. A block may have no end date.

Options:
1. Store every occurrence as its own row, created ahead for some months by a periodic task.
2. Store the repeat as a rule with a list of exceptions, and compute the occurrences when a date
   range is read.

## Decision
Store a rule and compute on read.

- `CalendarBlock` keeps the first start and end (or `all_day` with a date) and a repeat rule as
  RFC 5545 `RRULE` text. Only a subset is accepted: `DAILY`, `WEEKLY` with `BYDAY`, `MONTHLY`
  with `BYMONTHDAY` or `BYDAY` with a position (`-1MO` is the last Monday), and `UNTIL`. The API
  validates the rule against this subset.
- `CalendarBlockException` keeps the original start of one occurrence and either
  `cancelled=True` or a new start and end. "Tylko ten" writes an exception, "Ten i następne" ends
  the old rule with `UNTIL` and creates a new block, "Wszystkie" changes the block itself.
- Occurrences are computed for the asked range (at most 42 days, as the calendar API) with
  `python-dateutil` `rrule`, in the salon time zone, so a meeting at 9:00 stays at 9:00 over a
  daylight-saving change. `python-dateutil` becomes a direct dependency.
- `whole_team=True` means everyone, also people added later, so it is not a stored list.

## Consequences
- A block without an end needs no periodic task and no rows for years ahead; changing "all"
  is one update.
- Every read of the calendar, `check/` and `free-slots/` expands the rules of the range. With a
  few blocks per salon and at most 42 days this is cheap; the rules are read in one query.
- Blocks are not a database constraint (unlike rules 1–2 for visits, ADR 003): they give the
  warning `blocked`, which `override_booking_rules` can accept.
- `changed_since` covers blocks by their own change time, so a changed rule refreshes every
  open calendar (ADR 008).
- If a later feature needs SQL over single occurrences (for example reports of meeting hours),
  occurrences can be stored as a cache built from the rules; the rules stay the source of truth.
