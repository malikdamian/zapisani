"""Photos of the staff, shown to clients on the public booking page (ONL-13)."""

from io import BytesIO

from django.core.files import File
from django.core.files.base import ContentFile
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

from finance.attachments import JPEG, PNG, WEBP, detect_file_type

# The app crops the photo before it sends it, so a larger file does not come from there.
MAX_PHOTO_SIZE = 2 * 1024 * 1024
# A small file can hold a huge picture, which would fill the server's memory when opened.
MAX_PIXELS = 25_000_000
# The page shows a circle of 58 px; this stays sharp on every phone.
SIDE = 480


class WrongPhoto(Exception):
    """The message says what is wrong with the file."""


def square_photo(file: File[bytes]) -> ContentFile[bytes]:
    """A new JPEG: upright, square and small.

    The picture is painted on an empty one, so nothing else from the file is kept: the place and
    time, the camera, comments or bytes added after the picture.
    """
    if (file.size or 0) > MAX_PHOTO_SIZE:
        raise WrongPhoto(_("The file is larger than 2 MB."))
    if detect_file_type(file) not in (JPEG, PNG, WEBP):
        raise WrongPhoto(_("Add a JPEG, PNG or WebP file."))
    try:
        with Image.open(file, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_PIXELS:
                raise WrongPhoto(_("The photo has too many pixels. Choose a smaller one."))
            upright = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise WrongPhoto(_("The photo could not be read. Choose another one.")) from error
    side = min(SIDE, *upright.size)
    square = ImageOps.fit(upright, (side, side), Image.Resampling.LANCZOS)
    photo = Image.new("RGB", square.size, "white")
    photo.paste(square, mask=square)
    content = BytesIO()
    photo.save(content, "JPEG", quality=85)
    return ContentFile(content.getvalue(), name="photo.jpg")
