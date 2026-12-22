# Mockups: step 6 (waitlist)

Clickable mockups for the issues of milestone "Step 6: Waitlist". Build the screens from these
files instead of designing them again. Read them the way `docs/mockups/step2-3a/README.md`
explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the `Component` class with sample data
and behaviour). All names, numbers and the salon are fictional.

| File | Screen | Story |
| --- | --- | --- |
| `Oczekujace.dc.html` | Kalendarz › Oczekujące: list, filters, "Po terminie", row menu with the result of a call, bulk "Zdejmij z listy", "Sprawdź terminy" | WL-2, WL-3 (free times) |
| `Dopisz.dc.html` | "Dopisz do listy oczekujących": the form, filled in from the new visit form, with a one-line summary | WL-2 |
| `ZwolnionyTermin.dc.html` | Visit panel after a cancellation: who is waiting for the freed time, "Umów", phone, SMS window, result of a call | WL-3, WL-4 (SMS) |
| `TelefonOczekujace.dc.html` | The list on a phone (390 px) with the actions sheet | WL-2, WL-3 |

The page header and the side menu are only a frame: keep the app's own calendar header (tabs,
actions and toolbar in two compact rows) and its grouped menu. Same rules as before: Mantine
components, Tabler icons, texts in `pl.json`, dates through `format.ts`, no sample data in code.
