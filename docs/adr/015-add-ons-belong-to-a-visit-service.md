# ADR 015: Add-ons belong to a service of the visit

Status: proposed (2026-12-25)

## Context
The salon sells extras together with a treatment, for example an LED lamp after RF. An extra has its
own price and may make the visit longer. The same person does it at the same station, right after or
during the treatment. Conflicts are checked by the database for each `BookingItem` (ADR 003), and a
karnet or a service voucher pays for a `SaleItem` of the kind `service` (ADR 012).

Options:
1. Make an extra a normal `Service` and book it as another `BookingItem`. It would need its own person,
   station and time, could be booked alone, and would count as another service in the reports.
2. Only raise the price and the length of the service. Nobody would see what was sold, and a karnet
   would cover the extra as well.
3. Separate models: `AddOn` for the list and `BookingItemAddOn` for the extras of one visit service.

## Decision
Option 3.
- `BookingItemAddOn` points to a `BookingItem` and copies the name, the price and the minutes.
- The time of the `BookingItem` already includes the minutes of its add-ons. "Dodaj bez wydłużania"
  stores 0 minutes.
- `BookingItem.price` stays the price of the service alone. One shared function adds the add-ons to the
  total of a visit.
- At checkout an add-on is a `SaleItem` of the new kind `addon`, linked to its `BookingItemAddOn`. Its
  person and commission rate are those of the service.

## Consequences
- The conflict rules and the constraints in the database do not change.
- Karnety and service vouchers match only the kind `service`, so they never pay for an add-on.
- Every place that sums or lists sale items has to know the new kind: checkout, bulk closing, revenue,
  commission, payroll, reports, what a client spent and the copy of her data.
- An add-on cannot have another person or station than its service. If the salon needs that, it books
  a normal service.
