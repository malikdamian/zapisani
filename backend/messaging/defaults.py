# ruff: noqa: RUF001
"""The texts a new business starts with. Plain data, so migrations can import it.

SMS texts are the mockup's (docs/mockups/step5/Szablony.dc.html). E-mail texts are drafts the
salon still has to confirm; the app adds the salon's name, address and phone under each e-mail.
"""

DEFAULT_TEMPLATES: list[dict[str, str]] = [
    {
        "kind": "reminder",
        "channel": "sms",
        "subject": "",
        "text": (
            "Dzień dobry {imie}! Przypominamy o wizycie {data} o {godzina}: {usluga}. "
            "Zmiana terminu: {telefon_salonu}. {salon}"
        ),
    },
    {
        "kind": "reminder",
        "channel": "email",
        "subject": "Przypomnienie o wizycie {data} o {godzina}",
        "text": (
            "Dzień dobry {imie}!\n\n"
            "Przypominamy o Twojej wizycie: {data} o {godzina} – {usluga}, "
            "wykonuje {pracownica}.\n\n"
            "Jeśli chcesz zmienić termin albo odwołać wizytę, zadzwoń do nas: "
            "{telefon_salonu}.\n\n"
            "Do zobaczenia!\n"
            "Zespół {salon}"
        ),
    },
    {
        "kind": "after_visit",
        "channel": "sms",
        "subject": "",
        "text": (
            "Dziękujemy za wizytę, {imie}! Będzie nam miło, jeśli zostawisz opinię: "
            "{link_opinii} {salon}"
        ),
    },
    {
        "kind": "after_visit",
        "channel": "email",
        "subject": "Dziękujemy za wizytę",
        "text": (
            "Dzień dobry {imie}!\n\n"
            "Dziękujemy za wizytę ({usluga}). Mamy nadzieję, że efekt Ci się podoba.\n\n"
            "Będzie nam bardzo miło, jeśli zostawisz opinię w Google – to zajmie tylko chwilę: "
            "{link_opinii}\n\n"
            "Do zobaczenia!\n"
            "Zespół {salon}"
        ),
    },
    {
        "kind": "moved",
        "channel": "sms",
        "subject": "",
        "text": (
            "{imie}, Twoja wizyta ({usluga}) została przeniesiona na {data} o {godzina}. "
            "Pytania: {telefon_salonu}. {salon}"
        ),
    },
    {
        "kind": "moved",
        "channel": "email",
        "subject": "Nowy termin wizyty: {data} o {godzina}",
        "text": (
            "Dzień dobry {imie}!\n\n"
            "Twoja wizyta ({usluga}) została przeniesiona. Nowy termin: {data} o {godzina}, "
            "wykonuje {pracownica}.\n\n"
            "Jeśli ten termin Ci nie pasuje, zadzwoń do nas: {telefon_salonu}.\n\n"
            "Zespół {salon}"
        ),
    },
    {
        "kind": "cancelled",
        "channel": "sms",
        "subject": "",
        "text": (
            "{imie}, przepraszamy, musimy odwołać wizytę {data} o {godzina}. "
            "Prosimy o kontakt: {telefon_salonu}. {salon}"
        ),
    },
    {
        "kind": "cancelled",
        "channel": "email",
        "subject": "Odwołana wizyta {data} o {godzina}",
        "text": (
            "Dzień dobry {imie}!\n\n"
            "Bardzo przepraszamy, ale musimy odwołać Twoją wizytę {data} o {godzina} "
            "({usluga}).\n\n"
            "Zadzwoń do nas, a znajdziemy dla Ciebie nowy termin: {telefon_salonu}.\n\n"
            "Przepraszamy za kłopot.\n"
            "Zespół {salon}"
        ),
    },
    {
        "kind": "confirmation",
        "channel": "sms",
        "subject": "",
        "text": "{imie}, potwierdzamy wizytę {data} o {godzina}: {usluga}. {salon}, {adres_salonu}",
    },
    {
        "kind": "confirmation",
        "channel": "email",
        "subject": "Potwierdzenie wizyty {data} o {godzina}",
        "text": (
            "Dzień dobry {imie}!\n\n"
            "Potwierdzamy Twoją wizytę: {data} o {godzina} – {usluga}, wykonuje {pracownica}.\n"
            "Adres: {adres_salonu}\n\n"
            "Jeśli coś się zmieni, zadzwoń do nas: {telefon_salonu}.\n\n"
            "Do zobaczenia!\n"
            "Zespół {salon}"
        ),
    },
    # For the waitlist, and only by SMS: the first client to call back gets the time.
    {
        "kind": "freed_time",
        "channel": "sms",
        "subject": "",
        "text": (
            "{imie}, zwolnił się termin: {data} o {godzina}, {usluga}. "
            "Jeśli pasuje, prosimy o telefon: {telefon_salonu}."
        ),
    },
    # The app adds the line about resigning (campaigns.campaign_text).
    {
        "kind": "return_visit",
        "channel": "sms",
        "subject": "",
        "text": (
            "{imie}, zbliża się czas na kolejną wizytę: {usluga}. Zapraszamy do zapisów! {salon}"
        ),
    },
]
