"""HTTP layer: the form page and the JSON API.

The page and the API share one origin (one Flask process), so the client uses
relative paths and no CORS is ever needed.
"""
import gzip
import hashlib
import itertools
import json
import logging
import os
import re
import socket

from flask import Blueprint, Response, abort, jsonify, request, send_file

from .auth import current_user
from .config import (ALLOWED_HOSTS, ATTACHMENT_MAX_MB, AUTH_HEADER, CAMPAIGN, CAMPAIGN_CONFIGURED,
                     CSRF_TTL_SECONDS, ENABLE_EDIT, SECRET_KEY, TRUST_PROXY_AUTH)
from .config import EXPORT_DIR, FIGURE_DPI, campaign_for
from .db import get_conn
from .density import DensityValidationError
from .download_staging import (cleanup_staged_zip, create_staged_zip_path,
                               stream_staged_zip)
from .export import export_from_payload, write_zip_to_path, _fname
from .fileutil import DISK_FULL, disk_problem, safe_name
from . import grains
from .archive_lifecycle import (ArchiveConflict, ArchiveIntegrityError, archive_payload,
                                derive_export_folder, recover_pending)
from . import backup_folder, backup_places, receive, send, thumbnails, transfer, trash
from .text_limits import TEXT_LIMITS
from .attachment_limits import (ATTACH_CATEGORIES, ATTACH_MAX_BYTES, ATTACH_PIT_LIMITS,
                                ATTACH_TOTAL, STRAT_PER_LAYER)
from .attachment_storage import (adopt_staged_file, attachment_lock, begin_delete, layer_folder,
                                 reconcile_site, recover_upload, remove_relpath, target_relpath)
from .security import issue_csrf_token
from .upload_staging import (EmptyUpload, UploadTooLarge, cleanup_staged_upload,
                             stage_upload_stream)
from .heic_conversion import convert_heic_to_jpeg
from .repository import (NOT_RECORD, PIT_PAGE, _validate_payload, attachment_upload_summary,
                         drop_unmeasured_rows,
                         cancel_attachment_upload, get_site_state,
                         list_attachment_uploads, load_pit, normalize_queue_id,
                         payload_shape_error, search_pits, workspace_summary,
                         known_locations, last_pit)
from .revisions import record_hash

bp = Blueprint("cryopit", __name__)

_HERE = os.path.dirname(os.path.abspath(__file__))
_TEMPLATES = os.path.join(_HERE, "templates")
_SECTIONS_DIR = os.path.join(_TEMPLATES, "sections")
_JS_DIR = os.path.join(_HERE, "static", "js")
_CSS_DIR = os.path.join(_HERE, "static", "css")
_LOGO = os.path.join(_HERE, "static", "logo.svg")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Page cache. _assemble_page() reads ~27 files (sections, JS modules, CSS) and
# _render_form() re-does every substitution — on EVERY GET /. The result is
# identical between requests unless a source file changes on disk, so it is
# cached and invalidated by a cheap stat() fingerprint of the parts. Editing a
# section/JS/CSS file still shows up on the next reload with no restart, which
# is the property the no-build-tooling design depends on.
# ---------------------------------------------------------------------------
_page_cache = {"stamp": None, "html": None}

# A running CryoPit keeps the Python it started with, while the page is rebuilt
# from the files on disk. After an update the new page can need code this
# process does not have: a placeholder the old code did not fill stopped the
# page's script, and Home showed the form's buttons. So once CryoPit's own .py
# files change, the page stays the one built with the code that is running and
# says to restart. make_app() builds the page at startup, so there is one.
_UPDATE_NOTICE = ('<div class="update-notice" role="status">'
                  "CryoPit was updated. Restart it to use the new version."
                  '<button type="button" class="toast-x" aria-label="Close" '
                  'onclick="this.parentNode.remove()"></button></div>')
_restart_logged = False


def _code_stamp(folder=_HERE):
    """(name, mtime_ns, size) for every .py file in the folder: CryoPit's code."""
    stamp = []
    for entry in sorted(os.scandir(folder), key=lambda e: e.name):
        # not .#web.py (an editor's lock) nor ._web.py (macOS): never imported
        if entry.name.endswith(".py") and not entry.name.startswith("."):
            try:
                st = entry.stat()
            except OSError:
                continue    # removed while listed: the tuple changes all the same
            stamp.append((entry.name, st.st_mtime_ns, st.st_size))
    return tuple(stamp)


_CODE_AT_START = _code_stamp()


def _code_changed():
    return _code_stamp() != _CODE_AT_START


def _source_files():
    yield os.path.join(_TEMPLATES, "base.html")
    yield os.path.join(_TEMPLATES, "rail.html")
    yield os.path.join(_TEMPLATES, "workspace.html")
    yield _LOGO
    for d, ext in ((_SECTIONS_DIR, ".html"), (_JS_DIR, ".js"), (_CSS_DIR, ".css")):
        for f in sorted(os.listdir(d)):
            if f.endswith(ext):
                yield os.path.join(d, f)


def _sources_stamp():
    """(path, mtime_ns, size) for every file the page is built from. Catches
    edits, additions and deletions — adding a section file changes the tuple."""
    try:
        return tuple((p, os.stat(p).st_mtime_ns, os.stat(p).st_size)
                     for p in _source_files())
    except OSError:
        return None   # something moved mid-read: skip the cache this time


def _assemble_page():
    """MODULAR FRONTEND: the page is assembled from parts so each form
    section, and each JS concern, lives in its own file.
      templates/base.html            shell (head/topbar/nav/main)
      templates/sections/NN_*.html   one file per form section, included in
                                     filename order; each <section> carries
                                     data-nav="Label", and the sidebar nav is
                                     GENERATED from the files — so adding a
                                     section really is just adding a file
      templates/rail.html            the live profile rail
      static/css/NN_*.css            style modules, concatenated in order
      static/js/NN_*.js              JS modules, concatenated in order
    Everything is inlined into one response: a single request, no build
    tooling — this app works offline in the field."""
    base = _read(os.path.join(_TEMPLATES, "base.html"))
    parts = [_read(os.path.join(_SECTIONS_DIR, f))
             for f in sorted(os.listdir(_SECTIONS_DIR)) if f.endswith(".html")]
    sections = "\n".join(parts)
    rail = _read(os.path.join(_TEMPLATES, "rail.html"))
    workspace = _read(os.path.join(_TEMPLATES, "workspace.html"))
    js = "\n".join(_read(os.path.join(_JS_DIR, f))
                    for f in sorted(os.listdir(_JS_DIR)) if f.endswith(".js"))
    css = "\n".join(_read(os.path.join(_CSS_DIR, f))
                     for f in sorted(os.listdir(_CSS_DIR)) if f.endswith(".css"))
    return (base.replace("__CSS__", css)
                # the grain symbols, once, for the grain picker's <use href="#g-CODE">
                .replace("__GRAIN_SYMBOLS__", grains.svg_sprite())
                .replace("__NAV__", _build_nav(parts))
                .replace("__SECTIONS__", sections)
                .replace("__WORKSPACE__", workspace)
                .replace("__RAIL__", rail)
                .replace("__APP_JS__", js))


def _build_nav(section_parts):
    """Sidebar nav generated from the section files themselves: each
    <section id="sN" data-nav="Label"> becomes an index entry (the two-digit
    number comes from N). One file = one section = one nav item."""
    items = []
    for part in section_parts:
        mid = re.search(r'<section class="sec" id="s(\d+)"[^>]*data-nav="([^"]+)"', part)
        if not mid:
            continue
        n, label = int(mid.group(1)), mid.group(2)
        active = " active" if not items else ""
        # A nav entry is a control, so it is a real <button>: focusable, and
        # reachable by keyboard. As a <div onclick> it was mouse-only.
        # aria-current marks the section the index is pointing at.
        cur = ' aria-current="true"' if not items else ""
        # A section to look at, not to fill in, has no dot (tick() in 40_ui.js).
        dot = "" if " data-view" in mid.group(0) else f'<span class="idx-pip" id="p{n}" aria-hidden="true"></span>'
        items.append(
            f'<button type="button" class="idx-item{active}" data-t="s{n}"{cur} '
            f'aria-controls="s{n}" onclick="nav(this)">'
            f'<span class="idx-num">{n:02d}</span>'
            f'<span class="idx-lbl">{label}</span>'
            f'{dot}</button>')
    return "\n  ".join(items)

_SSO_SCOPE_NOTE = ('    <p class="workspace-scope"><span aria-hidden="true">◆</span> '
                   "Hosted CryoPit is designed to use your institution’s SSO identity. "
                   "Only pits owned by that authenticated identity appear here.</p>")


def _page(code_changed=False):
    """The page for every owner, with __CSRF_TOKEN__ and __UPDATE_NOTICE__ left
    in. Rebuilt when a page file changes, until CryoPit's code changes."""
    global _restart_logged
    if code_changed and _page_cache["html"] is not None:
        if not _restart_logged:
            _restart_logged = True
            logging.getLogger("cryopit").warning(
                "CryoPit's code changed after it started. Restart CryoPit to use the new "
                "version; until then the page stays the one this process started with.")
        return _page_cache["html"]
    stamp = _sources_stamp()
    if stamp is not None and _page_cache["stamp"] == stamp:
        html = _page_cache["html"]
    else:
        html = _assemble_page()
        # The logo is a standalone asset (static/logo.svg — reusable in docs,
        # posters, and as the favicon) inlined here so the topbar needs no extra
        # request and can force it white over the dark bar.
        html = html.replace("__LOGO_SVG__", _read(_LOGO))
        html = (html
                .replace("__CAMPAIGN_CONFIGURED__", "true" if CAMPAIGN_CONFIGURED else "false")
                .replace("__CAMPAIGN__", CAMPAIGN)
                .replace("__ENABLE_EDIT__", "true" if ENABLE_EDIT else "false")
                # Limits are written into the page from attachment_limits rather than
                # typed into the template. They were hardcoded in three places
                # (server, client default, and this label) and the labels still read
                # "max 5" after the caps moved to 3/6/20 — the exact drift this
                # substitution removes.
                .replace("__LIM_JSON__", json.dumps(_FORM_LIMITS, sort_keys=True))
                .replace("__TEXT_LIMITS__", json.dumps(TEXT_LIMITS, sort_keys=True))
                .replace("__TRASH_DAYS__", str(trash.KEEP_DAYS))
                .replace("__LIM_SHEET__", str(ATTACH_PIT_LIMITS["sheet"]))
                .replace("__LIM_PITWALL__", str(ATTACH_PIT_LIMITS["pitwall"]))
                .replace("__LIM_STRAT__", str(STRAT_PER_LAYER))
                .replace("__LIM_TOTAL__", str(ATTACH_TOTAL))
                .replace("__LIM_MB__", str(ATTACHMENT_MAX_MB))
                .replace("__LIM_BYTES__", str(ATTACH_MAX_BYTES))
                # Only true behind institutional sign-in. On a laptop there is
                # no sign-in and every pit appears, so the note would mislead.
                .replace("__SSO_SCOPE_NOTE__", _SSO_SCOPE_NOTE if TRUST_PROXY_AUTH else ""))
        if stamp is not None:
            # Cache the owner-independent page with the CSRF placeholder intact.
            # The per-owner token is applied only to the returned copy.
            _page_cache["stamp"], _page_cache["html"] = stamp, html
    return html


def _render_form(user=None):
    code_changed = _code_changed()
    html = _page(code_changed).replace("__UPDATE_NOTICE__",
                                       _UPDATE_NOTICE if code_changed else "")
    # _render_form() is the single complete-page renderer used by both the
    # route and the DOM harness. Keep request-specific CSRF substitution here
    # so tests cannot accidentally exercise a less-complete page than users.
    # Outside a request, use the configured local identity (or an explicit
    # test identity) to produce a syntactically complete page.
    if user is None:
        try:
            user = current_user()
        except RuntimeError:
            from .config import DEV_USER
            user = DEV_USER
    token = issue_csrf_token(user, SECRET_KEY, ttl_seconds=CSRF_TTL_SECONDS)
    return html.replace("__CSRF_TOKEN__", token)


def _json_or_400():
    """Reject non-JSON bodies. Browsers can't send Content-Type:
    application/json cross-origin without a CORS preflight (which we never
    grant), so requiring it blocks simple cross-site form POSTs."""
    data = request.get_json(silent=True)
    if data is None or not isinstance(data, dict):
        abort(400, description="Expected a JSON object body")
    return data


@bp.get("/")
def index():
    """The page is one self-contained document of about 460 KB (HTML + CSS + JS
    inlined), so a reload re-sends all of it. An ETag lets the browser skip the
    body when nothing changed — which matters most on the field-tablet case this
    app is built for: a tethered or flaky connection, and reloads that are
    usually 'did my draft survive?' rather than 'did the app change?'. The first
    visit gets it compressed, at a third of the size."""
    user = current_user()
    html = _render_form(user)
    vary = f"{AUTH_HEADER}, Accept-Encoding"
    etag = hashlib.sha256(html.encode("utf-8")).hexdigest()[:32]
    if request.headers.get("If-None-Match") == etag:
        return "", 304, {"ETag": etag, "Cache-Control": "private, no-cache", "Vary": vary}
    headers = {
        "ETag": etag,
        # no-cache = revalidate every time (so an update is never missed),
        # but a 304 still saves the payload.
        "Cache-Control": "private, no-cache",
        "Vary": vary,
        "Content-Type": "text/html; charset=utf-8",
    }
    if "gzip" in request.accept_encodings:
        return gzip.compress(html.encode("utf-8"), 6), 200, {**headers, "Content-Encoding": "gzip"}
    return html, 200, headers




@bp.get("/api/csrf-token")
def api_csrf_token():
    """A fresh CSRF token for the page already open in this browser.

    The page receives a token when it loads, and the server accepts it for
    12-24 hours (two CRYOPIT_CSRF_TTL_SECONDS buckets). A server restart without
    CRYOPIT_SECRET_KEY invalidates it at once. A field tab easily outlives
    either, after which Archive and photo uploads were refused until reload.
    apiFetch() calls this when a request is refused for an expired token and
    resends the request once.

    Safe to expose: it is a GET, so it needs no token itself; the token is
    bound to the identity making the request, so it is useless to anyone else;
    and with no CORS headers, another site cannot read the response (cross-site
    API requests are also refused outright by the Sec-Fetch-Site check).
    """
    token = issue_csrf_token(current_user(), SECRET_KEY, ttl_seconds=CSRF_TTL_SECONDS)
    response = jsonify({"ok": True, "token": token})
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/api/pits")
def api_pits():
    """One page of the owner's archived pits for Home, campaign by campaign.

    ``q`` searches site, location, observers, date, campaign and Pit ID;
    ``offset`` pages through the result, 50 pits a page.
    """
    if not ENABLE_EDIT:
        return jsonify({"pits": [], "total": 0, "limit": PIT_PAGE, "offset": 0,
                        "has_more": False})
    try:
        limit = int(request.args.get("limit", PIT_PAGE))
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        abort(400, description="limit and offset must be integers")
    if offset < 0:
        abort(400, description="offset must not be negative")
    # A pit deleted while someone scrolls can leave the next offset past the
    # end; search_pits then returns an empty last page, not an error.
    return jsonify(search_pits(limit=limit, offset=offset,
                               query=(request.args.get("q") or "").strip()))


@bp.get("/api/earlier")
def api_earlier():
    """What a new pit can take from the owner's earlier ones: their Locations,
    and the last one's crew and instruments."""
    return jsonify({"locations": known_locations() if ENABLE_EDIT else [],
                    "last": last_pit() if ENABLE_EDIT else None})


@bp.get("/api/workspace")
def api_workspace():
    """Owner-scoped landing-page summary.

    Identity is derived from the trusted authentication layer, never from a
    query parameter or browser-supplied owner field.
    """
    if not ENABLE_EDIT:
        return jsonify({"recovery": [], "missing_attachments": 0, "deleted": 0})
    return jsonify({**workspace_summary(), "deleted": trash.count_trash()})


# Recently Deleted (trash.py). Deleting is editing: a deployment that does not
# allow edits does not allow it either.
def _trash_call(fn, site_id):
    if not ENABLE_EDIT:
        return jsonify({"ok": False, "msg": "Deleting is turned off on this server."}), 403
    try:
        return jsonify({"ok": True, **(fn(site_id) or {})})
    except trash.TrashError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), exc.status


@bp.post("/api/pit/<site_id>/delete")
def api_delete_pit(site_id):
    return _trash_call(trash.move_to_trash, site_id)


@bp.get("/api/deleted")
def api_deleted():
    if not ENABLE_EDIT:
        return jsonify({"pits": []})
    return jsonify({"pits": trash.list_trash(), "keep_days": trash.KEEP_DAYS})


@bp.post("/api/deleted/<site_id>/restore")
def api_restore_pit(site_id):
    return _trash_call(trash.restore, site_id)


@bp.post("/api/deleted/<site_id>/delete")
def api_delete_now(site_id):
    return _trash_call(trash.delete_now, site_id)


# The backup folder (backup_folder.py), on a person's own computer. A server for
# several people has none: there whoever runs it makes the backups.
def _at_this_computer():
    """True for a browser on the computer CryoPit runs on: the drives and
    folders to choose from are that computer's, so the choice is made there."""
    address = request.remote_addr
    if not address or request.host.rsplit(":", 1)[0].lower().rstrip(".") in ALLOWED_HOSTS:
        return False            # it came through a proxy, from anywhere
    try:
        with socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET) as own:
            own.bind((address, 0))      # works only with an address of this computer
        return True
    except OSError:
        return False


def _backup_call(fn, *, here=False):
    keeper = backup_folder.keeper
    if keeper is None:
        return jsonify({"ok": False, "msg": "This CryoPit has no backup folder."}), 404
    if here and not _at_this_computer():
        return jsonify({"ok": False, "msg": "Do this on the computer CryoPit runs on."}), 403
    try:
        return jsonify({"ok": True, **(fn(keeper) or {})})
    except backup_folder.PlaceError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), 409


@bp.get("/api/backup")
def api_backup():
    if backup_folder.keeper is None:
        return jsonify({"ok": True, "state": "none"})
    here = _at_this_computer()
    status = backup_folder.keeper.status()
    if here and request.args.get("places"):
        status["places"] = backup_folder.keeper.places()
    if status["place"] and not here:
        status["place"] = {k: status["place"].get(k, "") for k in ("name", "kind", "in")}
    return jsonify({"ok": True, "here": here, **status})


@bp.get("/api/backup/folders")
def api_backup_folders():
    def look(_keeper):
        try:
            return backup_places.folders(request.args.get("in"))
        except (OSError, ValueError) as exc:
            raise backup_folder.PlaceError("CryoPit may not look into that folder." if isinstance(
                exc, PermissionError) else "That folder is not there any more.") from exc
    return _backup_call(look, here=True)


@bp.post("/api/backup/place")
def api_backup_place():
    path = _json_or_400().get("path")
    return _backup_call(lambda keeper: keeper.choose(path), here=True)


@bp.post("/api/backup/add")
def api_backup_add():
    source = _json_or_400().get("source")
    return _backup_call(lambda keeper: keeper.add(source))


@bp.post("/api/backup/hide")
def api_backup_hide():
    source = _json_or_400().get("source")
    return _backup_call(lambda keeper: keeper.hide(source))


@bp.post("/api/backup/compare")
def api_backup_compare():
    """A pit that was changed here and on another computer: its copy, for
    /api/add to say how the two differ and to take the choice."""
    body = _json_or_400()

    def fetch(keeper):
        try:
            key, found = _arrivals.put(current_user(), keeper.file_of(body.get("source"), body.get("site_id")))
        except (OSError, transfer.TransferError) as exc:
            full = disk_problem(exc, EXPORT_DIR) == DISK_FULL
            raise backup_folder.PlaceError(DISK_FULL if full else backup_folder.UNREAD) from exc
        return {"id": key, **found}
    return _backup_call(fetch)


# Pits by email: the file to send (send.py), and what someone was sent
# (receive.py). Each step is a request of its own, so that a large file gets
# through a proxy, and the page can say how far it is.
_outbox, _arrivals = send.Outbox(), receive.Arrivals()


def _mail_call(fn):
    if not ENABLE_EDIT:
        return jsonify({"ok": False, "msg": "Pits can’t be sent or added on this server."}), 403
    try:
        return jsonify({"ok": True, **(fn() or {})})
    except transfer.TransferError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), 409


def _made_on():
    """The computer a file is from. A server for several people is nobody's."""
    return backup_places.computer_name() if backup_folder.keeper else ""


@bp.get("/api/send")
def api_send_overview():
    return _mail_call(lambda: {"pits": send.overview(current_user())})


@bp.post("/api/send")
def api_send():
    body = _json_or_400()
    ids = body.get("site_ids")
    if not isinstance(ids, list) or not all(isinstance(s, str) for s in ids):
        abort(400, description="Expected site_ids, a list")
    return _mail_call(lambda: _outbox.open(current_user(), ids, photos=body.get("photos") is not False,
                                           made_on=_made_on()))


@bp.post("/api/send/<key>/pit/<int:number>")
def api_send_pit(key, number):
    return _mail_call(lambda: _outbox.add(current_user(), key, number))


@bp.post("/api/send/<key>/done")
def api_send_done(key):
    return _mail_call(lambda: _outbox.finish(current_user(), key))


@bp.post("/api/send/<key>/cancel")
def api_send_cancel(key):
    return _mail_call(lambda: _outbox.drop(current_user(), key))


@bp.get("/api/send/<key>")
def api_send_file(key):
    try:
        path, name = _outbox.find(current_user(), key)
    except transfer.TransferError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), 404
    return send_file(path, mimetype="application/zip", as_attachment=True, download_name=name)


@bp.post("/api/add")
def api_add():
    return _mail_call(lambda: {"id": _arrivals.open(current_user())})


@bp.post("/api/add/<key>/piece")
def api_add_piece(key):
    at = request.args.get("at", type=int)
    if at is None or at < 0:
        abort(400, description="Expected at, where the piece goes")
    return _mail_call(lambda: _arrivals.take(current_user(), key, at, request.stream))


@bp.post("/api/add/<key>/look")
def api_add_look(key):
    files = _json_or_400().get("files")
    if not isinstance(files, list) or not all(isinstance(f, list) and len(f) == 2 for f in files):
        abort(400, description="Expected files, a list of [name, size]")
    return _mail_call(lambda: _arrivals.look(current_user(), key, files))


@bp.post("/api/add/<key>/pit/<int:number>")
def api_add_pit(key, number):
    keep = _json_or_400().get("keep")
    return _mail_call(lambda: _arrivals.add(current_user(), key, number, keep))


@bp.post("/api/add/<key>/done")
def api_add_done(key):
    return _mail_call(lambda: _arrivals.close(current_user(), key))


@bp.after_request
def _tell_backup(response):
    """A request that may have changed a pit: its copy is due."""
    if (backup_folder.keeper and request.method == "POST" and response.status_code == 200
            and not request.path.startswith(("/api/backup", "/api/profile", "/api/download", "/api/send"))):
        backup_folder.keeper.changed()
    return response


@bp.get("/api/load/<site_id>")
def api_load(site_id):
    if not ENABLE_EDIT:
        return jsonify({"ok": False, "msg": "Loading is disabled on this deployment."})
    state = get_site_state(site_id, include_raw=True)
    pit, err = load_pit(site_id, state)
    if err:
        return jsonify({"ok": False, "msg": (not state and trash.deleted_message(site_id)) or err})
    # The revision it opens: Archive Changes names it (archive_payload()).
    return jsonify({"ok": True, "pit": pit, "site_id": site_id,
                    "pit_id": state["pit_id"], "revision_id": state["revision_id"]})


@bp.post("/api/recover/<site_id>")
def api_recover(site_id):
    if not ENABLE_EDIT:
        return jsonify({"ok": False, "msg": "Recovery is disabled on this deployment."}), 403
    try:
        result = recover_pending(site_id, _render_figures)
        if result.get("ok"):
            # its folder takes no photo until it is recovered, so none is arriving
            reconcile_site(site_id, current_user(), full=False, none_arriving=True)
        return jsonify(result)
    except (ArchiveConflict, ArchiveIntegrityError) as exc:
        logging.getLogger(__name__).warning("archive recovery of %s: %s", site_id, exc)
        return jsonify({"ok": False, "msg": str(exc)}), 409
    except Exception as exc:
        logging.getLogger(__name__).exception("archive recovery failed")
        return jsonify({"ok": False, "msg": disk_problem(exc, EXPORT_DIR)
                        or "Recovery could not be completed. Retry or review the server log."}), 409


@bp.post("/api/download")
def api_download():
    """Build the pit's files and stream them as a disk-backed ZIP.

    A pit that is archived as the form has it goes as its own file (transfer.py),
    which another CryoPit can add. Any other is a draft: the same folders, and a
    note in it for Add from file, which says why it cannot be added.

    Downloads are pure file delivery: they do not archive the pit or modify the
    database. The ZIP is assembled beneath ``EXPORT_DIR/.download-staging``
    instead of in ``BytesIO``, so a photo-heavy export does not require a
    ZIP-sized Python memory buffer. The response iterator removes the scratch
    file on completion/close; startup reconciliation removes leftovers from a
    killed process or host restart.

    Errors still come back as JSON, so the client distinguishes them by
    Content-Type rather than by parsing a body it may not be able to hold.
    """
    payload = _json_or_400()
    # The browser blocks Download on the same rules as Archive ("Download
    # blocked: ..."). Hold any other client to them too: the ZIP is a science
    # product, and unchecked input used to crash the exporter with a 500.
    err = _validate_payload(payload)
    if err:
        return jsonify({"ok": False, "msg": err}), 400
    drop_unmeasured_rows(payload)
    m = payload["meta"]
    m["campaign"] = campaign_for(m)     # as Archive files it
    archived, name = _as_archived(payload), derive_export_folder(payload)
    staged_zip = None
    try:
        staged_zip = create_staged_zip_path()
        if not (archived and _own_file(payload["site_id"], staged_zip)):
            csvs = export_from_payload(payload)
            png, pdf = _render_figures(payload)
            stem = _fname(m, "profile").replace(".csv", "")
            extras = {}
            if png:
                extras[f"figures/{stem}.png"] = png
            if pdf:
                extras[f"figures/{stem}.pdf"] = pdf
            uploads = _existing_uploads(payload.get("site_id"))
            write_zip_to_path(csvs, staged_zip, extras=extras, uploads=uploads)
        zipname, zip_size = f"{name}{'' if archived else ' draft'}.zip", os.path.getsize(staged_zip)
        response = Response(
            stream_staged_zip(staged_zip),
            mimetype="application/zip",
            direct_passthrough=True,
            headers={
                "Content-Disposition": f'attachment; filename="{zipname}"',
                "Content-Length": str(zip_size),
                # the filename travels in its own header so the client does not
                # have to parse Content-Disposition
                "X-CryoPit-Zipname": zipname,
            },
        )
        # Defense in depth: Response.close() runs callbacks even if a server
        # closes the iterable before exhausting it. The generator also cleans
        # up in ``finally``; cleanup is idempotent.
        response.call_on_close(lambda path=staged_zip: cleanup_staged_zip(path))
        return response
    except DensityValidationError as e:
        if staged_zip is not None:
            cleanup_staged_zip(staged_zip)
        return jsonify({"ok": False, "msg": str(e)}), 400
    except Exception as e:
        if staged_zip is not None:
            cleanup_staged_zip(staged_zip)
        logging.getLogger(__name__).exception("download export failed")
        return jsonify({"ok": False, "msg": disk_problem(e, EXPORT_DIR) or
                        "Download generation failed. Use the request ID when contacting support."}), 500


def _as_archived(payload):
    """True when the form has the pit as it is archived, to the last value."""
    conn = get_conn()
    try:
        return conn.execute(
            """SELECT 1 FROM sites s JOIN site_revisions r ON r.revision_id=s.current_revision_id
                WHERE s.site_id=? AND s.owner=? AND s.pending_export_folder IS NULL AND r.record_hash=?""",
            (payload.get("site_id"), current_user(),
             record_hash({k: v for k, v in payload.items() if k not in NOT_RECORD}))).fetchone() is not None
    finally:
        conn.close()


def _own_file(site_id, path):
    """The pit's own file, as the backup keeps it. False when something is wrong
    with its folder: the form still has all that Download needs."""
    try:
        transfer.create_transfer(path, site_id, owner=current_user(), made_on=_made_on())
        return True
    except transfer.TransferError as exc:
        logging.getLogger(__name__).warning("download of a pit's own file: %s", exc)
        return False


@bp.post("/api/archive")
def api_archive():
    """Create or update a pit through the recoverable archive lifecycle."""
    payload = _json_or_400()
    # site_id is looked up before the full validation runs: check its type first.
    err = payload_shape_error(payload)
    if err:
        return jsonify({"ok": False, "msg": err}), 400
    site_id = (payload.get("site_id") or "").strip() or None
    # Changes name the revision the form opened, so one archived elsewhere
    # since is not replaced unseen (archive_payload()).
    if site_id and "base_revision_id" not in payload:
        return jsonify({"ok": False, "msg": "Archiving changes needs base_revision_id, "
                                            "the revision this form opened."}), 400
    result = archive_payload(payload, site_id, _render_figures)
    code = 200 if result.get("ok") else (
        409 if result.get("pending") or result.get("exists") or result.get("changed") else 400)
    return jsonify(result), code

def _num_or_none(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _pit_subfolder(m):
    dstr = (m.get("date") or "").replace("-", "")
    return f"{campaign_for(m)}_{m.get('pit_id')}_{dstr}"


def _render_figures(payload):
    """Render the archived PNG and vector PDF in one pass.

    The Matplotlib figure is constructed once and serialized to both formats.
    PNG remains required; PDF remains best-effort. The archived PNG honors
    ``CRYOPIT_FIGURE_DPI`` while the screen preview remains fixed at 150 DPI.
    """
    try:
        from .plot import render_profile
        return render_profile(payload, dpi=FIGURE_DPI, fmt="both")
    except DensityValidationError:
        raise
    except Exception:
        return None, None


def _existing_uploads(site_id):
    """Database-backed attachment files for a completed pit.

    Walking uploads/ used to include orphan files while silently omitting a
    missing-file DB row. The database is authoritative; reconciliation reports
    discrepancies separately.
    """
    if not site_id:
        return {}
    state = get_site_state(site_id)
    if not state or state.get("pending_export_folder") or not state.get("export_folder"):
        return {}
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT category,filename,top_cm,bottom_cm FROM attachments a
               JOIN sites s ON s.site_id=a.site_id
               WHERE a.site_id=? AND s.owner=? AND a.pending_delete=0""",
            (site_id, current_user())).fetchall()
    finally:
        conn.close()
    out = {}
    pit_root = os.path.join(EXPORT_DIR, state["export_folder"])
    for category, filename, top_cm, bottom_cm in rows:
        rel = target_relpath(category, top_cm, bottom_cm, filename)
        path = os.path.join(pit_root, *rel.split("/"))
        if os.path.isfile(path):
            out[rel] = path
    return out


PROFILE_EMPTY_MESSAGE = "No measurements yet"


def _has_profile_data(payload):
    """True when the profile renderer has at least one plottable observation.

    LWC is deliberately excluded: it is archived/exported but is not part of the
    snow-profile figure.  This guard also keeps a direct API call from taking a
    turn at the renderer (one figure at a time) for a completely blank figure.
    """
    for r in payload.get("temperature") or []:
        if _num_or_none(r.get("height")) is not None and _num_or_none(r.get("temp")) is not None:
            return True
    for r in payload.get("density") or []:
        if _num_or_none(r.get("top")) is None or _num_or_none(r.get("bottom")) is None:
            continue
        if any((_num_or_none(r.get(k)) or 0) > 0 for k in ("a", "b", "c")):
            return True
    for r in payload.get("stratigraphy") or []:
        if _num_or_none(r.get("top")) is not None and _num_or_none(r.get("bottom")) is not None:
            return True
    return False


@bp.post("/api/profile")
def api_profile():
    """Render the reference profile figure for the CURRENT form state and
    return it as a PNG. Read-only: no database write, no files written."""
    payload = _json_or_400()
    # Types only: the preview renders unfinished pits and writes nothing, so it
    # does not require identity fields, but malformed values must be a 400
    # rather than a crash inside the renderer.
    err = payload_shape_error(payload)
    if err:
        return jsonify({"ok": False, "msg": err}), 400
    if not _has_profile_data(payload):
        return jsonify({"ok": False, "empty": True, "msg": PROFILE_EMPTY_MESSAGE}), 400
    try:
        from .plot import render_profile
        png = render_profile(payload)   # screen preview: always 150, see FIGURE_DPI
    except DensityValidationError as e:
        return jsonify({"ok": False, "msg": str(e)}), 400
    except Exception:
        logging.getLogger(__name__).exception("profile rendering failed")
        return jsonify({"ok": False, "msg": "Profile rendering failed. Use the request ID when contacting support."}), 500
    from flask import Response
    return Response(png, mimetype="image/png")


# ---------------------------------------------------------------------------
# Attachments: pit sheet scans + pit-wall / stratigraphy photos.
# Files live in the pit's export folder under uploads/; the DB stores
# metadata + sha256 only. Uploads are decoupled from archiving on purpose —
# a stalled photo upload can never fail the pit's data.
# ---------------------------------------------------------------------------
# Limits live in attachment_limits.py. The form lists the stratigraphy cap
# beside the per-pit ones, so the page and /api/attachments get it as one more
# entry; the upload route still counts it per layer.
_FORM_LIMITS = {**ATTACH_PIT_LIMITS, "stratigraphy": STRAT_PER_LAYER}
_MAGIC = ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG", "png"), (b"%PDF", "pdf"))


# HEIC/HEIF: an ISO-BMFF container, identified by the `ftyp` box at offset 4
# followed by a brand. iPhones have shot HEIC by default since iOS 11, so this
# is the single most likely format a field crew will actually produce.
_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"heim", b"heis", b"hevm", b"hevs",
                b"mif1", b"msf1", b"heif"}


def _is_heif(data):
    return data[4:8] == b"ftyp" and data[8:12] in _HEIF_BRANDS



def _sniff(data):
    for magic, ext in _MAGIC:
        if data.startswith(magic):
            return ext
    # WebP is a RIFF container: require the 'WEBP' fourcc at bytes 8-12 so a
    # WAV (also RIFF) can't slip through mislabeled.
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if _is_heif(data):
        return "heic"
    return None


@bp.get("/api/attachments/<site_id>")
def api_attachments(site_id):
    recovery = reconcile_site(site_id, current_user(), full=False)
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT a.attachment_id,a.category,a.filename,a.uploaded_at,
                      a.top_cm,a.bottom_cm,a.storage_status,a.storage_error,a.sha256
               FROM attachments a
               JOIN sites s ON s.site_id = a.site_id
               WHERE a.site_id = ? AND s.owner = ? AND a.pending_delete=0
               ORDER BY a.attachment_id""",
            (site_id, current_user())).fetchall()
    finally:
        conn.close()
    counts = {}
    per_layer = {}
    for _aid, c, _f, _u, top, bot, _status, _error, _sha in rows:
        counts[c] = counts.get(c, 0) + 1
        if c == "stratigraphy" and top is not None:
            # Keyed by the folder name, so the UI count and the folder on disk
            # can never disagree.
            key = layer_folder(top, bot)
            per_layer[key] = per_layer.get(key, 0) + 1
    uploads = list_attachment_uploads(site_id)
    return jsonify({"attachments": [
        {"attachment_id": aid, "category": c, "filename": f, "uploaded_at": u,
         "top_cm": top, "bottom_cm": bot, "storage_status": status,
         "storage_error": error, "v": (sha or "")[:12]}
        for aid, c, f, u, top, bot, status, error, sha in rows],
        "counts": counts, "per_layer": per_layer,
        "uploads": uploads, "upload_summary": attachment_upload_summary(site_id),
        "recovery": recovery, "limits": _FORM_LIMITS, "strat_per_layer": STRAT_PER_LAYER,
        "total_limit": ATTACH_TOTAL})


_MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
         "webp": "image/webp", "heic": "image/heic", "pdf": "application/pdf"}


@bp.get("/api/attachment/<site_id>/<int:attachment_id>")
def api_attachment_file(site_id, attachment_id):
    """One stored file of the owner's pit, as it was uploaded; with ?small, a
    small picture of it. ?v, the start of its fingerprint, makes the address
    that of these very bytes, so the browser may keep what it got."""
    conn = get_conn()
    try:
        row = conn.execute(
            """SELECT s.export_folder,s.pending_export_folder,
                      a.category,a.filename,a.top_cm,a.bottom_cm,a.sha256
               FROM attachments a JOIN sites s ON s.site_id=a.site_id
               WHERE a.attachment_id=? AND a.site_id=? AND s.owner=? AND a.pending_delete=0""",
            (attachment_id, site_id, current_user())).fetchone()
    finally:
        conn.close()
    if not row or not row[0] or row[1]:
        abort(404)
    folder, _pending, category, filename, top_cm, bottom_cm, sha = row
    path = os.path.join(EXPORT_DIR, folder,
                        *target_relpath(category, top_cm, bottom_cm, filename).split("/"))
    mime = _MIME.get(filename.rsplit(".", 1)[-1].lower())
    if mime is None or not os.path.isfile(path):
        abort(404)
    if "small" in request.args:
        picture = thumbnails.small_jpeg(path) if mime.startswith("image/") else None
        if picture is None:
            abort(415)
        response = Response(picture, mimetype="image/jpeg")
    else:
        from flask import send_file
        response = send_file(path, mimetype=mime, download_name=filename, conditional=True)
    kept = sha and request.args.get("v") == sha[:12]
    response.headers["Cache-Control"] = "private, max-age=31536000, immutable" if kept else "private, no-cache"
    response.headers["Vary"] = AUTH_HEADER
    return response


@bp.post("/api/attachment-queue/<site_id>/<queue_id>/cancel")
def api_cancel_attachment_queue(site_id, queue_id):
    try:
        result = cancel_attachment_upload(site_id, queue_id)
    except ValueError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), 400
    if not result.get("ok"):
        return jsonify(result), 409
    return jsonify(result)


@bp.post("/api/attachments/<site_id>/reconcile")
def api_reconcile_attachments(site_id):
    result = reconcile_site(site_id, current_user(), full=True)
    code = 200 if result.get("ok") else (404 if result.get("missing_site") else 409)
    return jsonify(result), code


@bp.post("/api/attachment/<site_id>/<int:attachment_id>/delete")
def api_delete_attachment(site_id, attachment_id):
    try:
        result = begin_delete(site_id, attachment_id, current_user())
    except Exception:
        logging.getLogger(__name__).exception("attachment deletion failed")
        return jsonify({"ok": False, "recoverable": True,
                        "msg": "Attachment deletion needs recovery. Retry or review the server log."}), 500
    if not result.get("ok"):
        return jsonify(result), (404 if result.get("missing") else 409)
    return jsonify(result)


@bp.post("/api/attach/<site_id>")
def api_attach(site_id):
    """Stage/convert one outbox item, then serialize only publication."""
    return _api_attach(site_id)


def _api_attach(site_id):
    """Bounded-memory intake and HEIC preparation outside the storage lock."""
    category = (request.form.get("category") or "").strip()
    top_cm = _num_or_none(request.form.get("top_cm"))
    bottom_cm = _num_or_none(request.form.get("bottom_cm"))
    try:
        queue_id = normalize_queue_id(request.form.get("queue_id"))
    except ValueError as exc:
        return jsonify({"ok": False, "msg": str(exc)}), 400
    if category not in ATTACH_CATEGORIES:
        return jsonify({"ok": False, "msg": "Unknown attachment category."}), 400
    f = request.files.get("file")
    if f is None:
        return jsonify({"ok": False, "msg": "No file in request."}), 400
    try:
        inbound = stage_upload_stream(f.stream, max_bytes=ATTACH_MAX_BYTES)
    except EmptyUpload:
        return jsonify({"ok": False, "msg": "Empty file."}), 400
    except UploadTooLarge:
        return jsonify({"ok": False, "msg": f"File exceeds the {ATTACHMENT_MAX_MB} MB limit."}), 413

    converted = None
    try:
        original_filename = os.path.basename(f.filename or "")
        ext = _sniff(inbound.head)
        if ext is None:
            return jsonify({"ok": False,
                            "msg": "Unsupported file type (JPEG, PNG, WebP, HEIC or PDF)."}), 415
        if category != "sheet" and ext == "pdf":
            return jsonify({"ok": False, "msg": "PDF is accepted for the pit sheet only."}), 415

        # HEIC decoding is deliberately outside the global storage lifecycle
        # lock. Its own bounded semaphore limits decoded-pixel RAM while other
        # users can continue archive/attachment filesystem operations. Input
        # and JPEG output both stay disk-backed beneath .upload-staging.
        source_path = inbound.path
        digest = inbound.sha256
        converted_from = None
        if ext == "heic":
            converted = convert_heic_to_jpeg(inbound.path)
            if converted is not None:
                source_path = converted.path
                digest = converted.sha256
                ext = "jpg"
                converted_from = "heic"

        # Acquire the shared lifecycle lock only after conversion has released
        # its HEIC permit. The authoritative pit/manifest state is re-read below
        # before any bytes are adopted into the scientific archive.
        with attachment_lock():
            return _api_attach_prepared_locked(
                site_id, category, top_cm, bottom_cm, queue_id,
                original_filename, inbound, source_path, digest, ext, converted_from
            )
    finally:
        # Conversion output is either atomically adopted below or remains a
        # scratch file after rejection/failure. In both cases cleanup is safe.
        if converted is not None:
            cleanup_staged_upload(converted.path)
        cleanup_staged_upload(inbound.path)


def _api_attach_prepared_locked(site_id, category, top_cm, bottom_cm, queue_id,
                                original_filename, inbound, source_path, digest, ext,
                                converted_from):
    """Validate/publish one prepared disk-staged upload; caller holds lifecycle lock."""
    client_digest = inbound.sha256
    original_size = inbound.size_bytes

    # Finish any publication left by a lost response or process crash before
    # deciding whether this retry still needs to write bytes.
    reconcile_site(site_id, current_user(), full=False)

    conn = get_conn()
    reserved = False
    export_folder = None
    target_rel = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT s.raw_json,s.export_folder,s.pending_export_folder FROM sites s "
            "WHERE s.site_id=? AND s.owner=?", (site_id, current_user())).fetchone()
        if row is None:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "msg": trash.deleted_message(site_id)
                            or "Archive the pit before attaching files."}), 404
        if row[2] is not None or not row[1]:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "msg": "Finish archive recovery before attaching files."}), 409
        export_folder = row[1]

        expected = conn.execute(
            """SELECT u.site_id,u.status,u.category,u.original_filename,
                      u.size_bytes,u.client_sha256,u.top_cm,u.bottom_cm,
                      u.attachment_id,a.filename,
                      COALESCE(a.storage_status,'stored'),u.publication_state
               FROM attachment_uploads u
               LEFT JOIN attachments a ON a.attachment_id=u.attachment_id
               WHERE u.queue_id=?""", (queue_id,)).fetchone()
        if expected is None:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "expected": False, "queue_id": queue_id,
                            "msg": "This photograph is not registered. Archive Changes first, then retry."}), 409
        if expected[0] != site_id:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "msg": "This photo queue item belongs to another pit."}), 409
        if expected[1] == "cancelled":
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "cancelled": True, "queue_id": queue_id,
                            "msg": "This queued photograph was cancelled."}), 409
        if expected[1] == "stored":
            if expected[8] is None or expected[9] is None:
                conn.execute("ROLLBACK")
                return jsonify({"ok": False, "queue_id": queue_id,
                                "msg": "Stored upload metadata is missing its attachment; recovery is required."}), 409
            if expected[10] != "missing":
                conn.execute("ROLLBACK")
                return jsonify({"ok": True, "duplicate": True, "idempotent": True,
                                "queue_id": queue_id, "attachment_id": expected[8],
                                "filename": expected[9], "category": expected[2],
                                "msg": "This queued photograph was already stored."})
            # Reconciliation found that the DB row survived but its file did
            # not. The same queue ID may now repair that attachment in place.
            conn.execute(
                """UPDATE attachment_uploads SET status='pending',last_error=NULL,
                   publication_state=NULL,staged_relpath=NULL,target_relpath=NULL,
                   server_sha256=NULL,updated_at=datetime('now') WHERE queue_id=?""",
                (queue_id,))
            expected = list(expected)
            expected[1] = "pending"
        if expected[11] is not None:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "This upload has an unresolved publication operation; retry recovery first."}), 409

        def same_num(a, b):
            return a is None and b is None or (
                a is not None and b is not None and abs(float(a) - float(b)) < 1e-9)

        if expected[2] != category or not same_num(expected[6], top_cm) or not same_num(expected[7], bottom_cm):
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "Upload category or layer interval does not match its archive manifest."}), 409
        if expected[3] != original_filename:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "Upload filename does not match its archive manifest."}), 409
        if expected[4] is not None and expected[4] != original_size:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "Upload size does not match its archive manifest."}), 409
        if expected[5] and expected[5] != client_digest:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "Upload checksum does not match its archive manifest."}), 409

        m = (json.loads(row[0]) or {}).get("meta") or {}
        missing_match = conn.execute(
            """SELECT attachment_id FROM attachments WHERE site_id=? AND category=?
               AND pending_delete=0 AND storage_status='missing' AND sha256=?
               AND COALESCE(top_cm,-999)=? AND COALESCE(bottom_cm,-999)=?""",
            (site_id, category, digest,
             top_cm if top_cm is not None else -999,
             bottom_cm if bottom_cm is not None else -999)).fetchone()
        repairing_missing = missing_match is not None
        counts = dict(conn.execute(
            "SELECT category,COUNT(*) FROM attachments WHERE site_id=? AND pending_delete=0 GROUP BY category",
            (site_id,)).fetchall())
        if category == "stratigraphy" and top_cm is not None:
            n_here = conn.execute(
                "SELECT COUNT(*) FROM attachments WHERE site_id=? AND category='stratigraphy' "
                "AND pending_delete=0 AND top_cm IS ? AND bottom_cm IS ?",
                (site_id, top_cm, bottom_cm)).fetchone()[0]
            if n_here - (1 if repairing_missing else 0) >= STRAT_PER_LAYER:
                conn.execute("ROLLBACK")
                return jsonify({"ok": False,
                                "msg": f"Limit reached for this layer ({STRAT_PER_LAYER} photos)."}), 409
        elif counts.get(category, 0) - (1 if repairing_missing else 0) >= _FORM_LIMITS[category]:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False,
                            "msg": f"Limit reached for {category} ({_FORM_LIMITS[category]} files)."}), 409
        if sum(counts.values()) - (1 if repairing_missing else 0) >= ATTACH_TOTAL:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "msg": "Attachment limit reached for this pit."}), 409
        if category == "sheet" and counts.get("sheet", 0) >= 1:
            prev_pdf = conn.execute(
                "SELECT 1 FROM attachments WHERE site_id=? AND category='sheet' "
                "AND pending_delete=0 AND COALESCE(storage_status,'stored')='stored' AND filename LIKE '%.pdf'", (site_id,)).fetchone()
            if prev_pdf or ext == "pdf":
                conn.execute("ROLLBACK")
                return jsonify({"ok": False,
                                "msg": "The sheet is either one PDF or up to three images."}), 409

        already = conn.execute(
            "SELECT attachment_id,filename FROM attachments WHERE site_id=? AND category=? "
            "AND pending_delete=0 AND COALESCE(storage_status,'stored')='stored' AND sha256=? AND COALESCE(top_cm,-999)=? "
            "AND COALESCE(bottom_cm,-999)=?",
            (site_id, category, digest,
             top_cm if top_cm is not None else -999,
             bottom_cm if bottom_cm is not None else -999)).fetchone()
        if already:
            conn.execute(
                """UPDATE attachment_uploads SET status='stored',attachment_id=?,
                   last_error=NULL,publication_state=NULL,staged_relpath=NULL,
                   target_relpath=NULL,server_sha256=?,updated_at=datetime('now')
                   WHERE queue_id=?""", (already[0], digest, queue_id))
            conn.execute("COMMIT")
            where = layer_folder(top_cm, bottom_cm)
            return jsonify({"ok": True, "duplicate": True, "queue_id": queue_id,
                            "attachment_id": already[0], "filename": already[1],
                            "category": category, "layer": where,
                            "msg": (f"Already attached to {where}" if where
                                    else f"Already attached as {already[1]}")
                                   + ", so it was not added again."})

        sub = safe_name(_pit_subfolder(m), "pit")
        # But for capitals: on most disks of a Mac or a PC those are one name.
        used = {r[0].lower() for r in conn.execute(
            "SELECT filename FROM attachments WHERE site_id=? AND category=?",
            (site_id, category))}
        for (rel,) in conn.execute(
            """SELECT target_relpath FROM attachment_uploads
               WHERE site_id=? AND status='pending' AND target_relpath IS NOT NULL""",
            (site_id,)):
            used.add(os.path.basename(rel).lower())
        for nn in itertools.count(counts.get(category, 0) + 1):
            fname = f"{sub}_{category}_{nn:02d}.{ext}"
            target_rel = target_relpath(category, top_cm, bottom_cm, fname)
            # nor one that a file has which someone put there by hand
            if fname.lower() not in used and not os.path.lexists(
                    os.path.join(EXPORT_DIR, export_folder, target_rel)):
                break
        cur = conn.execute(
            """UPDATE attachment_uploads SET publication_state='reserved',
               target_relpath=?,server_sha256=?,staged_relpath=NULL,last_error=NULL,
               updated_at=datetime('now')
               WHERE queue_id=? AND status='pending' AND publication_state IS NULL""",
            (target_rel, digest, queue_id))
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            return jsonify({"ok": False, "queue_id": queue_id,
                            "msg": "Another request is already publishing this photograph."}), 409
        conn.execute("COMMIT")
        reserved = True
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()

    staged_rel = None
    try:
        staged_rel = adopt_staged_file(
            export_folder, queue_id, source_path, site_id=site_id, owner=current_user()
        )
        conn = get_conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """UPDATE attachment_uploads SET publication_state='staged',
                   staged_relpath=?,last_error=NULL,updated_at=datetime('now')
                   WHERE queue_id=? AND status='pending' AND publication_state='reserved'""",
                (staged_rel, queue_id))
            if cur.rowcount != 1:
                raise RuntimeError("Upload reservation changed before staging completed.")
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            remove_relpath(export_folder, staged_rel)
            raise
        finally:
            conn.close()
    except Exception:
        if reserved:
            conn = get_conn()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    """UPDATE attachment_uploads SET publication_state=NULL,
                       staged_relpath=NULL,target_relpath=NULL,server_sha256=NULL,
                       last_error=?,updated_at=datetime('now')
                       WHERE queue_id=? AND status='pending'""", ("Attachment staging failed; retry from the browser outbox.", queue_id))
                conn.execute("COMMIT")
            except Exception:
                try:
                    conn.execute("ROLLBACK")
                except Exception:
                    pass
            finally:
                conn.close()
        logging.getLogger(__name__).exception("attachment staging failed")
        return jsonify({"ok": False, "queue_id": queue_id,
                        "msg": "Could not stage attachment. The queued copy was retained for retry."}), 500

    try:
        result = recover_upload(queue_id, current_user())
    except Exception:
        logging.getLogger(__name__).exception("attachment publication recovery failed")
        return jsonify({"ok": False, "queue_id": queue_id,
                        "recoverable": True,
                        "msg": "Attachment publication needs recovery. Retry or review the server log."}), 500
    if not result.get("ok"):
        return jsonify({"ok": False, "queue_id": queue_id,
                        "recoverable": True,
                        "msg": result.get("msg") or "Attachment publication remains pending."}), 409
    response_data = {"ok": True, "queue_id": queue_id,
                     "attachment_id": result["attachment_id"],
                     "filename": result.get("filename"), "category": category}
    if result.get("duplicate"):
        response_data["duplicate"] = True
        response_data["msg"] = "These bytes were already stored for this pit."
    if converted_from and not response_data.get("duplicate"):
        response_data["converted_from"] = converted_from
        response_data["msg"] = f"Converted from {converted_from.upper()} to JPEG (full resolution)."
    return jsonify(response_data)

