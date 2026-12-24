# Mockups: step 10 (consent forms and treatment records)

Clickable mockups for the issues of milestone "Step 10: Consent forms and treatment records". Build
the screens from these files instead of designing them again. Read them the way
`docs/mockups/step2-3a/README.md` explains (markup with `{{holes}}`, `sc-for`, `sc-if`, and the
`Component` class with sample data and behaviour). All names, numbers and the salon are fictional.

| File | Screen | Story |
| --- | --- | --- |
| `WzoryKart.dc.html` | Usługi › Wzory kart: list, editor, approving an example, services | TRT-2 |
| `ZapisZabiegu.dc.html` | Treatment record: settings, "Skopiuj z poprzedniego", products, reaction, earlier records | TRT-7 |
| `KartaKlientki.dc.html` | The client's screen on the salon's device: start, previous form, questions, statements, signature, PIN | TRT-4 |
| `KartaNaTelefonie.dc.html` | The same screen on the client's own phone, without the PIN | TRT-4, TRT-6 |
| `KartaNiepelnoletnia.dc.html` | A client under 18: the age question, the parent's part, two signatures | TRT-4 |
| `WizytaKarta.dc.html` | The form in the visit panel and on the tile, the answers to check, the dialog with the two ways to sign | TRT-5, TRT-6 |

`KartaKlientki` and `KartaNaTelefonie` differ only in the constant `HERE`: it is one responsive
screen. Buttons that start with "Makieta:" and the row "Makieta, stan karty" only switch the sample
and are not part of the app. The QR code is a drawing. Without a mockup: the common part, the PIN
and the retention time in Ustawienia, record templates in the editor, and the section on the client
card.

`backend/treatments/data/example-forms.pl.json` holds the example texts in the format of ADR 013. They come from general
articles and are neither medical nor legal advice: the salon and a lawyer check them before anyone
signs. In a question `flag` is the answer that needs attention; "nie wiem" on such a question
always does.

The page header and the side menu are only a frame: keep the app's own grouped menu and module
tabs. The client's screen has no menu at all. Same rules as before: Mantine components, Tabler
icons, texts in `pl.json`, dates through `format.ts`, no sample data in code.
