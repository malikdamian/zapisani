# ADR 009: Checkout writes revenue entries

Status: accepted (2026-12-12)

## Context
Finance (Stage 0) reads revenue from `Revenue` entries: Przychody, Kasa and its day close, the
dashboard and the XLSX exports all sum them. Until step 4 the front desk typed them in. Step 4
adds checkout (`Sale` with items and payments), and every closed visit must show up in Finance
and in today's cash box without typing it again.

Options:
1. Finance reads sales directly: every Finance query sums manual `Revenue` plus sale payments.
2. Checkout writes `Revenue` entries linked to the sale; Finance keeps reading only `Revenue`.

## Decision
Option 2. Saving a sale creates one `Revenue` entry per revenue source and payment method, with a
`sale` foreign key, dated on the sale's day and with "Kto przyjął" from the sale:
- services → Zabiegi, products → Sprzedaż kosmetyków (with the purchase cost), vouchers sold →
  Sprzedaż voucherów. Sources are found by a `system_key`, not by name.
- A payment that covers items of several sources is split in proportion to the items' prices;
  the rounding cent goes to the largest part.
- Voucher payments create nothing (the voucher's revenue was counted when it was sold); free
  items create nothing.

Linked entries are read-only in Finance and show "Z rozliczenia wizyty" with a link. Voiding a
sale archives its entries; correcting a sale is void + new sale, never an edit of the entries.
Both happen in one transaction with the sale.

## Consequences
- Przychody, Kasa, the day close, the dashboard and exports keep working unchanged, and manual
  entries (trainings, months before the switch-over) sit next to sale entries.
- Revenue exists twice in a sense (sale and entry), so the link must never break: entries with a
  `sale` cannot be edited or archived on their own, and a check in tests compares sale totals
  with their entries for every payment method.
- VAT stays on the sale items; `Revenue` keeps holding gross amounts only, as decided for Finance.
- A closed cash day blocks sales on it, as it blocks other entries.
