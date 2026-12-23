# Mockups: step 7 (SMS campaigns)

Clickable mockups for the issues of milestone "Step 7: SMS campaigns". Build the screens from these
files instead of designing them again. Read them the way `docs/mockups/step2-3a/README.md` explains
(markup with `{{holes}}`, `sc-for`, `sc-if`, and the `Component` class with sample data and
behaviour). All names, numbers, prices and the salon are fictional, and the recipient counts are
made up by the script; the real ones come from the `preview` endpoint.

| File | Screen | Story |
| --- | --- | --- |
| `Promocje.dc.html` | SMS i e-mail › Promocje: how many clients agreed, list of campaigns with status, delivered, booked afterwards, cost | CMP-3, CMP-5 (clients without consent) |
| `NowaPromocja.dc.html` | One-page editor: recipients by filters or hand-picked ("Wybrane klientki"), with the reasons for leaving out, text with counter and preview, time, price summary, confirmation | CMP-3 |
| `WynikPromocji.dc.html` | Results of a sent campaign: numbers, clients, sent text, "Użyj jako wzoru" | CMP-4 |

The page header and the side menu are only a frame: keep the app's own grouped menu and module
tabs. Same rules as before: Mantine components, Tabler icons, texts in `pl.json`, dates and
amounts through `format.ts`, no sample data in code.
