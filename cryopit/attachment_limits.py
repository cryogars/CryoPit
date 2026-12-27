"""Attachment limits, defined once for the form, the upload route, archive
manifests and field transfer.

These were copied into ``web.py`` and ``repository.py`` and drifted: the
archive manifest kept a hardcoded 10 MB file cap after the upload route began
honouring ``CRYOPIT_ATTACHMENT_MAX_MB``, so raising that setting let a photo
through the browser and upload checks and then refused the whole Archive.
"""
from .config import ATTACHMENT_MAX_MB

ATTACH_CATEGORIES = ("sheet", "pitwall", "stratigraphy")

# Per-pit caps. The sheet's cap counts IMAGES; a PDF is presumed to be the
# whole scanned sheet, so it is always exactly one and excludes images.
# Stratigraphy has no per-pit cap: it is counted per layer (STRAT_PER_LAYER).
ATTACH_PIT_LIMITS = {"sheet": 3, "pitwall": 6}

# A 15-layer pit under a 20-photo pit-wide cap would average 1.3 photos a
# layer, which is no budget at all for a wide shot plus a crystal-card shot.
STRAT_PER_LAYER = 20

# Whole-pit ceiling. Not rationing: normal work never meets it, and a pit still
# goes as one file.
ATTACH_TOTAL = 150

# One file, before any HEIC conversion.
ATTACH_MAX_BYTES = ATTACHMENT_MAX_MB * 1024 * 1024


def no_room(category=None):
    """What is said when a pit, or a layer of it, can take no more photographs."""
    if category == "stratigraphy":
        return f"A layer can have {STRAT_PER_LAYER} photos. Remove one first."
    kind = {"sheet": "pit sheet ", "pitwall": "pit wall "}.get(category, "")
    return f"A pit can have {ATTACH_PIT_LIMITS.get(category, ATTACH_TOTAL)} {kind}photos. Remove one first."
