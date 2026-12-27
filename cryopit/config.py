"""CryoPit configuration.

Every setting is env-driven with a sensible local-use default. The `.env` file
in the CryoPit folder (next to README.md) is read too, wherever CryoPit is
started from; a setting already in the environment wins over the same line in
`.env`. Only that one `.env` is read: python-dotenv's default search also
climbs into parent folders, so a stray ~/.env used to configure CryoPit.
"""
import difflib
import logging
import os
import re
import secrets
from datetime import date

from .text_limits import NAME_MAX

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(APP_DIR, ".env"))
except ImportError:
    pass


def current_water_year(today=None):
    """US hydrologic water year (USGS convention): Oct 1 – Sep 30, named for the
    calendar year in which it ENDS. Oct/Nov/Dec belong to the next year's WY.
    e.g. 2025-11-15 -> 2026; 2026-06-25 -> 2026."""
    d = today or date.today()
    return d.year + 1 if d.month >= 10 else d.year


_NAMES = {"CRYOPIT_PYTHON", "CRYOPIT_NO_PAUSE"}     # the settings there are; these two are the installer's


def _text(name, default=""):
    """A setting as it was written. One left blank is one that is not set:
    CRYOPIT_HOST= used to open CryoPit to the whole network."""
    _NAMES.add(name)
    return os.getenv(name, "").strip() or default


def _bool(name, default):
    """True or false, and nothing else: "ture" used to count as false, so a server
    with CRYOPIT_TRUST_PROXY_AUTH=ture ran without sign-in."""
    raw = _text(name)
    if raw.lower() in ("1", "true", "yes", "on"):
        return True
    if raw.lower() in ("0", "false", "no", "off"):
        return False
    if raw:
        raise SystemExit(f"{name} must be true or false (got {raw!r}).")
    return default


def _int(name, default, minimum=None, maximum=None):
    raw = _text(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise SystemExit(f"{name} must be an integer (got {raw!r}).") from exc
    if minimum is not None and value < minimum:
        raise SystemExit(f"{name} must be at least {minimum}.")
    if maximum is not None and value > maximum:
        raise SystemExit(f"{name} must not exceed {maximum}.")
    return value


# DATA FOLDER: everything CryoPit keeps lives in one folder: the database
# (cryopit.db), the pit folders and photos (exports/) and the ZIPs of
# `python -m cryopit.ops backup` (backups/). Default: CryoPit-data in your home
# folder. Use real local disk, not a synced folder (iCloud Desktop/Documents,
# Dropbox, OneDrive): syncing a live database can lock or damage it.
DATA_DIR       = os.path.abspath(os.path.expanduser(
    _text("CRYOPIT_DATA_DIR", os.path.join("~", "CryoPit-data"))))
DB_PATH        = os.path.join(DATA_DIR, "cryopit.db")
EXPORT_DIR     = os.path.join(DATA_DIR, "exports")
BACKUP_DIR     = os.path.join(DATA_DIR, "backups")
# CAMPAIGN. With CRYOPIT_CAMPAIGN set (e.g. SnowEx2026) every pit gets that
# value: a named campaign is a deliberate choice and does not follow dates.
# Otherwise a pit's campaign is the water year of ITS OWN date, so sheets typed
# up months later still land in the right year, and nothing is fixed at
# startup. The form fills the same value live; a campaign typed into the form
# always wins.
# CAMPAIGN remains as the value shown at startup and for a pit with no date.
CAMPAIGN_CONFIGURED = _text("CRYOPIT_CAMPAIGN")
CAMPAIGN       = CAMPAIGN_CONFIGURED or f"WY{current_water_year()}"


def campaign_for(meta=None):
    """The campaign a pit belongs to: its own non-blank value; else
    CRYOPIT_CAMPAIGN; else the water year of the pit's date; else of today."""
    meta = meta if isinstance(meta, dict) else {}
    own = meta.get("campaign")
    if isinstance(own, str) and own.strip():
        return own.strip()
    if CAMPAIGN_CONFIGURED:
        return CAMPAIGN_CONFIGURED
    raw = meta.get("date")
    try:
        day = date.fromisoformat(raw.strip()[:10]) if isinstance(raw, str) else None
    except ValueError:
        day = None
    return f"WY{current_water_year(day)}"


PORT           = _int("CRYOPIT_PORT", 8502, 1, 65535)
# Bind address. Default 127.0.0.1 = local only (safe). Set 0.0.0.0 to accept
# connections from other machines within network.
HOST           = _text("CRYOPIT_HOST", "127.0.0.1")
# Names CryoPit answers to besides localhost and IP addresses, comma-separated,
# such as a shared server's name. A request made under any other name is
# refused, as a web page could otherwise give a name of its own this
# computer's address and use CryoPit through the browser (DNS rebinding).
ALLOWED_HOSTS  = frozenset(h.strip().lower().rstrip(".")
                           for h in _text("CRYOPIT_ALLOWED_HOSTS").split(",") if h.strip())
# Number of concurrent requests Waitress will serve. Eight is deliberately the
# default: expensive HEIC/profile work is bounded independently,
# while those requests still occupy HTTP threads while active (and while waiting
# for their operation-specific semaphore). A shared deployment should therefore
# lower this only after representative load testing rather than using thread
# count as the primary memory control.
THREADS        = _int("CRYOPIT_THREADS", 8, 1, 256)
# Saved-pits / edit workflow. When disabled, the sidebar list and load route are
# off. A deployer can set this false to disallow editing.
ENABLE_EDIT    = _bool("CRYOPIT_ENABLE_EDIT", True)
# The backup folder (backup_folder.py): Back up on Home, and other computers'
# pits to add. Off hides both.
ENABLE_BACKUP  = _bool("CRYOPIT_ENABLE_BACKUP", True)
# Copy what changed by itself whenever the chosen place is there. Off, for a stick
# that is used for other things too: copies are made with Back up now.
AUTO_BACKUP    = _bool("CRYOPIT_AUTO_BACKUP", True)

# ---------------------------------------------------------------------------
# Identity.
#
# Real deployments put CryoPit behind an SSO reverse proxy that injects an
# authenticated-username header; CryoPit only READS it, never handles
# credentials. Because ANY client can forge a header, the header is honored
# ONLY when CRYOPIT_TRUST_PROXY_AUTH is explicitly enabled — i.e. when the
# deployer asserts "a proxy in front of me strips/sets this header and nothing
# else can reach the app directly". With the flag off (the default, and the
# right setting for local use), every request is DEV_USER regardless of any
# headers, so a spoofed X-Remote-User can't impersonate anyone.
# ---------------------------------------------------------------------------
DEV_USER         = _text("CRYOPIT_DEV_USER", "local")

# Resolution of the PNG written into each pit's figures/ folder. The on-screen
# preview is always 150 and is not affected. Resource measurements showed that
# 600+ DPI rasters can consume more than a GiB for a complex pit, while every
# archive already includes a vector PDF. Keep the raster bounded: 300 DPI is the
# highest supported PNG setting; use the PDF when a publication workflow needs
# arbitrary scaling.
FIGURE_DPI       = _int("CRYOPIT_FIGURE_DPI", 150, 72, 300)
AUTH_HEADER      = _text("CRYOPIT_AUTH_HEADER", "X-Remote-User")
TRUST_PROXY_AUTH = _bool("CRYOPIT_TRUST_PROXY_AUTH", False)
IDENTITY_MAX_LENGTH = _int("CRYOPIT_IDENTITY_MAX_LENGTH", 255, 16, 1024)

# CSRF tokens are stateless HMACs bound to the authenticated owner. A random
# process-local secret is sufficient for a one-laptop deployment. SSO-backed
# deployments must configure a stable secret so all workers validate the same
# token and restarts do not invalidate an open form unexpectedly.
_SECRET_FROM_ENV = _text("CRYOPIT_SECRET_KEY")
SECRET_KEY = _SECRET_FROM_ENV or secrets.token_urlsafe(48)
SECRET_KEY_CONFIGURED = bool(_SECRET_FROM_ENV)
CSRF_TTL_SECONDS = _int("CRYOPIT_CSRF_TTL_SECONDS", 43200, 300, 86400)

# Reject request bodies larger than this before Flask buffers/parses them.
MAX_BODY_MB = _int("CRYOPIT_MAX_BODY_MB", 16, 2, 1024)
ATTACHMENT_MAX_MB = _int("CRYOPIT_ATTACHMENT_MAX_MB", 10, 1, 512)
# HEIC decoding expands compressed phone photos into large pixel buffers. Keep
# conversion concurrency separate from HTTP worker concurrency so routine form
# requests are not throttled merely to bound this expensive path. The default
# of one converts one photo at a time, as CryoPit always has; tune only
# after representative HEIC benchmarking on the deployment host.
HEIC_CONCURRENCY = _int("CRYOPIT_HEIC_CONCURRENCY", 1, 1, 32)

# App-layer abuse controls. These are per process and complement, rather than
# replace, rate limits at the institutional reverse proxy.
RATE_LIMIT_WRITES_PER_MINUTE = _int("CRYOPIT_RATE_LIMIT_WRITES_PER_MINUTE", 120, 1, 10000)
RATE_LIMIT_UPLOADS_PER_MINUTE = _int("CRYOPIT_RATE_LIMIT_UPLOADS_PER_MINUTE", 200, 1, 10000)
# The §10 preview redraws itself a moment after typing pauses while the figure
# is on screen. It has a limit of its own, so that someone who types with it in
# view uses up nothing that Archive needs.
RATE_LIMIT_PREVIEWS_PER_MINUTE = _int("CRYOPIT_RATE_LIMIT_PREVIEWS_PER_MINUTE", 60, 1, 10000)

ENABLE_HSTS = _bool("CRYOPIT_ENABLE_HSTS", False)
LOG_LEVEL = _text("CRYOPIT_LOG_LEVEL", "INFO").upper()

NO_DATA        = -9999

# SQLite journal mode. WAL (default) gives concurrent readers+writer on REAL
# LOCAL DISK; DELETE is the conservative classic mode for network-backed
# storage. Full trade-offs: docs/CONFIGURATION.md.
SQLITE_JOURNAL_MODES = ("WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF")
# Kept as entered so validate_config() can name a typo. An invalid value used
# to fall back to WAL silently: "DELET" on network storage (where WAL is
# unreliable) would have run WAL with no hint. Tools that open the database
# without starting the app still get the safe WAL fallback.
SQLITE_JOURNAL_SETTING = _text("CRYOPIT_SQLITE_JOURNAL", "WAL").upper()
SQLITE_JOURNAL = SQLITE_JOURNAL_SETTING if SQLITE_JOURNAL_SETTING in SQLITE_JOURNAL_MODES else "WAL"


_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


def validate_config():
    """Fail early on production settings that would weaken the SSO boundary."""
    # A name with a slip in it does nothing, and nothing would say so: with
    # CRYOPIT_AUTOBACKUP=false CryoPit goes on copying by itself.
    for name in sorted(k for k in os.environ if k.startswith("CRYOPIT_") and k not in _NAMES):
        close = difflib.get_close_matches(name, _NAMES, 1, 0.8)
        logging.getLogger(__name__).warning("%s is not a setting, so it does nothing.%s", name,
                                            f" Did you mean {close[0]}?" if close else "")
    # The deployment templates mark every value an operator must choose with
    # CHANGE_ME. Starting with one left in place put "CHANGE_ME" into
    # every archived folder name (the campaign) or the identity header name.
    # Worse, the template's secret placeholder (CHANGE_ME_TO_AT_LEAST_32_...)
    # is long enough to pass the length check, so a server would have run
    # with a publicly known secret and forgeable CSRF tokens. List every one
    # at once rather than one per restart.
    unset = sorted(k for k, v in os.environ.items()
                   if k.startswith("CRYOPIT_") and v.strip().upper().startswith("CHANGE_ME"))
    if unset:
        raise SystemExit(
            "These settings still hold the template placeholder CHANGE_ME: "
            + ", ".join(unset) + ". Set a real value or remove the line "
            "(see docs/CONFIGURATION.md)."
        )
    if len(CAMPAIGN_CONFIGURED) > NAME_MAX:
        raise SystemExit(
            f"CRYOPIT_CAMPAIGN is longer than {NAME_MAX} characters. It is part of "
            "every file and folder name (see docs/CONFIGURATION.md)."
        )
    if SQLITE_JOURNAL_SETTING not in SQLITE_JOURNAL_MODES:
        raise SystemExit(
            f"CRYOPIT_SQLITE_JOURNAL={SQLITE_JOURNAL_SETTING} is not a journal mode. "
            "Use one of: " + ", ".join(SQLITE_JOURNAL_MODES) + " (see docs/CONFIGURATION.md)."
        )
    if not _HEADER_NAME.fullmatch(AUTH_HEADER):
        raise SystemExit("CRYOPIT_AUTH_HEADER must be one valid HTTP header name.")
    if TRUST_PROXY_AUTH and not SECRET_KEY_CONFIGURED:
        raise SystemExit(
            "CRYOPIT_SECRET_KEY is required when CRYOPIT_TRUST_PROXY_AUTH=true. "
            "Set it to a stable random value of at least 32 characters."
        )
    if TRUST_PROXY_AUTH and len(SECRET_KEY) < 32:
        raise SystemExit("CRYOPIT_SECRET_KEY must be at least 32 characters.")
    if MAX_BODY_MB <= ATTACHMENT_MAX_MB:
        raise SystemExit(
            "CRYOPIT_MAX_BODY_MB must be larger than CRYOPIT_ATTACHMENT_MAX_MB "
            "to allow multipart upload overhead."
        )
    if LOG_LEVEL not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
        raise SystemExit("CRYOPIT_LOG_LEVEL must be CRITICAL, ERROR, WARNING, INFO, or DEBUG.")
