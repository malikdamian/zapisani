# ADR 003: Staff and station conflicts enforced in the database

Status: accepted (2026-12-04)

## Context
Stations/rooms are shared resources; double bookings must be impossible even with concurrent requests.

## Decision
Postgres EXCLUDE USING gist (btree_gist) constraints on BookingItem time ranges per staff member and per specific station, plus service-layer validation for working hours, time off and service assignment.

The constraints are partial (`WHERE is_active`): only scheduled, confirmed and completed items block a slot. Cancelled, no-show and deleted items free it.

## Consequences
- Requires the btree_gist extension; booking logic must pick a free station of the required type.
- A constraint can only use columns of its own table, so BookingItem keeps an `is_active` flag copied from the Booking status. It is updated in the same transaction as every status change.
