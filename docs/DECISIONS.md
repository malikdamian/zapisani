# Decisions (as of 2026-12-25)

## Product
- Working name: **Zapisani** (may change; do not hard-code it in models or the database).
- Start: one salon, about 5 staff; target: multi-tenant SaaS subscription (multi-tenancy from the start).
- Phases:
  1. **Stage 0** – foundation + Finance module.
  2. **Salon MVP** – used by staff, built in steps: (1) services, stations and team; (2) clients;
     (3) calendar; (4) checkout and pay; (5) SMS and e-mail; (6) waitlist, brought forward from
     Phase 2 because it replaces a paper notebook; (7) SMS campaigns, also brought forward;
     (8) karnety (prepaid series), as Beautymanago has them; (9) time for the next visit;
     (10) consent forms and treatment records, brought forward because they replace BeautyCheck;
     (11) care messages and service add-ons, the add-ons brought forward from Phase 2;
     (12) online booking, the first part of Phase 2.
     The switch-over from Beautymanago runs alongside.
  3. **Phase 2** – full vouchers, import of visit history (online booking is step 12).
  4. **Phase 3** – SaaS, online payments/deposits, iOS.
- Later (phase not set): monthly budgets per expense category with an alert when exceeded.
- On touch screens controls are at least 44 px high and field text is 16 px, set once in
  `frontend/src/touch.css`; with a mouse the app stays dense. A text that works as a button and is
  not a Mantine button gets `data-touch`. Secondary text has a contrast of at least 4.5:1. The end
  of a long form (`StickyFooter`) stays in sight, also above the phone's keyboard. Notifications
  show at the bottom, away from the visit panel's header (UXR-6).
- The side menu has icons and groups (UX-2): daily (Kalendarz, Klienci, Kasa, Vouchery), salon
  (Usługi, Pracownicy i grafik, SMS i e-mail), money (Finanse, Wynagrodzenia, Raporty) and
  Ustawienia at the bottom. Permissions decide what shows; an empty group has no heading. Kasa is
  a page of its own with `cash_desk`, not a tab of Finanse (UXR-5); Finanse needs `view_finance`. Stanowiska is a tab of Usługi. Folded, the menu is a rail of icons with tooltips.
  A module not built yet is greyed out with "wkrótce" and cannot be opened. The start page
  is the calendar once it is built; until then the first built module the person may open
  (Finanse for the owner).
- Ustawienia has sections with their own addresses (UX-6): Godziny i dni wolne, Kalendarz (block
  kinds, time off), Rozliczenia i vouchery, Stawki płacowe, Zespół and Import; a list on the left,
  a select on a phone. Leaving unsaved opening hours asks first; the other settings save at once.
- Colour and bold text show where someone has to act (UX-5): a missing price in Do rozliczenia is
  red only on a ticked visit, client tags are a pale tint of their colour, and a past visit that
  was never closed is "Nierozliczona" on the client card. A report without data links to the last
  month that has some.

## Stage 0 – Finance module
- Target: in use by end of January 2027 (soft target).
- Access: owner and manager; the front desk only to Kasa (see below).
- One period for the whole module, chosen next to the "Finanse" title and kept in the page
  address when another tab opens. Podsumowanie shows a month, a year or a range, and Koszty a
  year or a range opened from the dashboard. Przychody and Koszty pracowników show one month of
  it: the current one while the period lasts, otherwise its last.
- Expense groups and categories (editable, archived instead of deleted). Every business starts with
  the set from the salon's Excel sheet; the "Pracownicy" group is filled from staff costs.
- Expense entry: date, gross amount, category, supplier, payment method (cash, card, transfer,
  BLIK), description, attachments, author. Optional VAT: with 23% or 8% the net amount is
  calculated from the gross amount (VAT is a percentage of the net: 100 zł at 23% = 81.30 net +
  18.70 VAT) and can be corrected; with another rate it is typed in.
- An archived expense counts as deleted: it is left out of lists and totals by default.
- Supplier is free text; the form suggests earlier suppliers and fills in the category, payment
  method and VAT rate of their last expense. The supplier comes right after the amount, so this
  happens before the rest is chosen.
- A new expense starts with the VAT rate of the last expense added by hand, and the five
  categories used most recently are listed first. Expenses from recurring entries do not count
  here. "Dodaj i następny" saves and keeps the form open with the same date, supplier, category,
  VAT rate and payment method, for several receipts in a row.
- Attachments: PDF, JPEG, PNG or WebP up to 10 MB each, stored privately (ADR 006).
- Recurring expenses (e.g. rent): name, category, gross amount, VAT (none, 23% or 8%), supplier,
  payment method, frequency (monthly, quarterly, yearly), first payment date and optional end
  date. The payment day comes from the first payment date; days 29 to 31 fall on the last day of
  shorter months. Archived instead of deleted.
- Each due date brings an entry to confirm. It becomes an expense only when confirmed (as it is,
  or with another amount or date), so it never counts in lists or totals before; it can also be
  skipped. A Celery beat task checks every hour and catches up dates missed while the app was
  down; a changed schedule never adds a second entry to a month that has one. Confirmed expenses
  keep their values when the recurring expense changes.
- A new recurring expense whose first payment date is in an earlier month asks what to do with
  the payments before the current month: skip them (the default, as they were usually paid and
  entered already) or add them to confirm. Skipped ones are saved as skipped entries, so no later
  check adds them again. The current month always waits for confirmation.
- Entries to confirm are grouped by month, with the days each is late. "Zatwierdź wszystkie"
  confirms every entry shown at once: all of them or none.
- Staff costs: one entry per person and month with five amounts: base pay, commission, ZUS, tax,
  other (see [Pay](#pay)). Each is money that leaves the salon: pay and commission as paid to the
  person, ZUS as paid to ZUS, tax as paid to the tax office; the total is their sum. The
  "Pracownicy" group of the dashboard and the export is always counted from these entries, never
  from expenses, so nobody is missed. Reading needs `view_finance` and `view_all_earnings`
  (amounts show pay); changes also `manage_finance`. "Skopiuj poprzedni miesiąc" fills in only
  active people without an entry and never overwrites one. Payroll will fill in the amounts
  later; typing them in stays possible.
- People who work in the salon (`StaffMember`, `staff` app) are not accounts (`Membership`): a person
  may work without an account; an account can be linked to one person. Managed with `manage_staff`
  in Pracownicy i grafik > Osoby; deactivated, never deleted. A new employee is added there, in
  one form: "Zaproś do aplikacji" (e-mail and role) creates the account, links it and sends the
  invitation; the e-mail of an account already in the business links that account instead of
  inviting twice. Ustawienia > Zespół stays for roles, permissions and accounts without a person
  (e.g. the accountant).
- Revenue entered manually at first; from step 4 checkout writes it (ADR 009): closing a visit
  or a front-desk sale creates linked, read-only revenue entries. Manual entries stay for the
  months before and for income outside the till (e.g. trainings). An entry: source, gross amount (no VAT; VAT comes with checkout, where each
  service has its rate), one day or a whole month (saved on its first day), optional payment
  method and note, author. Archived instead of deleted. The opening months from the Excel sheet
  are entered as whole-month entries; there is no import. Przychody shows the month's totals per
  source and per payment method (cash, card, transfer, BLIK, not given).
- Revenue sources are a simple list (no groups), ordered, renamed and archived like expense
  categories. Every business starts with Zabiegi, Szkolenia and Sprzedaż kosmetyków. A source
  can record the purchase cost (on for product sales), so the margin is shown. The purchase cost
  is information only and never counts as an expense: the purchase itself is entered as an
  expense when the salon pays for it.
- Kasa (its own menu entry) replaces the salon's paper notebook. Usually one account ("Recepcja") is
  logged in on the salon laptop, so each entry says which person received or paid the money
  ("Kto przyjął", "Kto zapłacił") instead of relying on who is logged in. It needs `cash_desk`
  (on by default for owner, manager and reception, off for staff: employees on their own phones
  see no Finance at all). A person with only `cash_desk` sees just this tab and just today.
- Kasa lists the day's payments (revenue entries of that day, any payment method) and the
  expenses paid from the cash box, with totals per payment method and the change of cash in the
  box (cash payments minus cash box expenses). A payment is a normal revenue entry and a cash box
  expense a normal cash expense, so both count in Przychody, Koszty and the dashboard. Expenses
  there use only categories marked "dostępna w kasie" (the everyday ones by default); money paid
  from one's own pocket is noted in the description and paid back from the box. The front desk
  changes and removes (archives) only today's entries; people with `manage_finance` any day's.
  Kasa has its own API, so `cash_desk` never opens the Finance lists, totals or staff costs.
  After the salon MVP, payments for visits will come from checkout.
- Closing the day ("Zamknij dzień" in Kasa): the front desk counts the cash box and says how much
  stays for the next day; the rest is taken out. The opening cash of a day is what the last close
  left plus the cash change of the days after it that nobody closed; before the first close it is
  unknown and typed in at that close. Kasa shows the opening cash as its first figure, and each
  cash payment with the cash received and the change, where it was typed (FIX-7), also in the
  visit panel. Expected cash = opening cash + the day's cash payments −
  its cash box expenses; difference = counted − expected; taken out = counted − left. The close
  keeps these amounts as they were. A closed day cannot be changed in Kasa, also by the owner;
  someone with `manage_finance` reopens it (the close is archived, never deleted), fixes it and
  closes it again. The first closed day keeps its opening cash then, and it can be corrected
  (TEST-6). The regular Przychody and Koszty forms are not locked. People with
  `view_finance` see the month's closes under the day in Kasa. The window says how many of the
  day's visits are not checked out, with a link to them, and how many are still to come. It counts
  the whole team's visits, warns and does not block (UXR-5).
- Dashboard (Finanse > Podsumowanie, the first tab): revenue, expenses, profit ("what's left") and
  margin (profit as a percentage of revenue); a monthly chart from the first to the last month
  with entries; expenses by group and category (the "Pracownicy" group by person) and revenue by
  source, the largest first. Periods are whole months (a month, a year or a range of up to 36
  months), because whole-month revenue and staff costs cannot be split into days. Only what the
  lists show counts: archived entries do not, and recurring expenses only once confirmed. Without
  `view_all_earnings` staff costs are left out of every amount (their totals show pay), and the
  screen says so.
  - Comparison: one month with the month before (a new salon has no data from a year earlier),
    a year or a range with the same months a year earlier. Without data to compare with, the
    tiles show no change and one line says so.
  - A period in progress counts up to today and is compared up to the same day ("1–10
    listopada"). Early in a month its pay and other whole-month costs are already in while most
    revenue is not, so while only the current month counts, the margin is hidden until the month
    ends and a negative "what's left" is not shown in red.
- Export for the accountant, with `view_finance` and `export_data`. No import from the salon's
  Excel file.
  - Koszty and Przychody: the list with the filters on screen, as XLSX or CSV, with Polish column
    names. XLSX keeps amounts as numbers and dates as dates and adds a total row. CSV is for
    Polish Excel (";" between values, a decimal comma, UTF-8 with a byte order mark) and has no
    total row, so it can be imported. Text that would start a formula is kept as text.
  - Yearly summary (XLSX), laid out like the salon's Excel sheet: months in columns, then revenue
    by source, expenses by group and category, the "Pracownicy" group, totals, what is left and
    the margin. Every active source and category has a row even without amounts, so the layout
    is the same each year; archived ones only appear with amounts. It counts like the dashboard,
    so without `view_all_earnings` it has no staff costs and says so.
- Models: ExpenseGroup, ExpenseCategory, Expense, StaffCost, RecurringExpense,
  RecurringExpenseOccurrence, RevenueSource, Revenue (all tenant-scoped); StaffMember in the `staff` app.

## Salon domain (MVP)

### Entities
Tenant, User, StaffMember (optional 1:1 with User), Client, ClientTag, ClientConsent, ClientSource,
ServiceCategory, Service, StaffService,
ResourceType, Resource, StaffStation, OpeningHours, ClosedDay, WorkShift, TimeOff, CommissionRate,
Booking + BookingItem (a visit with several services), BlockKind, CalendarBlock,
CalendarBlockException, Voucher, PackageOffer, Package, PackageUse, MessageTemplate, MessageLog,
FormTemplate, FormVersion, SigningSession, SignedForm, TreatmentRecord, SensitiveAccess, CareSet,
CareMessage, AddOn, BookingItemAddOn, OnlineBookingSettings.

### Stations and rooms
- Stations/rooms are resources separate from staff, grouped by type (ResourceType = a pool).
- The first salon has: 3× manicure station, 2× pedicure station, 1× treatment room,
  1× brows and make-up station (make-up, henna, brow waxing).
- Example: the treatment room is shared by a cosmetologist and two laser technicians; while lip augmentation
  is in progress, laser hair removal cannot start, and vice versa.
- A station type has a number of units; each unit is a `Resource` row ("Manicure 1, 2, 3"), because
  bookings point to one unit (ADR 003). The screen edits the count; units are added or archived to
  match it. A type cannot be archived while active services use it.
- A station type's card stays short: up to 5 service names, otherwise the first 5 categories with
  counts. All its services, with a search, are in a side panel (STA-1).
- A person may have her own units (`StaffStation`), also several of one type (FIX-10): each
  manicurist has her own table, while the two pedicure seats are shared (no own unit). The
  calendar picks any free unit of her own, otherwise any free unit of the type.

### Services
- Every service belongs to a category. The same name may exist in two categories (unique per
  category among active services). Search matches service and category names ("RF" finds all RF
  services).
- Duration is optional. A service without a fixed duration gets its length when it is booked.
- Price is fixed or a range (`price` and `price_max`), shown as "150–250 zł". The display form may
  still change, so it lives in one formatting function.
- VAT rate per service: 23% or 8% (editable list), default 23%.
- Optional station type. "Available online" is used from step 12 (see "Online booking"); "Requires
  consent" from step 10 (see "Consent forms and treatment records").
- Archived instead of deleted; archived services stay in history and reports.
- The VAT rate, "requires consent" and the station type can be set for many services or a whole
  category at once (FIX-8): all of them or none, each change in the service's history. Items
  already sold keep the VAT rate they were sold with.
- Import of the Beautymanago price list (XLSX), with a preview: rows are new, duplicate (same
  category and name, imported once), skipped (not a service: "Recepcja", "Zebranie zespołu",
  "rolki") or need attention (no station where one is expected, price 0). Duration 0 or empty
  becomes no duration; promotion notes are stale and dropped; packages are imported as normal
  services and archived by hand once the same kind of karnet exists (step 8). The BM code is kept as `external_id`, so a second import
  finds its services instead of adding duplicates. The preview marks them "changed", with the
  fields the file would overwrite, or "unchanged". Only new services are ticked by default
  (FIX-9), so edits made in Zapisani stay; changed ones are ticked on purpose. One transaction.
  The column mapping is in the doc "Import danych z Beautymanago – analiza i mapowanie".
- People are assigned to services (`StaffService`) a whole category at a time, then exceptions
  are unticked.

### Bookings
- Multi-service visit: one Booking with several BookingItems, each with its own time, staff member,
  station and commission; one client, one note, one status, one SMS reminder and one checkout.
  Items of a visit are ordered by `starts_at` and `position` follows it. Items usually run one
  after another; parallel items (manicure and pedicure at once by two people) are allowed when the
  user sets the start by hand. Each person and station keeps its own conflict rules.
- Conflict rules when saving a booking:
  1. A staff member never has two visits at the same time (Postgres EXCLUDE USING gist on a tstzrange).
  2. A specific station cannot be double-booked (EXCLUDE); the system picks a free station of the required type.
  3. Must fall within working hours, not on approved time off and not over a calendar block
     (warning `blocked`).
  4. The staff member must be assigned to the service.
  5. People with `override_booking_rules` (owner and manager by default) can knowingly override
     rules 3–4; the override is recorded in the visit history. Rules 1–2 are database constraints
     and cannot be overridden.
- If the service needs a station type and no unit is free, the visit cannot be saved. The unit is
  chosen automatically (the person's own units first) and can be changed to another free one.
- Rules 1–2 are checked per BookingItem and only for active items (scheduled, confirmed, completed);
  cancelled, no-show and deleted items free the slot (see ADR 003).
- Only scheduled and confirmed visits can be moved; a cancelled one is restored first. Saving
  over rules 3–4 stores which warnings were accepted, so the visit history shows them.
- Times are computed in UTC, so a visit over a daylight-saving change lasts its real length.
- API: `calendar/` lists the visits of a date range (at most 42 days) or, with `changed_since`,
  every visit changed since then on any day and with any status, so a calendar can drop a visit
  that moved away (ADR 008). `check/` answers what saving would say without saving, for the form;
  `free-slots/` gives the start times when a person is free for a service on a day, within the
  opening hours and every 5 minutes on the clock. The waitlist and the public page use the same
  calculation (`bookings/free_times.py`).
- Changing the items of a visit (more services, drag and drop, "Przenieś") goes through the
  normal change endpoint with `version`; there is no separate move endpoint.
- "Umów ponownie" (visit details "…" menu, client card): a date picker, then Nowa wizyta with the
  same client, services and people on that day; the same hour if it is free, otherwise the free
  starts of that day. Nothing is saved until "Zapisz wizytę". The fixed week chips were dropped
  after the salon test (FIX-2): the next date depends on the client, not on a rule. A service with
  a return interval adds one button with its day above the picker (see "Time for the next visit").

### Calendar blocks
- An internal time block (W75): kind, title (the kind's name by default), colour, start and end or
  all day, the people it is for (one, several, or the whole team including people added later),
  an optional note and an optional repeat. No client, price, revenue or commission; never in Do
  rozliczenia, reports or payroll. It replaces the fake price list entries of Beautymanago.
- Kinds are a short list in Ustawienia → Kalendarz ("Rodzaje blokad", `manage_settings`): name,
  colour, default length. Seeded: Przerwa (30 min), Zebranie zespołu (60 min), Szkolenie, Inne.
- Repeat: none, every working day of the person, weekly on chosen weekdays, monthly on a day
  number or on the n-th or last weekday; until a date or without an end. Stored as a rule with
  exceptions and computed on read (ADR 010). Editing or deleting a repeating block asks "Tylko
  ten", "Ten i następne" or "Wszystkie"; dragging one occurrence makes it an exception.
- A block is a warning (`blocked`, rule 3 family), not a database constraint: people with
  `override_booking_rules` can save a visit over it, others cannot. `free-slots/` and the free-start
  chips skip blocked time.
- A block does not change the schedule: the meeting is work time (time off takes time out).
- Blocks for other people or the whole team need `edit_all_schedules`; with `edit_own_schedule` a
  person adds blocks for herself only (e.g. her break). No new permission flags.
- API: `scheduling/block-kinds/`, `scheduling/blocks/` (change and delete take
  `scope=this|following|all` and `occurrence_start`); `scheduling/calendar/` also returns the
  block occurrences of the range, and `changed_since` covers blocks.
- A block lasts at most a day (longer absences are time off); an all-day block runs from midnight
  to midnight in the salon. Kinds are seeded the first time a salon reads them; a kind that
  blocks use is archived, not deleted.
- "Tylko ten" that changes only the time writes an exception; one that also changes the title,
  kind, note or people cancels the occurrence and creates a single block in its place.
  "Wszystkie" with new times moves the whole series by the same change and drops single changes.
- `scheduling/calendar/?changed_since=` answers only `changed_blocks` (id and change time, deleted
  ones too), so an open calendar knows to read its range again (ADR 008).

## Appointment statuses
| Status | Allowed transitions | Counts toward revenue/commission |
| --- | --- | --- |
| scheduled | confirmed, completed, cancelled_client, cancelled_salon, no_show, deleted | no |
| confirmed | completed, cancelled_client, cancelled_salon, no_show, deleted | no |
| completed | correction by owner/manager only | yes |
| cancelled_client / cancelled_salon | scheduled (restore), deleted | no |
| no_show | completed, scheduled (correction by owner/manager only) | no |
| deleted | – (hidden) | no |

- A reason is required when a booking is cancelled. "Cancelled by the client" fits only
  `cancelled_client` and "cancelled by the salon" only `cancelled_salon`; the other reasons fit
  both. Restoring a visit clears the reason. The calendar asks only for the reason and saves
  "rescheduled" and "other" as `cancelled_client`.
- Corrections (from `completed` or `no_show`) need `correct_bookings` (owner and manager by
  default); `deleted` needs `delete_bookings` (the owner).
- `deleted` is only for bookings created by mistake; only the owner can set it. It is a soft delete,
  kept in history. A completed booking cannot be deleted.
- `no_show` raises the no-show counter on the client card; a correction lowers it again.
- Cancel reasons: cancelled by the client, cancelled by the salon, rescheduled, other; an
  optional note. "Did not come" is the `no_show` status, "made by mistake" is `deleted`.
- A cancelled visit can be restored to `scheduled`.
- A visit is completed through checkout ("Rozlicz", see Payments); voiding the sale returns it to
  `confirmed`.

## Payments (checkout)
- Methods: cash, card, BLIK, bank transfer, voucher; "free" (gratis) is a flag on an item that sets
  its price to 0, not a payment method.
- One payment can be split between two methods (e.g. part voucher, part card).
- A sale (`Sale`) holds items (`SaleItem`: service, product or voucher sold; person; list price,
  discount, final gross price, VAT rate copied, free flag, purchase cost for products, commission
  rate and amount stored at save time) and payments (`SalePayment`: method, amount, voucher, cash
  received). A visit has at most one active sale; a front-desk sale has none.
- "Rozlicz" in the visit panel replaces "Zakończona": saving the sale completes the visit. The
  panel's large main button is "Rozlicz" on any day, and "Umów ponownie" when the visit is over or
  cancelled. Under it are four equal buttons, "Przenieś", "Edytuj", "Odwołaj" and "Potwierdź",
  each only for whoever may use it; the rest is in the "…" menu (UXR-3, instead of TEST-4). After the
  checkout the panel shows the prices charged. When today is closed in Kasa, checkout says so at
  once and lets whoever has `manage_finance` open the day again. The client's discounts from her
  card are filled in and can be removed. A price range asks for the final price. On a phone the
  amount and "Rozlicz" stay at the bottom of the screen. When the client has an active voucher that
  fits, checkout says so with "Użyj": the voucher pays first and the chosen method the rest (UXR-5).
- Any service price can be changed (FIX-3): by clicking the price in the visit panel (it replaces
  the copied price and range, for whoever may change or close the visit; the change is in the
  visit's history) and at checkout, also for a fixed price. A price other than the price list
  shows "w cenniku: X zł" as a hint, not an error. Discounts, commission and revenue are counted
  from the typed price.
- Every service of the visit is in its sale (one that was not done is marked free, or removed from
  the visit first). The sale is dated on the day the money is taken; its commission counts in the month
  of the visit. A closed visit changes status only after its sale is voided.
- Revenue (ADR 009): one entry per revenue source and payment method, linked to the sale and
  read-only in Finance. Services go to Zabiegi, products to Sprzedaż kosmetyków (with the
  purchase cost), vouchers sold to Sprzedaż voucherów. A payment covering items of several
  sources is split in proportion to their prices. Voucher payments and free items create no
  revenue. Revenue sources get a `system_key` (treatments, products, vouchers); system sources
  can be renamed, not archived.
- A sale on a day closed in Kasa is refused. `correct_bookings` voids a sale with a reason: its
  revenue entries are archived, voucher balances restored, a voucher sold in it voided (only if
  unused), the visit returns to `confirmed`. A sale in a month with approved payroll cannot be
  voided until the month is reopened.
- Do rozliczenia (W62): past visits still scheduled or confirmed, filtered by person and dates, by
  day with the newest first (TEST-5);
  ticked visits are closed at once, each with its list price (a range must be typed) and one
  payment method (default card), or marked as no-show.
- The app is not a fiscal cash register: receipts are still printed on the salon's own device.
  VAT per item is kept for the accountant's summaries only.

## Pay
- Fixed monthly gross salary and/or percentage commission; both can be combined.
- Commission is calculated from the GROSS price paid for each completed service, after discount.
  Example: 2,000 PLN + 30% × 100 services × 200 PLN = 8,000 PLN gross.
- Commission rate per staff member, with overrides per service category or per service
  (e.g. 38% for manicure, 15% for laser hair removal). The most specific rate wins:
  service → category → staff member default. Rate history with effective dates.
- `CommissionRate`: person, optional category or service (at most one), rate (0–100%, two
  decimals), valid from. The rate for a visit is the most specific row valid on the visit's date,
  so a new rate never changes past months. Rates are set in the person's profile and need
  `manage_staff` and `view_all_earnings`.
- Service paid with a voucher: commission YES (on the service value). Free service: commission NO by default
  (salon setting).
- Commission is stored on each sale item when the sale is saved and counted in the month of the
  visit. Products earn no commission (for now).
- The app may calculate ZUS and tax, with manual correction. The results feed staff costs in Finance.
- Contracts: employment contract (umowa o pracę), contract of mandate (umowa zlecenie) and B2B are
  all supported. ZUS and tax depend on the contract type; with B2B the person pays them.
- `PayAgreement`: person, contract type, fixed gross salary, valid from; for a mandate also
  "student under 26" and "sickness insurance". The row valid on the month's first day applies.
- `PayrollRates` per year (ZUS parts, health insurance, tax rate and reduction, costs of earning
  income, Labour Fund, FGŚP), edited in Ustawienia → Stawki płacowe, which shows only to people
  who see Wynagrodzenia (`view_finance` and `view_all_earnings`); seeded values are checked with
  the salon's accountant. The app never sends anything to ZUS or the tax office.
- Calculated pay is meant to be the salon's working figure for costs, income and margin, not only a
  draft: corrections go into the same entry, so Finance and reports always show the corrected amount.
- Payroll month (`PayrollMonth`, `PayrollEntry` per person): draft, then approved. Every calculated
  amount can be corrected with a note. A month can be approved once all its visits are closed or
  cancelled. Approving writes one staff cost per person: net pay split between base and
  commission in proportion to their gross amounts, ZUS = all ZUS parts plus health insurance,
  tax = the tax advance; their sum is the cost to the salon. A typed-in staff cost for that month
  is replaced after a confirmation. Reopening unlocks the month and its sales.
- Owner and manager see all earnings; `view_own_earnings` shows a person her own ("Moje zarobki":
  the current month so far and approved months, with the list of services).

## Vouchers
- Code, monetary value or a specific service, expiry date, balance, buyer.
- Revenue is recognised on the day of sale; redemption reduces the balance and does not double-count revenue.
  Partial payment with a voucher is allowed.
- `Voucher`: code (8 characters without look-alikes, unique per business; can be typed for paper
  vouchers), kind (amount or service), value, service, balance, valid until,
  buyer (client, optional), recipient name and recipient client (optional), status (active,
  used, expired, voided), the sale that sold it. Uses are `SalePayment` rows with method voucher.
- Selling a voucher needs the recipient's first and last name (or a client, whose name is used),
  as nobody remembers the code (FIX-4). Paying by voucher lists the active vouchers, searchable
  by recipient, buyer or code, those bought by or for the visit's client first; a typed code
  still works for paper vouchers.
- Validity: a new voucher gets the business default (Ustawienia, 12 months), which can be changed
  for each voucher when it is sold and extended later (`manage_finance`).
- A service voucher pays its service's price once (another service of the same or lower price
  with a warning), so a later price rise does not cost the client.
- Expired vouchers cannot be used; `manage_finance` extends or voids them and enters paper
  vouchers sold before the switch-over (no sale, no revenue).
- Using vouchers, and selling them with a visit, needs `close_visits`; selling one without a visit
  also needs `cash_desk`. The sums above the list need `view_finance`.

## Karnety (prepaid series)
Rules marked (to confirm) are assumptions the salon has not confirmed yet.

- A karnet is a number of treatments one client pays for up front. In code it is a `Package`; the
  kinds the salon sells are `PackageOffer` (Usługi › Karnety, `manage_services`): name, one or more
  services, number of treatments, price, validity in months.
- All services of a karnet have the same VAT rate. Each use takes one treatment, whichever of its
  services it is (to confirm). Separate counts per service, time passes and subscriptions are out of
  scope. A karnet belongs to one client and cannot be shared (to confirm).
- Selling copies the services, number, price, VAT rate and end date, so a later change of the kind
  does not touch karnety already sold. The number, price and end date can be changed at the sale.
- Validity: 18 months by default (to confirm), because 6 laser treatments 12 weeks apart take more
  than a year. An expired karnet cannot be used until `manage_finance` extends it.
- Instalments: every amount paid is a sale item of the kind `package`. Paid = the sum of these
  items in active sales, never more than the price. Money owed is shown at checkout with "Dodaj
  ratę" and does not block the treatment (to confirm).
- Uses are `PackageUse` rows (`treatment`, `no_show`, `earlier`, `correction`). Treatments left are
  counted from them and never stored. Every use locks the karnet first.
- Checkout: a karnet that fits is chosen by itself, the one that ends first when there are more, and
  can be unticked (to confirm). It covers one service item in full, as a payment with the method
  `package` (ADR 012), and does not count towards the limit of two payment methods. A karnet sold in
  a checkout can be used in the same checkout.
- The price of a covered item is the value of one treatment: what is left of the karnet's price
  divided by the treatments left, so all values add up to the price. The client's discounts and the
  "free" flag do not apply to it.
- Do rozliczenia closes a ticked visit with the karnet when one fits, and shows it before saving.
- Revenue: money for a karnet is counted on the day it is paid, in the system source `packages`
  ("Karnety"). Using it creates no revenue, like a voucher. Reports by person and by service count
  the value of the treatment; what a client spent does not count it twice.
- Commission: on the value of the treatment, for the person who did it (to confirm). Selling a
  karnet earns none.
- No-show: takes nothing by itself. Marking it offers "Odlicz zabieg z karnetu", unticked (to
  confirm). Such a use has no commission and no revenue. Undoing the no-show gives it back.
- Ending a karnet early (`manage_finance`) needs a reason. The suggested refund is what was paid
  minus the value of the treatments used, never below 0, and can be changed up to the amount paid
  (to confirm). It is an expense of today in the category "Zwroty dla klientek", from the cash box
  when paid in cash, so today must not be closed in Kasa.
- `manage_finance` also corrects the number of treatments left, with a note. A treatment given back
  that way is not given back again by voiding its sale or undoing its no-show.
- Voiding a sale gives the treatment back. The sale that sold a karnet cannot be voided while
  another active sale used it or paid for it; voiding an instalment makes that amount owed again.
  Neither is possible once the karnet was ended.
- Karnety sold before the switch-over are entered by hand with the treatments already used
  (`manage_finance`; no sale, no revenue).
- Merging clients moves their karnety. Removing a client's data warns about an active karnet, and
  the copy of her data includes them.
- Using one, or selling one with a visit, needs `close_visits`; without a visit also `cash_desk`.
  Sums need `view_finance`. Staff see nothing about karnety.
- The menu entry Vouchery is called "Vouchery i karnety", with a tab for each.
- The accountant confirms when VAT is due on a karnet; the app only keeps the rate.

## Roles and permissions
- Roles: owner, manager, reception, staff. The role gives default permission flags; the owner (or anyone
  with `manage_staff`) changes them for each person.
- Flags: `view_finance`, `manage_finance`, `view_all_earnings`, `view_own_earnings`,
  `edit_own_schedule`, `view_all_schedules`, `edit_all_schedules`, `manage_staff`,
  `manage_services`, `manage_settings`, `export_data`, `cash_desk`, `close_visits` (check out visits and use vouchers),
  `view_all_bookings` (everyone's visits and all clients), `manage_clients`,
  `manage_own_bookings`, `manage_all_bookings`,
  `override_booking_rules`, `correct_bookings`, `delete_bookings`, `manage_messaging` (step 5),
  `remove_client_data`, `treatment_records` (step 10).
  Modules add their own flags when they are built.
- Defaults: the owner has all flags, the manager all but `delete_bookings` (deleting a visit made
  by mistake is for the owner) and `remove_client_data` (it cannot be undone); reception
  `edit_own_schedule`, `view_own_earnings`, `view_all_schedules` (it books visits for everyone),
  `cash_desk`, `close_visits`, `view_all_bookings`, `manage_clients`, `manage_own_bookings` and
  `manage_all_bookings`; staff have none (UXR-8, 2026-12-23).
- Staff have only their calendar by default, read-only: their own visits, working hours, days off
  and blocks (also the whole team's blocks). In a visit they see the hour, the client's first and
  last name, their own services (not those of another person in the same visit) and "Ważna
  informacja", which whoever sees a visit always sees, because it keeps the service safe. No phone,
  price, station, notes, previous treatments, history or messages. Cancelled visits look
  cancelled, so nobody prepares for them. Every other screen and endpoint is refused, also the
  price list and the stations; the API enforces all of it.
- The month schedule and time-off requests need `edit_own_schedule` (seeing everyone's:
  `view_all_schedules` or `edit_all_schedules`), own earnings `view_own_earnings`.
- More is switched on for one person: `manage_own_bookings` with `close_visits` lets her book and
  check out her own visits, with the client's phone and prices, and without Kasa. She finds
  clients by name or phone when booking; the client list and card need `view_all_bookings`,
  `manage_all_bookings` or `manage_clients`.
- Everyone's visits need `view_all_bookings` or `manage_all_bookings`. Visits in the past can be
  changed only with `manage_all_bookings`.
- What a client spent in total and the sums of vouchers need `view_finance`, also for reception.
- The calendar shows everyone's working hours to whoever sees everyone's visits or schedules;
  others see their own. An absence shows there as "Nieobecność"; only `edit_all_schedules` and the
  person herself see its kind. `view_all_schedules` limits only the month schedule (Grafik) and the
  time-off list.
- Rules: the owner always has every flag and nobody can change the owner's account; nobody changes their
  own role, flags or status; a person can give or take away only the flags they have.
- A new role resets the person's flags to the role defaults.
- The first business and its owner are created with `manage.py create_tenant`.
- Everyone can change their own first and last name ("Twoje dane" in the user menu); the header
  and the history of changes show it. Without a name the e-mail is shown.

## Opening hours, work schedule and time off
- Opening hours per weekday, set in Ustawienia (`manage_settings`). A new business starts with
  Mon–Fri 8:00–19:00, Sat 9:00–15:00, Sun closed. Closed days (holidays, inventory) are a separate
  list of dates.
- The schedule is stored as concrete shifts (`WorkShift`: person, date, start, end), not as a
  weekly template (ADR 007). It is planned a month at a time in a grid (people × days) with hour
  totals; "copy week" and "copy previous month" create shifts. A shift must fit the opening
  hours of its day and cannot fall on a closed day; a person has no overlapping shifts.
- In the month schedule, `view_all_schedules` or `edit_all_schedules` sees everyone's shifts and
  days off; others see only their own. `edit_own_schedule` edits one's own row (off for staff by
  default); `edit_all_schedules` edits everyone's. Approving
  schedule changes and locking a published month are not built (history of changes is enough).
- Time off: whole days, kind (vacation, sick leave, other), status (requested, approved,
  rejected, cancelled). Whether it needs approval is a business setting, on by default; with it
  off a request is approved at once and people with `edit_all_schedules` are notified by e-mail.
  `edit_all_schedules` approves and rejects. Only approved time off blocks the calendar; it never
  deletes shifts, so cancelling it restores the plan. Without `edit_all_schedules` a person sees and
  requests only her own time off; in the grid, other people's days off show without their kind
  (sick leave is health data).
- A deactivated person keeps her history; her future shifts are removed.
- Each person has a colour in the calendar: a palette of colours readable behind dark text plus
  a custom colour, so people keep the colours they know from Beautymanago.

## Clients
- Required: first name and a phone or an e-mail. Phone numbers are stored as E.164
  (`+48XXXXXXXXX`); spaces and dashes are removed and a 9-digit number gets +48. A phone is not
  unique (family members share one): a duplicate gives a warning with a link, not an error.
- Search ignores case and Polish characters and matches any fragment of the phone number
  (e.g. the last 4 digits). The same search runs in the quick search box in the header (W73).
- The alert ("Ważna informacja") is shown in full on the client card, in the new visit form, in
  the visit details and as an icon on the calendar tile.
- The alert and notes may hold health information (special category data under RODO). Whoever sees
  the visit sees the alert, because staff need it during the visit; the client card needs the
  right to clients (see Roles and permissions). Nobody
  outside the business does. No log of who opened a card in the MVP; signed forms and treatment
  records have one (step 10).
- Tags (`ClientTag`, many-to-many) replace the groups from Beautymanago.
- Consents (`ClientConsent`): SMS and e-mail × notifications and marketing, each separate. Every
  change adds a row with the source (import, reception, form, online), date and person; the
  newest row is the current state; no row means no consent.
- Clients are archived, never deleted from the screens. Merging duplicates keeps one client,
  moves visits, combines tags and consents (newest consent wins) and archives the other with
  `merged_into`.
- Removing a client's data on her request (RODO, one month to answer) needs `remove_client_data`
  and cannot be undone. Her name becomes "Klientka usunięta"; contact, birthday, address, alert,
  notes, tags, referral, discounts and the Beautymanago data are cleared, also in the clients
  merged into her, together with the notes of her visits and sales, waitlist notes, the numbers
  and texts of her messages and her name on vouchers. The change history is cleaned too: it is the
  only place where old versions change. Visits, sales, payments and consents stay, so reports and
  Kasa do not change.
- An open visit stops the removal; an unused voucher only warns, it stays valid by its code.
- `ClientRemoval` logs the request date, who removed it and when, with the client's id and no
  personal data. A keyed hash of the Beautymanago code stops a second import from bringing her
  back. Signed forms may stay sealed (see "Consent forms and treatment records"). Notes of other
  clients that mention her are not searched. After a restored backup the
  removals are repeated: `docs/client-data-removal.md`.
- The copy of a client's data (`export_data`) is one XLSX file: data with the alert and notes,
  consents, visits, purchases, vouchers, messages, signed forms and treatment records.
- No-show count and spend are calculated from visits, not stored. Spend is the sum of the final
  prices of her active sales (vouchers she bought included); before step 4 it was the sum of the
  prices of completed visits.
- The client list is paged (50 per page). The CSV export (`export_data`) follows the list filters
  or the selected clients and leaves out the alert and notes, which may hold health information.

## Clients – import from Beautymanago
- Source: the Beautymanago client export (27 columns). The full column mapping is in the doc
  "Import danych z Beautymanago – analiza i mapowanie".
- BM_ID is kept as an external id; a second import updates clients with the same external id.
- Phone `123123123` is a placeholder and is treated as missing. Two rows with the same phone
  become a merge suggestion after the import, never an automatic merge.
- "Imię i nazwisko" is split at the first space; unusual names get a warning in the preview.
- The four consent columns become four `ClientConsent` rows with source "import" and the import
  date. Groups become tags; "Ważna informacja" becomes the alert.
- "Ostatni pracownik" and "Polecona przez" are matched by name when exactly one match exists,
  otherwise kept as text.
- "Następna wizyta" creates no visit; the import offers a CSV of these clients for the
  switch-over.
- Columns are found by the words in their headers (exports name some columns differently). A
  second import updates only what the file has: an empty field never clears a value, tags are
  only added, and a consent recorded in Zapisani is never overwritten by the export. Importing
  needs `manage_settings`.
- Import of visit history: Phase 2. Real export files never go to the repository.

## SMS / e-mail
- SMSAPI (0.11–0.17 PLN per SMS), behind a provider interface (ADR 005). The sender name must be
  registered with the provider; until then a test sender. In development a console provider only
  writes to the log. E-mail: Django's e-mail backend with Brevo SMTP (free tier, 300 a day).
- Step 5 (ADR 011) sends: the reminder before a visit, the message after a visit (Google review
  link), a moved-visit and a salon-cancellation message, and manual messages from a visit or a client.
  Promotions only with marketing consent (see "SMS campaigns"). Booking confirmations are manual
  (a template); automatic ones are a setting, off by default.
- A message about a visit needs the client's notification consent for that channel and a usable
  phone or e-mail (the Beautymanago placeholder `123123123` counts as none). Otherwise the message is
  logged as skipped with the reason. `manage_messaging` can send a manual message without consent
  after a confirmation.
- Quiet hours (setting, default 21:00–8:00): a message due in the night waits until 8:00, unless the
  visit starts before 10:00 that day; then it goes at 20:00 the evening before.
- Reminder: one per visit (all services named), a set time before the start (default 24 h; also 2,
  12, 48 h or the day before at 18:00); only scheduled and confirmed visits; none for a visit booked
  less than 3 h before its start. Created when due, from the visit as it is then.
- After the visit: off, right after checkout, or N hours after the end (default 2 h); only for
  visits closed through checkout; at most once per client in 30 days (setting). Checkout has
  "Wyślij podziękowanie" (ticked by default; off and disabled with the reason when the client
  cannot get it, e.g. no consent); the visit panel has "Wyślij teraz" and "Pomiń".
- Moved visit: a message only if a reminder for the old time was already sent, 2 minutes after the
  last change (so "Cofnij" sends nothing). Cancelled by the salon: "Powiadom klientkę", ticked by
  default; client-side cancellations send nothing.
- Channel per kind: SMS, e-mail, or SMS with e-mail when SMS is not possible (default for the
  reminder).
- Templates per kind and channel, with variables `{imie}`, `{data}`, `{godzina}`, `{usluga}`,
  `{pracownica}`, `{salon}`, `{telefon_salonu}`, `{adres_salonu}`, `{link_opinii}`; an unknown
  variable cannot be saved. Salon data for the variables lives in the messaging settings.
- A message never goes with an empty variable (TEST-2). An automatic one whose template uses missing
  salon data (phone, address, review link) is skipped with the reason, or goes by e-mail when only
  the SMS cannot. A manual one is blocked until the setting is filled in or the person types the
  data into the text. SMS i e-mail › Ustawienia lists the templates that wait for data.
- SMS go without Polish letters by default: the app replaces them before sending (so the counter
  shows what is sent) and also sends SMSAPI `normalize=1`. The editor shows characters, SMS parts
  and cost for a sample and for the longest case. E-mails keep Polish letters.
- Every message is a row in the log with its status (scheduled, sending, sent, delivered, failed,
  skipped, cancelled); failed provider calls retry 3 times. The log shows the month's SMS parts,
  e-mails, estimated cost (price per part in the settings) and the SMSAPI balance.
- Provider keys and the delivery-report secret live in the server environment, never in the app or
  the repository.
- Module "SMS i e-mail" (tabs Wiadomości, Promocje, Szablony, Ustawienia) needs `manage_messaging`
  (owner and manager by default). Anyone who can change a visit can send a manual message about it;
  anyone who sees a visit with the client's phone sees its messages.

## SMS campaigns
- One SMS to chosen clients ("Promocje" tab of SMS i e-mail), for whoever has `manage_messaging`.
  SMS only; no e-mail campaigns, promo codes or automatic campaigns yet.
- Needs the client's marketing consent for SMS; the notification consent is not enough. Nobody can
  skip it, unlike for a manual message about a visit. It is checked when the campaign is confirmed
  and again right before each SMS goes. The app never sends an SMS that asks for consent.
- Recipients are chosen in one of two ways: by filters, or as "Wybrane klientki", a list picked by
  hand (search in the editor, or "Wyślij promocję" for clients ticked on the client list).
- Filters, combined with "and": last visit (the later of the last completed visit and
  `legacy_last_visit_at`), services or categories, people, tags, no upcoming visit. Services and
  people count only visits in Zapisani. The alert and notes are never a filter (health
  information). Single clients can be left out by hand.
- Hand-picked clients follow the same consent and phone rules. Only the limit of days between
  campaigns is a warning there, not a block, because somebody chose the client on purpose.
- One SMS per phone number and at most one campaign per client in 14 days (setting
  `campaign_min_days`, 0 = off). The page always says how many clients were left out and why.
- Variables `{imie}`, `{salon}`, `{telefon_salonu}`, `{adres_salonu}`. The app adds the last line
  "Rezygnacja: {telefon_salonu}", which counts towards the length and cannot be removed; without a
  salon phone nothing can be sent. A link replaces it once the app has a public address.
- Confirming creates one `Message` (kind `campaign`) per client with the final text, in one
  transaction, after checking that the number of recipients is the one the person saw (409
  otherwise). Unique per campaign and client, and per campaign and phone, so nothing goes twice.
- The outbox (ADR 011) sends them, visit messages first. Quiet hours apply also to retries.
  "Zatrzymaj" cancels what has not gone. A price above the SMSAPI balance blocks confirming; no
  answer from SMSAPI only warns.
- Results: sent, delivered, failed, skipped, real cost, and clients with a visit created within 14
  days after the SMS, shown as information, not as proof that the SMS worked.

## Time for the next visit
Rules marked (to confirm) are assumptions the salon has not confirmed yet.

- A service may have a return interval in whole weeks (`return_weeks`, 1–52, empty = none), set in
  the service form or in bulk. The salon's values: manicure and brows 3, most face treatments such
  as RF 4, laser 5–12 depending on the body area. A second price list import does not change it.
- The return date is the day of the client's completed visit plus the interval. In each category
  only her latest service counts, also when that one has no interval. Nothing is stored: one module
  works it out for the suggested day, the list, the tab's number and the SMS.
- "Umów ponownie" shows "Za 3 tygodnie: śr, 13 stycznia" above the date picker, counted from the
  day of that visit. With several services the shortest interval counts. A day already past is not
  offered. The interval only suggests; any day can be picked.
- Klienci › Czas na wizytę lists clients from `return_lead_days` (7, to confirm) before their date
  until 8 weeks after it: one row per client, the earliest date first. Left out: clients with any
  scheduled or confirmed future visit (to confirm), with a waiting entry in Oczekujące, archived.
- "Pomiń" hides the client until her next completed visit, "Przypomnij za tydzień" for 7 days. Both are
  `ReturnDecision` rows for that visit and can be undone.
- The list, booking from it, hiding and a single SMS need `manage_all_bookings`.
- The automatic SMS "Czas na kolejną wizytę" (`return_visit`) is off until someone with
  `manage_messaging` switches it on. It goes `return_lead_days` before the date at
  `return_send_time` (11:00), but never earlier than halfway between the visit and the date.
- It is an invitation to buy, so it needs the marketing consent for SMS and nobody can skip it (a
  lawyer should confirm this and the rules for phone calls). The last line is "Rezygnacja:
  {telefon_salonu}", as in campaigns. SMS only.
- One per visit. It shares the limit of `campaign_min_days` with campaigns, in both directions (to
  confirm). For an SMS sent by hand from the list the limit only warns.
- An SMS that could not go within 3 days of its time is not created any more, so switching it on or
  setting intervals does not send a wave of old reminders. Clients who cannot get it are not logged
  as skipped; the list shows the reason.
- The outbox checks again before sending: consent, no future visit, not hidden, visit still
  completed. Visit messages go first; quiet hours apply.
- Visits before the switch-over do not count: Beautymanago's last visit has no service.

## Consent forms and treatment records
Rules marked (to confirm) are assumptions the salon or a lawyer has not confirmed yet. The texts of
the forms are examples: the salon's own texts and a lawyer's check come before real use.

### Templates
- The salon edits its forms itself (ADR 013). A template is a list of blocks: text, question, advice
  and statement for a consent form, fields for a treatment record. Editing makes a draft,
  "Zatwierdź treść" publishes it as the next version. A published version never changes, and a form
  signed earlier keeps the version it was signed with.
- A question is answered yes, no or don't know; "yes" can ask for details. The template says which
  answer needs attention, usually "yes", sometimes "no". "Don't know" on such a question always does.
- Every form starts with the common part from Ustawienia: the privacy notice and a separate consent
  to store health information. Placeholders: {salon}, {adres_salonu}, {telefon_salonu}, {zabieg},
  {okres_przechowywania}. A form cannot be approved or handed over while the address or phone it
  uses is empty, because a signed form cannot be corrected.
- A service has at most one consent template and one record template. A service that requires
  consent and has no template shows "brak wzoru" in the price list and never blocks a visit.
- "Dodaj przykładowe wzory" loads four example forms (laser hair removal, RF microneedling, brows and
  lashes, face treatments with acids) and their record templates. An example cannot be signed until
  someone with `manage_services` approves its content. Injectables are left out on purpose.

### Signing
- "Podpisz kartę" in the visit, on any device (ADR 014): on the client's phone or another device with
  a QR code, or on the device in use, which is locked to the form until the salon's PIN is typed.
  Nothing has to be installed, paired or set up. Signing at home by a link is not planned yet.
- One signature covers all forms of the visit, listed above the field (to confirm). The same
  question in two forms is asked once. Without the consent to store health information no answers
  are saved, and the salon decides what to do.
- The previous form can be used again for 12 months while the version is the same (to confirm): the
  client sees her answers, picks "Nic się nie zmieniło" or "Chcę coś poprawić", ticks the statements
  and signs. A new form is saved; the old one stays.
- A form is signed on the day of the visit and counts only for that day (to confirm). A form waits
  30 minutes. If the connection breaks, the answers stay on the screen; nothing is stored in the
  browser.
- Saved: an exact copy of the texts, the answers, the ticks, the image of the signature, the time,
  the device, who handed the form over, and a PDF. No speed, pressure or path of the signature, so
  no biometric data. A signed form cannot be edited or deleted, only voided with a reason.
- Clients under 18 come to the salon (confirmed 2026-12-23). The age on the day of signing comes
  from the full birth date; without one the form asks "Czy masz ukończone 18 lat?" and the answer is
  saved with the form, not on the client card. A parent or legal guardian gives a name, ticks their
  own statements, the consent to store health information among them, and signs next to the client,
  every time (to confirm). "Rodzica nie ma ze mną" ends the form without saving anything.
- State in the visit and on the tile: Brak karty, Czeka na podpis, Do sprawdzenia, Podpisana, also
  "Potrzebny podpis rodzica" and "Nie wykonujemy". Whoever sees the visit sees the state, never the
  answers. The person doing the treatment opens the flagged answers and picks "Można wykonać" or
  "Nie wykonujemy" with a note. A missing or unchecked form only warns, also at checkout (to confirm).
- A visit from before the day the salon first approved the form, and a visit that does not take place,
  never show "Brak karty".

### Treatment records
- One `TreatmentRecord` per service of a visit: the fields of the record template, products used, skin
  reaction, notes and "Na następny raz". A service without a template has only the last four.
- The client's last record with the same template is on top, for the same body area when there is
  one. "Skopiuj z poprzedniego" fills in the settings, never the reaction or the notes.
- "Na następny raz" of the last record is shown first at the next visit, instead of a note on that
  visit. Corrections stay in the change history. Products are plain text with suggestions; no stock.

### Access and retention
- `treatment_records` (owner and manager by default) opens answers and records: of own visits with
  earlier records of the same client, or everyone's for whoever sees everyone's visits. It shows no
  phone and no prices. Reception hands over forms and does not see the answers (to confirm).
- A form can be handed over by whoever may book the visit or has `treatment_records` for it.
  Templates need `manage_services`; the common part, the PIN and the retention time need
  `manage_settings`.
- Every opening of a signed form, its PDF, a record or the copy of a client's data is logged
  (`SensitiveAccess`); the same thing read again within 10 minutes is one opening. The log is on the
  client card for whoever has `remove_client_data` (the owner by default).
- Kept for 6 years from the client's last visit, a setting (to confirm). A planned visit counts too.
  What is past it appears on a list in Ustawienia, and someone with `remove_client_data` deletes it
  with its files and its change history; nothing disappears by itself. `HealthDataErasure` logs the
  ids. Forms and records from before the 18th birthday stay at least until the 20th; when a form
  says under 18 and nobody knows the birthday, the list asks for it before anything is deleted.
- Removing a client's data removes her records and answers. Forms still inside the retention time are
  sealed: only someone with `remove_client_data` opens them, and they are deleted from the same list
  when it ends (to confirm). The last day is set at the removal, so a later change of the setting
  does not move it.
- A client can take back the consent to store health information. The day and the person are
  recorded, her old answers are not offered again, and the owner sees her on the list in Ustawienia.
  Her forms stay until somebody removes her data. A form she signs later is a new consent.
- The copy of a client's data gets sheets with forms and records; with something in them it also
  needs `treatment_records`. Merging clients moves both.
- Not in this step: photos before and after, stock of products, sending the advice by SMS or e-mail,
  a qualified electronic signature.

## Care messages
Rules marked (to confirm) are assumptions the salon or a lawyer has not confirmed yet. The texts are
examples, not checked by the salon or a medical professional: nothing goes until somebody approves
them.

- A care set (`CareSet`, tab SMS i e-mail › Zalecenia, `manage_messaging`) has a name, the services
  it is for and up to 5 messages. A service belongs to at most one set. A set that is not approved,
  not active or has no services sends nothing.
- "Dodaj przykładowe zalecenia" loads four example sets, not approved. Loading twice adds nothing.
- A message goes at one of three moments:
  - **Before the visit:** 1–60 days before, at `care_send_time` (default 11:00).
  - **With the reminder:** a text added to the visit's reminder, in its channel, so the client gets
    one message instead of two. No message of its own; at most one such text in a set.
  - **After the visit:** right after checkout, or up to 72 hours after the end of the visit. Only for
    visits closed through checkout, and not more than 24 hours late.
- Booked too late: a message before the visit goes an hour after booking while at least half of its
  time is left (to confirm). Otherwise it does not go, and the visit shows the advice so that staff
  can say it on the phone.
- Moved visit: a waiting message is cancelled; one already sent goes again only when its new time is
  at least 3 days later.
- Two services from one set in a visit give one message.
- When after-care goes, the thank-you with the review link waits until 24 hours after the end of the
  visit (to confirm).
- Approving a set or adding services sends nothing for moments that have already passed. A changed
  text applies to messages that are not created yet.
- Every message has a short SMS text and a full e-mail text. The channel is a setting
  (`care_channel`): SMS, e-mail, or SMS with e-mail when SMS is not possible (default). Variables are
  those of visit messages without `{link_opinii}`. The editor counts characters, SMS parts and cost;
  for a text with the reminder both together.
- The notification consent is enough, because the advice belongs to a treatment the client booked. The
  texts must not advertise anything (a lawyer should confirm this).
- Messages are rows of the outbox (ADR 011) with the kind `care`, created when due and checked again
  before sending: status, start, consent, contact, salon data. Quiet hours, retries and the log work
  as for the other messages. One per visit, `CareMessage` and visit start, except cancelled ones.
- The visit panel lists the planned, sent and skipped care messages, with "Pomiń", "Przywróć" and, for
  after-care, "Wyślij teraz". Checkout has "Wyślij zalecenia po zabiegu", ticked by default; off with
  the reason when the client cannot get it. A voided sale cancels after-care that has not gone yet.
  Staff who only see their calendar do not see this.
- Not yet: a web page with the full advice behind a link, photos or files, advice for injectables.

## Service add-ons
Rules marked (to confirm) are assumptions the salon has not confirmed yet.

- An add-on (`AddOn`, tab Usługi › Dodatki, `manage_services`) is an extra to a service, such as an LED
  lamp: name, price, extra minutes (0 or more), VAT rate (default 23%) and the services it fits, also
  a whole category. It never stands alone in a visit; what the salon also sells by itself stays a
  normal service. Archived instead of deleted.
- In a visit it belongs to one service (`BookingItemAddOn`, ADR 015) and uses its person and station.
  Name, price and minutes are copied when it is ticked, so later changes of the list do not touch
  booked visits. The copied price can be changed like any other price, also for extras counted in
  pieces.
- Ticking an add-on makes the visit longer. When that does not fit, the form offers "Dodaj bez
  wydłużania": the price is added and the time stays. An add-on added at checkout never changes the
  time.
- `BookingItem.price` stays the price of the service alone; the total of a visit adds the add-ons.
- "Umów ponownie" copies the add-ons that are still on the list. Staff who only see their calendar
  see the names without prices.
- At checkout every add-on is its own `SaleItem` (kind `addon`) under its service, with its own
  discount and "Gratis"; one that was not done is removed there. The client's own discount for
  services applies to it too (to confirm).
- A karnet or a service voucher covers the service only, so the add-on is paid separately (to
  confirm). An amount voucher can pay for both.
- The money goes to Zabiegi. The person of the service earns commission on the add-on at the rate of
  that service (to confirm).
- Do rozliczenia, payroll, "Moje zarobki", what a client spent and the copy of her data include
  add-ons. In reports they count in the takings, not in the number of services; the services report
  has a separate list "Dodatki".
- Not yet: add-ons in online booking, pieces, stock of products.

## Online booking
Rules marked (to confirm) are assumptions that Damian or the salon has not confirmed yet. Architecture:
ADR 016 (public page) and ADR 017 (login of clients). Architecture plan: the doc "Online booking:
architecture plan".

### The page
- A public page for each salon, opened from a link: logo, name, address, phone, a link to Google
  reviews, the salon's colour and a welcome text. Same repository and server, its own address (to
  confirm).
- Steps: services, then person and time on one screen, then details, then the code. Free hours are
  visible to everybody; the phone number comes last.
- Several services in one booking, one after another, done by one person (one person: to confirm).
  They count as one block of time; each needs a free station of its own type for its own part. A
  service that the chosen people do not do is greyed out with "umów osobno".
- Only services with `is_online_bookable`, a length and at least one person who is bookable online.
  A price range shows as a range, and the total then as "od". Add-ons are not offered yet.
- People show with their first name and their photo, or its initial without one. "Dowolna" takes the
  free person with the fewest booked minutes that day.
- The photo is added in the person's profile (`manage_staff`), only when she agrees to show it on a
  public page (a lawyer confirms the form of the consent). The app crops it to a square; the server
  makes a new JPEG of at most 480 px from it, without the place, time or anything else from the file.
  The public address works only for people who can be booked online now and closes when the photo is
  removed. The removed file stays on the server's disk (ADR 006); whether it has to be erased when
  the consent is withdrawn is a question for the lawyer (to confirm).
- Hours start every 15 minutes, a week at a time. The salon's settings limit them: shortest notice
  (default 3 h) and how far ahead (default 60 days) (both to confirm).
- With no free hour the page asks the client to call. Joining the waitlist online comes later.

### Booking
- The visit goes straight into the calendar with status scheduled and source online; nobody has to
  accept it (to confirm). All conflict rules apply and none can be overridden.
- No hold while the client types (to confirm). If the hour is taken meanwhile, "Dowolna" tries the
  next free person; otherwise the client chooses again and keeps what she typed. The error never
  names a person or her hours.
- One transaction saves the client, her consents, the visit and the confirmation. One phone check
  makes one booking, so a double tap returns the same visit.
- Limits per phone number: at most 2 open online visits and one of the same service in 7 days (to
  confirm); the salon can change both.
- A client cannot book a visit that overlaps an open one she booked online. The same client means the
  same phone and name, because a mother and a daughter with one number may come together. Visits
  booked in the salon do not count, so the page does not reveal them.
- The message for the salon is optional, up to 200 characters and folded. The page asks not to write
  about health. It becomes the visit's note.

### The client
- She proves her phone with an SMS code the first time on a device. The device is then remembered for
  6 months from the last visit to the page, with "Wyloguj". No password.
- Same phone and same name (without case and Polish letters): the visit goes to her card. Same phone,
  another name: a new card, and the duplicate search shows the pair to the salon. Several cards that
  fit: the one with the latest visit.
- The page never says whether a number is known, and changes nothing on an existing card except
  consents.
- `manage_clients` can block online booking for a client, with a reason. It counts for every card
  with that phone, and a merged card keeps it. She sees "Umów tę wizytę telefonicznie", and only after the code.
- Promotional SMS consent: unticked, optional, stored with the source online.
- "Twoje wizyty" lists visits booked online from her number, not those booked in the salon, because
  families share numbers.
- She can cancel online until a set time before the start (default 24 h), later by phone (to
  confirm). There is no moving: she cancels and books again (to confirm). It counts as cancelled by
  the client, so the waitlist hint works as usual.
- Under 18: the page says that a parent or guardian has to sign the form in the salon.

### Messages and the salon
- The confirmation goes at once, also in quiet hours, with the link to the visit. The reminder can use
  the same `{link_wizyty}`.
- The confirmation and the reminder of a visit booked online do not need a notification consent, only
  no earlier refusal (a lawyer has to confirm). The page says which messages will come.
- The history of a visit shows "Klientka (online)" for what she did herself.
- In the calendar the visit has a mark "online". "Nowe z internetu" lists new and cancelled online
  visits that nobody has opened yet, for whoever sees everyone's visits. Opening one, or "Oznacz
  wszystkie", takes it off for everyone; a visit cancelled online comes back to the list. A visit
  the salon has closed or cancelled itself is not on it.
- Raporty › "Skąd wizyty": visits booked in the salon and online, with completed, cancelled and
  missed ones, by the day of the visit.
- Settings: Ustawienia › Rezerwacja online (`manage_settings`): on or off (default off), limits, logo,
  colour, welcome text, terms and privacy notice. The page cannot be switched on without both texts,
  or while nothing can be booked. When the last service or person goes offline later, the page stays
  on and asks the client to call. At most 50 SMS codes a day by default (to confirm).
- The logo is a JPEG, PNG or WebP file up to 2 MB. A person has her own switch "Rezerwacja online"
  (`manage_staff`, off by default) and also has to take bookings.

### Before the page opens
- The app is deployed (#9), clients can no longer book in Beautymanago, the security test of the
  public page is done, and a lawyer has checked the privacy notice, terms, data processing agreements
  and the wording of the last button.
- Later: reviews written by clients in the app, several people in one booking, moving online, joining
  the waitlist, add-ons, Google or Apple sign-in, deposits.

## Waitlist
- Replaces the salon's paper notebook: a client who wants a taken time is written down, and the app
  shows who is waiting when a time frees up. Third calendar tab, "Oczekujące (N)", for everyone
  with `manage_own_bookings` or `manage_all_bookings` (also without `cash_desk`). No flag of its own:
  they all see and change the whole list, and booking follows the usual rules.
- Entry: client, one service, optional length, people (none = anyone), dates from–to (default today
  and 4 weeks), weekdays and hours (none = any), a note (not for health information). Status
  waiting, booked or closed. "Po terminie" is worked out from the last date, not stored; such
  entries stay and can be prolonged. Merging clients moves their entries.
- Match: a waiting entry fits a freed time when the date, weekday and person fit and `free_slots`
  has a future start that overlaps the freed time, not before the client's "from" hour and ending by
  her "to" hour. So shifts, blocks, stations and a free gap next to the freed time all count.
- The hint "Na ten termin czekają N osób" is in the visit panel after a cancellation by the client and
  after a move (for the old time), not after a cancellation by the salon. Nothing is stored: opening
  the cancelled visit again computes it again. Longest waiting first; whoever declined this very
  time goes last.
- "Sprawdź terminy" on an entry: her first 5 matching starts in 14 days, at most one per person and
  day.
- Contacts are noted on the entry: offered, no answer, declined, thinking it over, with who and when.
- "Umów" opens the usual visit form filled in; saving the visit and closing the entry is one
  transaction (`waitlist_entry` on `POST bookings/`), so two people cannot book the same entry.
  Cancelling that visit does not put the client back; the panel offers "Dopisz do oczekujących".
- SMS "Zwolniony termin": a manual message with its own template and the offered time as
  variables; it needs the notification consent like any manual message. It holds nothing: the first
  client to call back gets the time. Automatic offers with a "TAK" reply and joining the list online
  come later.

## Main calendar view
- Variant A: staff in columns, built with react-big-calendar resources.
- Day view by default; the user can switch to week (one person) and the app remembers the view,
  the status filter and the hidden people per user, but always opens on today. Switching the
  view changes only the person control; the other controls stay where they are.
- The grid gets the most room (FIX-5, UX-1): tabs, actions and the toolbar fit in two compact
  rows, also at 1366 px with the menu open, and the grid ends at the bottom of the window, so the
  page does not scroll. The status filter is in "Filtry", which names a filter other than all;
  the help for dragging is in the "?" legend. The shown day is large and opens a date picker;
  the month picker column is hidden until somebody shows it, and the main menu can be folded to
  icons (both remembered per person). The month view picks its person in a list, like the other
  views. The app name in the header opens the calendar and reloads its data.
- Tablet in portrait (UXR-2): the main menu starts folded (remembered apart from the wide screen),
  the toolbar is one row with short names, and "Dodaj blokadę", the status filter and the legend are
  in its "…" menu. Five people fit at 820 px; more scroll sideways inside the grid.
- A tap or a click on a free slot opens the same menu ("Nowa wizyta", "Dodaj blokadę") with the
  day, the quarter of an hour and the person filled in; scrolling does not open it.
- A click on a person's column header (day view) opens that day's shift, for whoever may edit
  her schedule; a "no shift" or "outside the schedule" warning in the visit form offers the same
  editor (FIX-6). Shifts and visits are half-open ranges: a visit may end when the shift ends.
- Month view (desktop only, third option next to Dzień / Tydzień): each day lists the people
  working with their visit counts, closed days, time off and whole-team blocks; with one person
  chosen, her hours, visit count and free time ("8–16 · 5 wiz. · wolne 1 h 30"). Clicking a day
  opens its day view; no single visit tiles. The phone has no month view (week strip and date
  picker).
- Day view: one column per person who takes bookings, also without a shift or a visit that day
  (her column is then shaded), with her colour and hours; the "Osoby" filter hides chosen people,
  and people added later show by default. The week view keeps its one-person picker; back in
  the day view the team shows again. The grid runs from the earliest to the latest of the
  opening hours, shifts and visits of the days shown, in whole hours (a normal day 8:00–19:00; a
  20:00–22:00 visit before Christmas makes its day run until 22:00); time outside the opening
  hours or the shift and closed days are shaded; approved time off is hatched and named in the
  column header (day view) or under the date (week view); a line marks the current time.
- Tile: background in the person's colour, a bar in the status colour (blue scheduled, green
  confirmed, grey completed, red cancelled or no-show); text time, client, service, phone and an
  alert icon. Small icons say more without opening the visit (UX-3): past and not checked out, the
  client's first visit, a note, confirmed, checked out; at most three, the most important first,
  one on a short tile, explained in the "?" legend. A completed visit is dimmed, a no-show is a
  clearly red tile, and a cancelled visit is pale and struck through; when a new visit is booked in
  its place, only a strip of it stays on the right (TEST-5). Status filter: all (default), active, completed, cancelled.
- New visit: start times in 5-minute steps at any time of the day (15 when clicking the grid);
  outside the opening hours or the shift it gets the rule 3 warning and needs
  `override_booking_rules`; duration from the service, can be changed; a new client can be added
  inside the form.
- Phone: one person per day, swipe between days, tap to add or open.
- Several devices (about 5) see changes within 15 seconds without reloading (ADR 008). Two edits of
  the same visit: the older one is rejected (409) and the current visit is shown.
- Several services: each item is its own tile in its person's column, with a chain mark and
  "1/2", "2/2"; hover highlights the other tiles of the visit. Any tile opens the whole visit; the
  details panel lists every service (time, person, station, price) and the total. On the phone an
  item in another person's column shows under the tile ("+ pedicure 10:30 u Marty"). Do
  rozliczenia, the client card and SMS name all services.
- Nowa wizyta / Edytuj wizytę: one row per service (service, person, start, duration, station,
  price) and "+ Dodaj usługę". A new row starts when the row above ends, with the same person if
  she does the service, otherwise the first free person who does. Changing a row moves the rows
  below only if they were back to back. Rows can be removed and reordered; warnings show at their
  row; the footer shows the whole visit ("9:00–11:45 · 2 usługi · 300 zł") and stays at the
  bottom of the dialog with "Zapisz wizytę". A row lists
  only its person's services, with "Pokaż wszystkie usługi" for the rest (FIX-2). For a returning client a row
  shows her last completed visit with the service ("ostatnio: 200 zł · 75 min · 14.11"), and
  "Użyj" takes that price and length (UX-4); nothing is filled in on its own. The price is the
  one before discounts, and a free service does not count. Client search
  results show the number of completed visits, to tell two clients with one name apart.
- Booking without dead ends (TEST-1). The form opened from the button has no person: the service
  chooses her (a free one who does it), and a new hour may choose again until the user picks
  someone. The service search also finds services of other people under their own heading, and
  picking one changes the person. An hour can be typed ("9:00", "09:00", "930") and confirmed with
  Enter or Tab. Free-start chips are for the whole visit, one an hour over the day. A day without a
  free start says so and offers the next free day (14 days ahead), other people that day (the
  start closest to the chosen hour) and the waitlist; one tap sets the day, the person and the
  hour. A taken time, also when editing, shows the day's free hours and the same offers (UXR-3). Saving with something missing marks it and goes to the first missing field.
- Drag and drop (desktop day and week view, react-big-calendar `withDragAndDrop`): up or down
  changes the start (5-minute steps), another column changes the person, the bottom edge changes
  the length. The target shows the new time and turns red where rules 1–2 forbid it. A plain move
  saves at once, with a toast "Przeniesiono: … · Cofnij" for 10 seconds. A dialog appears only for
  warnings of rules 3–4 ("Zapisz mimo to" with `override_booking_rules`) or a visit with several
  services ("Przesuń całą wizytę", the default, keeping the gaps, or "Tylko tę usługę"; moving to
  another person moves only that item). A grab cursor and a handle on hover make it easy to
  notice, and the "?" legend explains it. Only scheduled and confirmed visits drag, and
  only for people who may change the visit (`manage_own_bookings` only within her own column).
  A 409 puts the tile back with "Wizyta zmieniła się na innym urządzeniu".
- "Przenieś" in the visit details (every screen size; the only way on a touch screen) opens the
  edit form on the date and time with free starts for the whole visit; the visit's own time counts
  as free. A tile dragged straight sideways keeps its hour.
- Blocks show as hatched tiles in the block's colour in every column they cover, under visits;
  on the phone as a grey row. They do not count in the visit count of the header.
- Variant B (timeline with rows for staff and stations) rejected: react-big-calendar has no resource timeline.
- The calendar reads its columns and shading from `scheduling/calendar/`: opening hours, everyone's
  shifts and approved absences of a date range (the kind only for `edit_all_schedules` and the
  person herself).
