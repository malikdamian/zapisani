# ADR 012: Using a karnet is a payment bound to one treatment

Status: proposed (2026-12-23)

## Context
A client pays for a series up front and uses it treatment by treatment. Each visit must take
exactly one treatment, pay the commission and show in the reports, but the money was already
counted when the karnet was paid for. Checkout has items, payments and vouchers (ADR 009).

Options:
1. Make the service free at checkout and count the use elsewhere. Free items earn no commission by
   default and look like gifts in the reports.
2. Treat a karnet as a voucher with a money balance. A price rise or a discount would then change
   how many treatments are left.
3. Add a payment method `package`, where one payment covers one service item and is linked to one
   use of the karnet.

## Decision
Option 3.
- `SalePayment` with the method `package` points to one service `SaleItem` and one `PackageUse`. Its
  amount equals the item's price.
- The item's price is the value of one treatment: (price - values already used) / treatments left,
  rounded to 0.01. The last treatment takes the remainder. The item's list price is the same
  amount, so it has no discount.
- No-shows and corrections are `PackageUse` rows without a payment.
- Money for a karnet is a `SaleItem` of the kind `package`: the whole price or an instalment.
- Payments by karnet create no `Revenue`. The remaining payments are split only between the items a
  karnet does not cover.
- The use, the payment and the sale are saved in one transaction, after locking the karnet.

## Consequences
- Commission and the reports by person and by service read the item's price and need no exception.
- Sums that mean money received (payments report, what a client spent) must leave out the method
  `package`, as they leave out vouchers.
- The limit of two payment methods counts only the other methods.
- Voiding a sale cancels its uses, so the treatment comes back without a separate correction.
