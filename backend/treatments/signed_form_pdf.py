"""The PDF of a signed form (TRT-3), made only from the frozen copy and the signatures."""

import datetime as dt
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models.fields.files import FieldFile
from django.utils import timezone, translation
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import pgettext
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from .blocks import HEALTH_CONSENT, AdviceTime, Block, BlockType, Signer
from .models import GuardianRole, SignedForm

# Inter, the font of the app, as static files with Latin and Cyrillic letters.
FONTS = Path(__file__).parent / "data" / "fonts"
MARGIN = 18
LINE = 5
BOX = 3.6
SIGNATURE_WIDTH, SIGNATURE_HEIGHT = 75, 28


class _Pdf(FPDF):
    def __init__(self, checksum: str) -> None:
        super().__init__(format="A4")
        self.checksum = checksum
        self.add_font("Inter", "", FONTS / "Inter-Regular.ttf")
        self.add_font("Inter", "B", FONTS / "Inter-Bold.ttf")
        self.set_margins(MARGIN, MARGIN)
        self.c_margin = 0
        self.set_auto_page_break(True, margin=MARGIN + 4)

    def footer(self) -> None:
        self.set_y(-MARGIN)
        self.set_font("Inter", "", 7)
        self.set_text_color(95)
        self.cell(0, 4, _("Checksum (SHA-256): %(sum)s") % {"sum": self.checksum})
        self.set_x(MARGIN)
        self.cell(0, 4, f"{self.page_no()}/{{nb}}", align="R")
        self.set_text_color(0)

    def text_line(self, text: str, size: float = 10, bold: bool = False, gap: float = 1.5) -> None:
        self.set_font("Inter", "B" if bold else "", size)
        self.multi_cell(0, size * LINE / 10, text, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(gap)

    def heading(self, text: str) -> None:
        # Not alone at the bottom of a page.
        if self.will_page_break(20):
            self.add_page()
        self.ln(2)
        self.text_line(text, 11.5, bold=True)

    def statement(self, text: str, ticked: bool) -> None:
        self.set_font("Inter", "", 10)
        if self.will_page_break(LINE * 2):
            self.add_page()
        x, y = MARGIN, self.get_y() + (LINE - BOX) / 2
        self.rect(x, y, BOX, BOX)
        if ticked:
            self.set_line_width(0.5)
            self.polyline(
                [
                    (x + 0.7, y + 1.9),
                    (x + 1.5, y + 2.8),
                    (x + 3.0, y + 0.8),
                ]
            )
            self.set_line_width(0.2)
        self.set_left_margin(MARGIN + BOX + 2.5)
        self.set_x(MARGIN + BOX + 2.5)
        self.multi_cell(0, LINE, text, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_left_margin(MARGIN)
        self.set_x(MARGIN)
        self.ln(1.5)


def _day(day: dt.date) -> str:
    return date_format(day, "j E Y")


def _answer(given: dict[str, str]) -> str:
    text = {
        "yes": pgettext("answer", "Yes"),
        "no": pgettext("answer", "No"),
        "unknown": pgettext("answer", "I don't know"),
    }[given["answer"]]
    return f"{text}: {given['details']}" if given["details"] else text


def _blocks(pdf: _Pdf, blocks: list[Block], copy: dict[str, Any], minor: bool) -> None:
    ticked = set(copy["ticked"])
    asked: list[Block] = []

    def write_questions() -> None:
        if not asked:
            return
        pdf.set_font("Inter", "", 10)
        with pdf.table(
            col_widths=(65, 35),
            borders_layout="HORIZONTAL_LINES",
            first_row_as_headings=False,
            line_height=LINE,
            padding=(1, 3, 1, 0),
            text_align="LEFT",
            v_align="TOP",
        ) as table:
            for question in asked:
                row = table.row()
                row.cell(question["text"])
                row.cell(_answer(copy["answers"][question["id"]]))
        pdf.ln(3)
        asked.clear()

    for block in blocks:
        if block["type"] == BlockType.QUESTION:
            asked.append(block)
            continue
        write_questions()
        if block["type"] == BlockType.TEXT:
            if block["title"]:
                pdf.heading(block["title"])
            pdf.text_line(block["text"])
        elif block["type"] == BlockType.ADVICE:
            before = block["when"] == AdviceTime.BEFORE
            pdf.heading(_("Before the treatment") if before else _("After the treatment"))
            for item in block["items"]:
                pdf.text_line(f"• {item}", gap=0.5)
            pdf.ln(1.5)
        elif block["type"] == BlockType.STATEMENT:
            # Statements that were not on this client's screen.
            for_guardian = block["signer"] == Signer.GUARDIAN
            replaced = minor and block["id"] == HEALTH_CONSENT and block["id"] not in ticked
            if (for_guardian and not minor) or replaced:
                continue
            text = block["text"]
            if for_guardian:
                text = _("Parent or guardian: %(text)s") % {"text": text}
            pdf.statement(text, block["id"] in ticked)
    write_questions()


def _signature(pdf: _Pdf, label: str, image: FieldFile) -> None:
    if pdf.will_page_break(SIGNATURE_HEIGHT + 12):
        pdf.add_page()
    pdf.text_line(label, gap=1)
    top = pdf.get_y()
    with image.open("rb") as file:
        pdf.image(
            file.read(),
            x=MARGIN,
            y=top,
            w=SIGNATURE_WIDTH,
            h=SIGNATURE_HEIGHT,
            keep_aspect_ratio=True,
        )
    pdf.set_y(top + SIGNATURE_HEIGHT)
    pdf.line(MARGIN, pdf.get_y(), MARGIN + SIGNATURE_WIDTH, pdf.get_y())
    pdf.ln(4)


def render(form: SignedForm) -> bytes:
    with translation.override(settings.LANGUAGE_CODE):
        return _render(form)


def _render(form: SignedForm) -> bytes:
    copy = form.content
    client = copy["client"]
    signed_at = timezone.localtime(form.signed_at)
    pdf = _Pdf(form.content_hash)
    pdf.set_title(copy["form"]["name"])
    pdf.set_author(copy["salon"])
    pdf.set_creation_date(signed_at)
    pdf.add_page()
    pdf.text_line(copy["salon"], 9, gap=0.5)
    pdf.text_line(copy["form"]["name"], 17, bold=True)

    lines = [
        (_("Client"), client["name"]),
        (_("Treatment"), ", ".join(copy["treatments"])),
        (_("Signed"), date_format(signed_at, "j E Y, H:i")),
        (_("Form version"), str(copy["form"]["version"])),
    ]
    if client["birth_date"]:
        lines.insert(1, (_("Date of birth"), _day(dt.date.fromisoformat(client["birth_date"]))))
    elif client["said_adult"] is not None:
        answer = pgettext("answer", "Yes") if client["said_adult"] else pgettext("answer", "No")
        lines.insert(1, (_("18 or older, as the client answered"), answer))
    if form.previous is not None:
        lines.append((_("Answers started from the form of"), _day(form.previous.signed_on)))
    for label, value in lines:
        pdf.text_line(f"{label}: {value}", gap=0.3)
    pdf.ln(3)

    _blocks(pdf, copy["blocks"], copy, form.is_minor)
    pdf.heading(_("Personal data and consents"))
    _blocks(pdf, copy["common"], copy, form.is_minor)

    pdf.ln(3)
    _signature(
        pdf, _("Signature of the client: %(name)s") % {"name": client["name"]}, form.signature
    )
    if form.is_minor:
        label = f"{GuardianRole(form.guardian_role).label}: {form.guardian_name}"
        _signature(pdf, label, form.guardian_signature)
    return bytes(pdf.output())


def stored_pdf(form: SignedForm) -> SignedForm:
    """Makes the PDF once; a database trigger refuses to replace it."""
    with transaction.atomic():
        form = SignedForm.objects.select_for_update().get(pk=form.pk)
        if not form.pdf:
            form.pdf.save("", ContentFile(render(form)), save=False)
            # A file made from the same data is not a change for the history.
            SignedForm.objects.filter(pk=form.pk).update(pdf=form.pdf.name)
    return form
