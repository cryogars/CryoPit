"""Small pictures of the stored photographs, for the form.

A photograph is kept as it was taken, several megabytes. The form shows a
small copy, made when it is asked for and not kept: the browser remembers it.
"""
import io
import logging
import threading

SMALL_PX = 320                  # the longer side; twice what the form draws, for sharp screens
_SLOTS = threading.BoundedSemaphore(2)
_FORMATS = ("JPEG", "PNG", "WEBP")
# A JPEG is read at a fraction of its size; the others are opened whole.
_WHOLE_MAX_PX = 60_000_000


def small_jpeg(path):
    """The photograph at `path` as a small upright JPEG, or None if it cannot
    be drawn (a PDF, a HEIC that could not be converted, a damaged file)."""
    from PIL import Image, ImageOps

    with _SLOTS:
        try:
            with Image.open(path, formats=_FORMATS) as image:
                if image.format == "JPEG":
                    image.draft("RGB", (SMALL_PX, SMALL_PX))
                elif image.width * image.height > _WHOLE_MAX_PX:
                    return None
                small = ImageOps.exif_transpose(image)
                small.thumbnail((SMALL_PX, SMALL_PX))
                if small.mode in ("RGBA", "LA", "P"):      # see-through parts on white
                    small = small.convert("RGBA")
                    page = Image.new("RGB", small.size, "white")
                    page.paste(small, mask=small.getchannel("A"))
                    small = page
                out = io.BytesIO()
                small.convert("RGB").save(out, "JPEG", quality=80)
                return out.getvalue()
        except Exception as exc:
            logging.getLogger(__name__).warning("no small picture: %s", type(exc).__name__)
            return None
