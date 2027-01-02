# Mockups: step 12 (online booking)

Clickable mockups of the public booking page for the issues of milestone "Step 12: Online booking".
Build the screens from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names, numbers and the salon are fictional.

| File | `start` | Screen | Story |
| --- | --- | --- | --- |
| `Rezerwacja.dc.html` | `start` | Services, several at once, with the total | ONL-8 |
| | `time` | Person, week and hours on one screen | ONL-8 |
| | `taken` | Somebody took the hour a moment earlier | ONL-9 |
| | `data` | Name, phone, message for the salon, marketing consent | ONL-9 |
| | `known` | The same step on a remembered phone: no form, no code, "To nie ja, wyloguj" | ONL-9 |
| | `code` | The code from the SMS and "Zapamiętaj mnie na tym telefonie" | ONL-9 |
| | `done` | Confirmation | ONL-9 |
| | `blocked` | A client who has to call the salon | ONL-9 |
| `Wizyty.dc.html` | `list` | "Twoje wizyty" with "Wyloguj" | ONL-10 |
| | `ask`, `off` | Cancelling, also from the link in the SMS | ONL-10 |
| | `out` | After logging out | ONL-10 |

`start` is the property that opens a file at a given screen. With `wide` the booking page shows its
desktop layout, with the summary on the right (1180 px).

The circles with initials are for people without a photo; a photo replaces the initial (ONL-13).
"SD" stands for the salon's logo. The colour comes from the salon's settings.

The texts in `frontend/booking/locales/pl.json` are newer than those in the mockups: shorter and
without "przez internet" (#465). The step counter is "krok 2 z 4" for a new client and "krok 2 z 3"
on a remembered phone.

Without a mockup: Ustawienia › Rezerwacja online (ONL-3), "Nowe z internetu" (ONL-11) and logging in
to "Twoje wizyty" on a new phone, which uses the phone field and the `code` screen.

This is a page of its own, without the staff app's menu and header. Same rules as before: Mantine
components, Tabler icons, texts in `pl.json`, dates through `format.ts`, no sample data in code.
