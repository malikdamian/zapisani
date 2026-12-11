# Mockups: steps 2 and 3a (clients and calendar)

Clickable mockups agreed with the salon owner for issues #86–#99. Build the screens from these
files instead of designing them again: layout, Polish copy, states, colours and interactions are
the reference. All names, phone numbers and visits are fictional sample data.

| File | Screen | Issues |
| --- | --- | --- |
| `Klienci.dc.html` | Klienci list: search, filter chips, multi-select bulk bar | #88 (CLI-2) |
| `Karta.dc.html` | Client card: alert, counters, tabs Dane i zgody / Wizyty / Historia zmian | #89 (CLI-3), #98 (CAL-7) |
| `ImportKlientow.dc.html` | Ustawienia → Import: preview of the Beautymanago client export | #90 (CLI-4) |
| `Kalendarz.dc.html` | Day view with staff columns, status filter, visit details panel, cancel reasons, quick search in the header | #93 (CAL-2), #95 (CAL-4), #98 (CAL-7) |
| `NowaWizyta.dc.html` | New visit modal: client search, inline new client, service search, live conflicts, override | #94 (CAL-3) |
| `KalendarzTelefon.dc.html` | Calendar on a phone (390 px): day strip, person picker, free gaps, details sheet | #96 (CAL-5) |

## How to read the files
They are Design Component files from the design tool, not app code, and they do not run on
their own (`support.js` is the tool's runtime). Read them as annotated HTML:

- The markup between `<x-dc>` tags is the screen. Inline styles give sizes, spacing and colours.
- `{{name}}` is a value computed in the `renderVals()` method of the `Component` class at the
  bottom of the file. `<sc-for list="{{rows}}" as="r">` repeats its content for each item;
  `<sc-if value="{{flag}}">` shows its content only when the value is true.
- The `Component` class holds the sample data and the behaviour (filters, status changes, the
  conflict checks in the new visit form). Its logic shows the intended behaviour; the real rules
  live in the API (`docs/DECISIONS.md`, conflict rules 1–5).
- Links between files (`href="NowaWizyta.dc.html"`) show the navigation between screens.

## What to translate, and what not
- Build with Mantine components and the app's existing layout, theme and `format.ts`; match the
  mockup's structure and copy, not its exact pixel values. The mockup colours (primary
  `#0f5f57`, light `#cfe6e1`, background `#f5f5f2`) stand for the app theme in
  `frontend/src/theme.ts` (`brand.7` `#0f5f59`, `brand.1`, `--app-background` `#f6f6f3`): use the
  theme, never the mockup hex values.
- Status colours: scheduled blue, confirmed green, completed grey, cancelled and no-show red.
- Icons and symbols drawn inline in the mockups (warning triangle, phone, search, "+", "×",
  "‹ ›") become Tabler icons, as AGENTS.md requires.
- Texts go to `pl.json`; sample data stays out of the code and fixtures.
