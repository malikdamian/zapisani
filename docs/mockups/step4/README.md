# Mockups: step 4 (checkout, vouchers and pay)

Clickable mockups for the issues of milestone "Step 4: Checkout, vouchers and pay". Build the
screens from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names and amounts are fictional; the ZUS
and tax amounts in `Wynagrodzenia.dc.html` are illustrative, the real rates come from
`PayrollRates`.

| File | Screen | Story |
| --- | --- | --- |
| `Rozliczenie.dc.html` | Checkout modal from the visit panel: items, discounts, free items, payment methods, split, voucher, change | CHK-2 |
| `DoRozliczenia.dc.html` | Kalendarz › Do rozliczenia: bulk closing of past visits | CHK-4 |
| `Vouchery.dc.html` | Vouchery module: totals, list, details with history, sell modal | VCH-1 |
| `Wynagrodzenia.dc.html` | Wynagrodzenia module: month table, calculation per person, correction, approve | PAY-2 |
| `MojeZarobki.dc.html` | Moje zarobki on a phone: current month so far and approved months | PAY-3 |
| `Raporty.dc.html` | Raporty module: per person, per service, payments and VAT | REP-1 |

Same rules as before: Mantine components, Tabler icons, texts in `pl.json`, amounts through
`format.ts`, no sample data in code.
