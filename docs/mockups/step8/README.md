# Mockups: step 8 (karnety)

Clickable mockups for the issues of milestone "Step 8: Karnety (prepaid series)". Build the screens
from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names, prices and the salon are fictional.

| File | Screen | Story |
| --- | --- | --- |
| `Karnety.dc.html` | Vouchery i karnety › Karnety: filters, treatments left, side panel with the history, "Zakończ" with a refund | PKG-3, PKG-6 |
| `SprzedajKarnet.dc.html` | Selling a karnet: kind, number, price, end date, the whole price or a first instalment | PKG-3 |
| `RozliczenieKarnet.dc.html` | Checkout with a karnet: covered service, treatment number, instalment owed | PKG-4 |

Without a mockup: Usługi › Karnety (a table and a form like the price list), the line in the visit
form and panel, and the section on the client card. Use the treatment dots from `Karnety.dc.html`
there. In the checkout mockup keep the app's current checkout layout and add only what is new.

The page header and the side menu are only a frame: keep the app's own grouped menu and module
tabs. The dots are decoration; the text next to them says the same. On a phone the list becomes
cards and the side panel a full-screen sheet. Same rules as before: Mantine components, Tabler
icons, texts in `pl.json`, dates and amounts through `format.ts`, no sample data in code.
