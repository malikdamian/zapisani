# Decisions (as of 2026-12-05)

## Product
- Working name: **Zapisani** (may change; do not hard-code it in models or the database).
- Start: one salon, about 5 staff; target: multi-tenant SaaS subscription (multi-tenancy from the start).
- Phases: Stage 0 Finance → salon MVP (used by staff) → Phase 2 (online booking via link, consent signing
  on a tablet, SMS campaigns, full vouchers) → Phase 3 (SaaS, online payments/deposits, iOS).

## Stage 0 – Finance module (in use by end of January 2027)
- Access: owner and manager only.
- Expense categories and subcategories (editable). Expense entry: date, gross amount (optional net and VAT),
  category, supplier, payment method, description, attachment (invoice photo/PDF), author.
- Recurring expenses (e.g. monthly rent) create an entry to confirm.
- Revenue entered manually at first; later calculated from appointments.
- Dashboard: revenue, expenses, profit ("what's left"), monthly chart, breakdown by category, year-over-year.
- Monthly budgets per category with an alert when exceeded.
- Import from the salon's current Excel file (column mapping, remembered), export to XLSX/CSV.
- Models: ExpenseCategory, Expense, RecurringExpense, Revenue, Budget (all tenant-scoped).

## Salon domain (MVP)
- Entities: Tenant, User, StaffMember (optional 1:1 with User), Client, ServiceCategory, Service, StaffService,
  ResourceType (a pool, e.g. 3× manicure station, 2× pedicure station, 1× treatment room), Resource,
  WorkingHours, TimeOff, Booking + BookingItem (a visit with several services), PayRule, Voucher,
  MessageTemplate, MessageLog.
- Stations/rooms are a resource separate from staff. Example: one treatment room is shared by a
  cosmetologist and two laser technicians; while lip augmentation is in progress, laser hair removal
  cannot start, and vice versa.
- Conflict rules when saving a booking:
  1. A staff member cannot overlap themselves (Postgres EXCLUDE USING gist on a tstzrange).
  2. A specific station cannot be double-booked (EXCLUDE); the system picks a free station of the required type.
  Rules 1–2 are checked per BookingItem and only for active items (scheduled, confirmed, completed);
  cancelled, no-show and deleted items free the slot (see ADR 003).
  3. Must fall within working hours and not on approved time off.
  4. The staff member must be assigned to the service.
  5. Owner/manager can knowingly override rules 3–4 (recorded in history).
- Multi-service visit: one Booking with several sequential BookingItems, each with its own time, staff member,
  station and commission; one SMS reminder and one checkout for the client.

## Appointment statuses
| Status | Allowed transitions | Counts toward revenue/commission |
| --- | --- | --- |
| scheduled | confirmed, completed, cancelled_client, cancelled_salon, no_show, deleted | no |
| confirmed | completed, cancelled_client, cancelled_salon, no_show, deleted | no |
| completed | correction by owner/manager only | yes |
| cancelled_client / cancelled_salon | scheduled (restore), deleted | no |
| no_show | completed, scheduled (correction by owner/manager only) | no |
| deleted | – (hidden) | no |

- A reason is required when a booking is cancelled.
- `deleted` is only for bookings created by mistake; only the owner can set it. It is a soft delete,
  kept in history. A completed booking cannot be deleted.
- `no_show` raises the no-show counter on the client card; a correction lowers it again.

## Pay
- Fixed monthly gross salary and/or percentage commission; both can be combined.
- Commission is calculated from the GROSS price paid for each completed service, after discount.
  Example: 2,000 PLN + 30% × 100 services × 200 PLN = 8,000 PLN gross.
- Default percentage per staff member, overridable per service (StaffService). Rate history with effective dates.
- Service paid with a voucher: commission YES (on the service value). Free service: commission NO by default
  (salon setting).

## Vouchers
- Code, monetary value or a specific service, expiry date, balance, buyer.
- Revenue is recognised on the day of sale; redemption reduces the balance and does not double-count revenue.
  Partial payment with a voucher is allowed.

## Work schedule and permissions
- Staff edit their own schedule; owner and manager edit everyone's.
- The owner decides who may edit on their own, can require approval of changes, and can lock a month's
  schedule after publishing it.

## Clients – import from the previous system (CSV)
Columns: first_name*, last_name, phone* (duplicate key, +48… format), email, date_of_birth, note,
sms_consent, marketing_consent, created_at. Optional second file with visit history:
date, time, client_phone, service, staff, amount, status. Import uses column mapping.

## SMS / e-mail
- SMSAPI (0.11–0.17 PLN per SMS); templates without Polish diacritics (160 characters). Provider behind an interface.
- Reminder 24 h before the visit; post-visit message (e.g. Google review link); promotions only with marketing consent.
- E-mail: Brevo (free tier, 300/day).

## Main calendar view
- Variant A chosen: staff in columns (day view), built with react-big-calendar resources.
- Variant B (timeline with rows for staff and stations) rejected: react-big-calendar has no resource timeline.
