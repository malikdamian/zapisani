# Mockups: step 5 (SMS and e-mail)

Clickable mockups for the issues of milestone "Step 5: SMS and e-mail". Build the screens from
these files instead of designing them again. Read them the way `docs/mockups/step2-3a/README.md`
explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the `Component` class with sample data
and behaviour). All names, numbers, the salon and the review link are fictional. The character
counter in `Szablony.dc.html` and `Wizyta.dc.html` shows the intended rules (GSM-7 160/153,
otherwise 70/67, Polish letters replaced first); the real rules live in the backend.

| File | Screen | Story |
| --- | --- | --- |
| `Wiadomosci.dc.html` | SMS i e-mail › Wiadomości: month summary, filters, log with statuses, row details, resend and cancel | MSG-6 |
| `Szablony.dc.html` | SMS i e-mail › Szablony: kinds, SMS and e-mail tabs, editor with variables, counter, warnings, phone preview, test send | MSG-3, MSG-7 |
| `Ustawienia.dc.html` | SMS i e-mail › Ustawienia: reminder timing with an example, after-visit mode, quiet hours, without Polish letters, sender and salon data, connections | MSG-3, MSG-4 |
| `Wizyta.dc.html` | Visit panel "Wiadomości": reminder status, after-visit message with send now or skip, manual SMS window | MSG-4, MSG-5 |

Same rules as before: Mantine components, Tabler icons, texts in `pl.json`, dates and amounts
through `format.ts`, no sample data in code.
