# ADR 007: Work schedule stored as dated shifts

Status: accepted (2026-12-11)

## Context
The salon plans its schedule a month at a time and changes it often; hardly any week repeats
exactly. The calendar (conflict rule 3 in DECISIONS.md) must answer "does this person work at
14:00 on 12 January?", and the schedule grid must show hour totals per person and month.

Two common models:
1. A weekly template per person ("Mon 9–17, Tue 12–20 …") plus exceptions for single dates.
2. Concrete shifts: one row per person and date with start and end times.

## Decision
Store concrete shifts: `WorkShift(tenant, staff_member, date, start_time, end_time)`, one row per
shift (a split day has two rows). Weekly patterns exist only as helpers in the UI and API
("copy week to the rest of the month", "copy previous month") that create rows. Times are local
salon times (Europe/Warsaw) on a date, not UTC instants, so daylight-saving changes do not move
a shift.

Opening hours (`OpeningHours` per weekday) and closed days (`ClosedDay`) limit the shifts.
Approved `TimeOff` is checked next to shifts and never deletes them.

## Consequences
- Answering "is she working" and summing hours are simple queries on one table.
- What was planned for a past month stays as it was, even if habits change later.
- Planning needs bulk operations (copy week, set hours for several cells); the API takes a list of
  changes for one month in one request and validates them together.
- About 5 people × 26 working days ≈ 130 rows a month per salon: no performance concern.
- A recurring pattern ("every Monday 9–17 until further notice") is not stored; if salons ask for
  it, it can be added as a template that generates shifts, without changing this model.
