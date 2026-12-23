# Mockups: step 9 (time for the next visit)

Clickable mockups for the issues of milestone "Step 9: Time for the next visit". Build the screens
from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names, numbers and the salon are fictional.

| File | Screen | Story |
| --- | --- | --- |
| `CzasNaWizyte.dc.html` | Klienci › Czas na wizytę: filters, last service, return date, SMS state, "Umów", "Wyślij SMS", "Pomiń" and "Przypomnij za tydzień" with "Cofnij" | RET-4, RET-6 (SMS) |
| `UmowPonownie.dc.html` | "Umów ponownie" with the suggested day above the date picker | RET-2 |
| `UstawieniaPowrotow.dc.html` | The SMS: switch, days before, hour, text with counter and preview, how many services have an interval | RET-6 |

"Umów ponownie" stays a dialog, as today. The settings screen shows everything on one page; in the
app the switch, days and hour go to SMS i e-mail › Ustawienia and the text to Szablony. The checkbox
"Makieta: …" only switches the sample and is not part of the app. Without a mockup: the field in the
service form and in the bulk edit, which look like the fields next to them.

The page header and the side menu are only a frame: keep the app's own grouped menu and module
tabs. On a phone the list becomes cards. Same rules as before: Mantine components, Tabler icons,
texts in `pl.json`, dates through `format.ts`, no sample data in code.
