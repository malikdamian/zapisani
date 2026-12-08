"""The files people may attach to expenses: invoices as PDF or photos."""

from dataclasses import dataclass

from django.core.files import File

MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024


@dataclass(frozen=True)
class FileType:
    content_type: str
    extension: str


PDF = FileType("application/pdf", ".pdf")
JPEG = FileType("image/jpeg", ".jpg")
PNG = FileType("image/png", ".png")
WEBP = FileType("image/webp", ".webp")
FILE_TYPES = {file_type.content_type: file_type for file_type in (PDF, JPEG, PNG, WEBP)}


def detect_file_type(file: File[bytes]) -> FileType | None:
    """The type from the file's first bytes, as the name and the browser's type can be wrong.

    Only these types are accepted, so a file that a browser would run (HTML, SVG) is never
    served back.
    """
    file.seek(0)
    # PDF readers accept the "%PDF-" header anywhere in the first kilobyte.
    head = file.read(1024)
    file.seek(0)
    if b"%PDF-" in head:
        return PDF
    if head.startswith(b"\xff\xd8\xff"):
        return JPEG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return WEBP
    return None
