# ADR 008: Calendar refresh by polling

Status: accepted (2026-12-11)

## Context
About five devices use the calendar at the same time: the reception computer, a tablet and the
staff's phones. A visit booked on one device must appear on the others without reloading the
page (W72). Two people may also try to book the same slot or edit the same visit at once.

Options:
1. Push over WebSockets (Django Channels with Redis), sending changes to open calendars.
2. Polling: the open calendar asks the API for changes every few seconds.

## Decision
Poll. The open day or week refetches every 15 seconds and when the browser tab gets focus
(React Query `refetchInterval` and `refetchOnWindowFocus`). The bookings API takes a date range
and `changed_since`; when nothing changed it returns an empty list, so a poll is one cheap query.

Correctness does not depend on the refresh:
- Double booking is prevented by the EXCLUDE constraints (ADR 003). The second save gets a clear
  error naming the busy person or station, and the calendar refetches.
- Every booking has a `version`. An edit sends the version it started from; if the booking has
  changed meanwhile, the API answers 409 with the current booking.

## Consequences
- No ASGI server, Channels or extra Redis channel layer; the deployment stays as it is.
- A change can take up to 15 seconds to show on another device. With one salon and about five
  devices this is acceptable (about 20 requests a minute in total).
- If the delay ever matters (online booking in Phase 2, many salons in Phase 3), WebSockets or
  server-sent events can be added on top: the `changed_since` API stays the source of truth.
