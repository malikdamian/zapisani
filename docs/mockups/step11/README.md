# Mockups: step 11 (care messages and service add-ons)

Clickable mockups for the issues of milestone "Step 11: Care messages and service add-ons". Build the
screens from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names, numbers and the salon are fictional.

| File | Screen | Story |
| --- | --- | --- |
| `Zalecenia.dc.html` | SMS i e-mail › Zalecenia: sets, messages of a set, texts, preview, approving an example | CARE-3 |
| `WizytaZalecenia.dc.html` | The visit panel: add-ons under the service, the section "Zalecenia" in three states | CARE-4, ADD-3 |
| `Dodatki.dc.html` | Usługi › Dodatki: the list and the form | ADD-1 |
| `NowaWizytaDodatki.dc.html` | The visit form: add-ons as chips, a visit that does not fit, "Dodaj bez wydłużania" | ADD-3 |
| `RozliczenieDodatki.dc.html` | Checkout: add-ons under the service, with a karnet, after-care and the thank-you | CARE-4, ADD-5 |

The row "Makieta, wizyta" only switches the sample and is not part of the app. Without a mockup: the
picker of services (as in Usługi › Wzory kart), `care_channel` and `care_send_time` in SMS i e-mail ›
Ustawienia, and add-ons in lists and reports.

`backend/messaging/data/care-examples.pl.json` holds the example sets. The texts come from the example consent forms of step
10 and are neither checked by the salon nor medical advice.

The page header and the side menu are only a frame: keep the app's own grouped menu and module tabs.
Same rules as before: Mantine components, Tabler icons, texts in `pl.json`, dates through `format.ts`,
no sample data in code.
