# Mockups: step 3b (Calendar+)

Clickable mockups for the issues of milestone "Step 3b: Calendar+". Build the screens from these
files instead of designing them again. Read them the way `docs/mockups/step2-3a/README.md`
explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the `Component` class with sample data
and behaviour). All names, numbers and the salon are fictional. Dragging in `Kalendarz.dc.html`
is shown with a "Pokaż przeciąganie" button; the real calendar uses the drag and drop addon of
react-big-calendar.

| File | Screen | Story |
| --- | --- | --- |
| `NowaWizyta.dc.html` | Nowa wizyta with several services: rows (service, person, start, duration, station, price), "+ Dodaj usługę", chained starts, warnings per row, totals | CAL-8 |
| `Kalendarz.dc.html` | Day view: tiles of a visit with several services (⛓ 1/2), details panel with every service and "Umów ponownie", drag and drop with the hint and "Cofnij", hatched blocks | CAL-9, CAL-10, BLK-2, CAL-11 |
| `TelefonPrzenies.dc.html` | Phone day: other services of the visit under the tile, block rows, "Przenieś wizytę" with free starts for the whole visit | CAL-9, CAL-10, BLK-2 |
| `Blokada.dc.html` | Nowa blokada: kind, name, people or the whole team, time or all day, repeat and end; the "Tylko ten / Ten i następne / Wszystkie" question | BLK-2 |
| `Miesiac.dc.html` | Month view: people working each day with visit counts, time off and team blocks; one person with her hours and free time | CAL-12 |

Same rules as before: Mantine components, Tabler icons, texts in `pl.json`, dates and amounts
through `format.ts`, no sample data in code.
