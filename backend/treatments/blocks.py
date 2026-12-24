"""The content of a form: a list of blocks (ADR 013). Checked on every save, so whatever reads a
version can rely on its shape."""

import re
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from django.db import models
from django.utils.translation import gettext as _
from django.utils.translation import pgettext, pgettext_lazy
from rest_framework.exceptions import ValidationError

from .models import FormKind

Block = dict[str, Any]

MAX_BLOCKS = 100
MAX_ITEMS = 30
LONG_TEXT = 4000
SHORT_TEXT = 500
LABEL = 100
UNIT = 20

PLACEHOLDERS = (
    "salon",
    "adres_salonu",
    "telefon_salonu",
    "zabieg",
    "okres_przechowywania",
)

# The statements that allow storing health information. Signing depends on them, so the common part
# always has both and they are always required.
HEALTH_CONSENT = "health_data"
GUARDIAN_HEALTH_CONSENT = "guardian_health_data"

# The parts of a block where placeholders are filled in.
FILLED_TEXTS = ("title", "text", "details", "items")

_ID = re.compile(r"[a-z0-9_]{1,50}")
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


class BlockType(models.TextChoices):
    TEXT = "text", pgettext_lazy("form block", "Text")
    QUESTION = "question", pgettext_lazy("form block", "Question")
    ADVICE = "advice", pgettext_lazy("form block", "Advice")
    STATEMENT = "statement", pgettext_lazy("form block", "Statement")
    FIELD = "field", pgettext_lazy("form block", "Field")


class Flag(models.TextChoices):
    """The answer that needs attention. "Don't know" then needs it too."""

    YES = "yes", "Yes"
    NO = "no", "No"


class AdviceTime(models.TextChoices):
    BEFORE = "before", "Before the treatment"
    AFTER = "after", "After the treatment"


class Signer(models.TextChoices):
    CLIENT = "client", "The client"
    GUARDIAN = "guardian", "A parent or legal guardian of a client under 18"


class FieldValue(models.TextChoices):
    NUMBER = "number", "Number"
    TEXT = "text", "Text"
    CHOICE = "choice", "One of the choices"


ALLOWED = {
    FormKind.COMMON: (BlockType.TEXT, BlockType.STATEMENT),
    FormKind.CONSENT: (
        BlockType.TEXT,
        BlockType.QUESTION,
        BlockType.ADVICE,
        BlockType.STATEMENT,
    ),
    FormKind.RECORD: (BlockType.FIELD,),
}


class BlockProblem(Exception):
    """What is wrong with one block, for the person who edits the form."""


def _text(block: Block, key: str, limit: int, problem: str) -> str:
    """A text that must be there."""
    value = _optional(block, key, limit)
    if value is None:
        raise BlockProblem(problem)
    return value


def _optional(block: Block, key: str, limit: int) -> str | None:
    value = block.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise BlockProblem(_("The text is not valid."))
    value = value.strip()
    if len(value) > limit:
        raise BlockProblem(_("The text can have up to %(limit)s characters.") % {"limit": limit})
    unknown = [name for name in _PLACEHOLDER.findall(value) if name not in PLACEHOLDERS]
    if unknown:
        raise BlockProblem(
            _("{%(name)s} is not known. Use: %(known)s.")
            % {"name": unknown[0], "known": ", ".join(f"{{{name}}}" for name in PLACEHOLDERS)}
        )
    return value or None


def _texts(block: Block, key: str, limit: int) -> list[str]:
    values = block.get(key) or []
    if not isinstance(values, list):
        raise BlockProblem(_("The text is not valid."))
    if len(values) > MAX_ITEMS:
        raise BlockProblem(_("There can be up to %(limit)s items.") % {"limit": MAX_ITEMS})
    texts = [_optional({key: value}, key, limit) for value in values]
    return [text for text in texts if text is not None]


def _choice(block: Block, key: str, choices: type[models.TextChoices], default: str) -> str:
    value = block.get(key, default)
    if value not in choices.values:
        raise BlockProblem(_("Choose one of the options."))
    return str(value)


def _flag(block: Block, key: str) -> bool:
    value = block.get(key, False)
    if not isinstance(value, bool):
        raise BlockProblem(_("Choose one of the options."))
    return value


def _clean_text(block: Block) -> Block:
    return {
        "title": _optional(block, "title", LABEL),
        "text": _text(block, "text", LONG_TEXT, _("Enter the text.")),
    }


def _clean_question(block: Block) -> Block:
    flag = block.get("flag")
    return {
        "text": _text(block, "text", SHORT_TEXT, _("Enter the question.")),
        "details": _optional(block, "details", SHORT_TEXT),
        "flag": None if flag is None else _choice(block, "flag", Flag, Flag.YES),
    }


def _clean_advice(block: Block) -> Block:
    items = _texts(block, "items", SHORT_TEXT)
    if not items:
        raise BlockProblem(_("Add at least one piece of advice."))
    return {"when": _choice(block, "when", AdviceTime, AdviceTime.AFTER), "items": items}


def _clean_statement(block: Block) -> Block:
    return {
        "text": _text(block, "text", LONG_TEXT, _("Enter the statement.")),
        "required": _flag(block, "required"),
        "signer": _choice(block, "signer", Signer, Signer.CLIENT),
    }


def _clean_field(block: Block) -> Block:
    value = _choice(block, "value", FieldValue, FieldValue.TEXT)
    choices = _texts(block, "choices", LABEL) if value == FieldValue.CHOICE else []
    if value == FieldValue.CHOICE and len(choices) < 2:
        raise BlockProblem(_("Add at least two choices."))
    if len(set(choices)) != len(choices):
        raise BlockProblem(_("Every choice can be on the list once."))
    return {
        "label": _text(block, "label", LABEL, _("Enter the name.")),
        "value": value,
        "unit": _optional(block, "unit", UNIT) if value == FieldValue.NUMBER else None,
        "choices": choices,
        "required": _flag(block, "required"),
        "match": _flag(block, "match"),
    }


CLEANERS: dict[str, Callable[[Block], Block]] = {
    BlockType.TEXT: _clean_text,
    BlockType.QUESTION: _clean_question,
    BlockType.ADVICE: _clean_advice,
    BlockType.STATEMENT: _clean_statement,
    BlockType.FIELD: _clean_field,
}


def clean_blocks(kind: str, blocks: object, published: list[Block] | None = None) -> list[Block]:
    """The blocks with only the known fields, or a ValidationError with one line per wrong block,
    e.g. "Question 3: Enter the question." ``published`` is the version in use: an identifier
    keeps its meaning, so it cannot move to another type of block."""
    if not isinstance(blocks, list) or not all(isinstance(block, dict) for block in blocks):
        raise ValidationError([_("The content of the form is not valid.")])
    if len(blocks) > MAX_BLOCKS:
        raise ValidationError(
            [_("A form can have up to %(limit)s blocks.") % {"limit": MAX_BLOCKS}]
        )
    known_types = {block["id"]: block["type"] for block in published or []}
    numbers: Counter[str] = Counter()
    seen: set[str] = set()
    problems: list[str] = []
    cleaned: list[Block] = []
    for block in blocks:
        block_type = block.get("type")
        if block_type not in ALLOWED[FormKind(kind)]:
            raise ValidationError([_("This form cannot have such a block.")])
        numbers[block_type] += 1
        try:
            block_id = block.get("id")
            if not isinstance(block_id, str) or not _ID.fullmatch(block_id):
                raise BlockProblem(_("The identifier is not valid."))
            if block_id in seen:
                raise BlockProblem(_("Another block has the same identifier."))
            seen.add(block_id)
            if known_types.get(block_id, block_type) != block_type:
                raise BlockProblem(_("The identifier belongs to a block of another type."))
            clean = {"type": block_type, "id": block_id} | CLEANERS[block_type](block)
            if clean.get("signer") == Signer.GUARDIAN and kind != FormKind.COMMON:
                raise BlockProblem(_("Statements of a parent belong to the common part."))
            cleaned.append(clean)
        except BlockProblem as problem:
            problems.append(
                pgettext("form block", "%(block)s %(number)s: %(problem)s")
                % {
                    "block": BlockType(block_type).label,
                    "number": numbers[block_type],
                    "problem": problem,
                }
            )
    if sum(block.get("match", False) for block in cleaned) > 1:
        problems.append(_("Only one field can tell the records apart."))
    if problems:
        raise ValidationError(problems)
    return cleaned


def check_complete(kind: str, blocks: list[Block]) -> None:
    """What a form needs before clients or staff can use it."""
    statements = {block["id"]: block for block in blocks if block["type"] == BlockType.STATEMENT}
    if kind == FormKind.COMMON:
        for block_id, signer in (
            (HEALTH_CONSENT, Signer.CLIENT),
            (GUARDIAN_HEALTH_CONSENT, Signer.GUARDIAN),
        ):
            block = statements.get(block_id)
            if block is None or not block["required"] or block["signer"] != signer:
                raise ValidationError(
                    [
                        _(
                            "The common part needs the required consents to store health "
                            "information: the client's and the parent's."
                        )
                    ]
                )
    elif kind == FormKind.CONSENT:
        if not any(block["required"] for block in statements.values()):
            raise ValidationError([_("Add at least one required statement.")])
    elif not blocks:
        raise ValidationError([_("Add at least one field.")])


def texts_of(blocks: Iterable[Block]) -> list[str]:
    """Every text of the blocks that can have placeholders."""
    found = [block.get(key) for block in blocks for key in FILLED_TEXTS]
    lines = [value if isinstance(value, list) else [value] for value in found if value]
    return [line for group in lines for line in group]


def fill(text: str, values: dict[str, str]) -> str:
    """The text with its placeholders filled in."""
    return _PLACEHOLDER.sub(lambda match: values.get(match[1], match[0]), text)
