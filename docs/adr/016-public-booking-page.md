# ADR 016: The public booking page is a separate door to the same rules

Status: proposed (2026-12-25)

## Context
Clients should book by themselves from a link, without a login to the staff app. The rules against
double booking, the free-time search and the message queue already exist, but all of them expect a
logged-in member of the salon: the tenant comes from the membership (ADR 002), `create_visit()`
checks the member's permissions, and error texts name people and their busy hours. A visit booked
online and one booked at the desk must never take the same time.

Options:
1. A separate service with its own database that synchronises with the app.
2. Public endpoints in the staff API that leave out some fields for anonymous users.
3. A separate Django app and a separate frontend entry in this repository, which call the same
   booking rules and use the same database.

## Decision
Option 3.
- Django app `online` with its own URLs under `/api/public/<salon>/`, its own serializers and
  throttles. It ignores staff logins and finds the tenant by `Tenant.slug`. An unknown salon, an
  inactive one and one with online booking switched off give the same 404.
- The page has its own host, e.g. `umow.<domain>/<salon>`, and staff stay on `app.<domain>`. Cookies
  belong to one host each, so the public page never receives a staff session.
- The frontend is a second entry of the existing Vite project with its own generated client. The
  staff app is not in its bundle.
- The rules are shared. The part of `create_visit()` and `change_status()` that checks the member's
  permissions is separated from the part that plans and writes the visit. The public path calls only
  the second part and can never accept a warning (conflict rules 3 and 4).
- Free times come from one calculation for staff, the waitlist and the public page. One part loads a
  date range for several people, the other calculates in memory.
- A time is not held while the client types. The EXCLUDE constraints (ADR 003) refuse the second
  booking; the page then says that the hour was taken, keeps what was typed and shows other hours.
- The page never reads a price or a length from the browser.

## Consequences
- Nothing more to deploy: the same server, database and release serve both hosts.
- An overload of the public page also slows the staff app, so throttles are part of the first
  version. The page can be switched off per salon.
- A field added to a staff serializer cannot reach the public page by accident.
- Without a hold, two clients who type at the same time compete, and the slower one has to choose
  again. Online payments would need a short hold; that is decided then.
- The page has to stay closed while clients can still book in another system, because the two
  calendars do not know about each other.
