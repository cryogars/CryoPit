"""CryoPit — snow pit field data logger.

Run it:
    python -m cryopit                      # waitress (or Flask dev fallback)
    waitress-serve --call cryopit:make_app # any WSGI server with one process

Configuration is env-driven (CRYOPIT_*); see docs/CONFIGURATION.md.
"""
from __future__ import annotations

__version__ = "1.2.2"


def make_app():
    """Initialize the database and return the production-configured Flask app."""
    import ipaddress
    import logging
    import os
    import re
    import sqlite3
    import time
    import uuid
    from pathlib import Path

    from flask import Flask, Response, g, jsonify, request
    from werkzeug.exceptions import HTTPException

    from .auth import current_user, unforeseen
    from .config import (ALLOWED_HOSTS, CSRF_TTL_SECONDS, DATA_DIR, DB_PATH, ENABLE_HSTS, EXPORT_DIR,
                         HOST, PORT, LOG_LEVEL, MAX_BODY_MB,
                         RATE_LIMIT_PREVIEWS_PER_MINUTE,
                         RATE_LIMIT_UPLOADS_PER_MINUTE,
                         RATE_LIMIT_WRITES_PER_MINUTE, SECRET_KEY,
                         validate_config)
    from .db import get_conn, init_db, sqlite_problem
    from .fileutil import DISK_AWAY, disk_problem, stop_reason
    from .security import SlidingWindowLimiter, validate_csrf_token
    from .storage_lifecycle import hold_running_mark, in_maintenance
    from .web import _page, bp

    validate_config()
    # before anything opens the database: on a deadlocking SQLite, refuse
    problem = sqlite_problem()
    if problem:
        raise SystemExit(problem)
    # And before anything is cleared away below: a second CryoPit took the
    # photograph that was arriving in the first for one left half done.
    if not hold_running_mark(DATA_DIR):
        raise SystemExit(f"\nCryoPit is already running with the pits in {DATA_DIR}.\n"
                         "Close that one first, then start CryoPit again.")
    try:
        init_db()
    except (OSError, sqlite3.Error) as exc:
        reason = stop_reason(exc, DATA_DIR)
        if reason is None:
            raise
        raise SystemExit(f"\nCryoPit cannot use its data in {DATA_DIR}.\n{reason}") from exc

    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_BODY_MB * 1024 * 1024,
        SECRET_KEY=SECRET_KEY,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=ENABLE_HSTS,
        MAINTENANCE_WAIT_SECONDS=15,
    )
    app.logger.setLevel(getattr(logging, LOG_LEVEL))
    app.register_blueprint(bp)
    # The page this process serves, built now with the code it runs: after an
    # update on disk, it is the page served until a restart (web._page()).
    try:
        _page()
    except Exception:
        app.logger.exception("building the page at startup failed")
    limiter = SlidingWindowLimiter()
    # Besides IP addresses: localhost, the configured names, and the bind
    # address when it is a name.
    known_hosts = {"localhost", *ALLOWED_HOSTS, HOST.strip().lower().rstrip(".")} - {""}

    def _known_host(host):
        """True for a Host header CryoPit answers to: an IP address, or a
        name in known_hosts. A web page can point a name of its own at this
        computer (DNS rebinding) but cannot make it one of these."""
        name = (host[1:host.find("]")] if host.startswith("[")      # [IPv6]:port
                else host.rsplit(":", 1)[0]).lower().rstrip(".")
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return name in known_hosts
    request_id_re = re.compile(r"^[A-Za-z0-9._-]{8,96}$")
    public_health = {"/healthz", "/readyz"}
    safe_methods = {"GET", "HEAD", "OPTIONS"}

    # Finish journaled attachment operations left by a process crash. A
    # reconciliation error must not make the whole application unavailable;
    # the affected pit remains recoverable through its attachment UI/API.
    try:
        from .attachment_storage import reconcile_all
        reconcile_all(none_arriving=True)
    except Exception:
        app.logger.exception("startup attachment reconciliation failed")

    # Recently Deleted: each folder where the database says its pit is (a
    # crash can stop a delete or restore between the two), and pits deleted
    # more than 30 days ago removed.
    try:
        from .trash import settle_all
        settle_all()
    except Exception:
        app.logger.exception("startup Recently Deleted settle failed")

    # A file made for sending is scratch, not an archive product. Normally it goes
    # an hour after it was last asked for (send.py); this startup sweep covers
    # process kills, host restarts, and power failures.
    try:
        from .download_staging import sweep_staged_downloads
        swept = sweep_staged_downloads()
        if swept:
            app.logger.info("removed %d stale staged download(s)", swept)
    except Exception:
        app.logger.exception("startup download-staging cleanup failed")

    # Inbound upload scratch is likewise non-scientific state. Normal request
    # cleanup removes it; this sweep covers interruption before the handler can
    # reject or atomically adopt the staged bytes.
    try:
        from .upload_staging import sweep_staged_uploads
        swept = sweep_staged_uploads()
        if swept:
            app.logger.info("removed %d stale staged upload(s)", swept)
    except Exception:
        app.logger.exception("startup upload-staging cleanup failed")

    @app.before_request
    def _security_boundary():
        supplied_request_id = request.headers.get("X-Request-ID", "")
        g.request_id = (supplied_request_id if request_id_re.fullmatch(supplied_request_id)
                        else uuid.uuid4().hex)
        if request.path in public_health:
            return None
        if not _known_host(request.host):
            from flask import abort
            abort(400, description=(
                f"CryoPit does not answer to the name {request.host.rsplit(':', 1)[0]}. "
                f"Open it as http://localhost:{PORT} or by its IP address, or add the "
                "name to CRYOPIT_ALLOWED_HOSTS in .env."))

        user = current_user()  # fail closed in trusted-proxy mode
        g.cryopit_user = user

        if request.path.startswith("/api/"):
            # Its drive was pulled out, or someone moved it: say so, and make no
            # second, empty one in its place.
            if not os.path.isfile(DB_PATH):
                from flask import abort
                abort(503, description=DISK_AWAY)
            if request.method not in safe_methods:
                # A backup keeps changes out for a few seconds: wait for it.
                give_up = time.monotonic() + app.config["MAINTENANCE_WAIT_SECONDS"]
                while in_maintenance(EXPORT_DIR):
                    if time.monotonic() > give_up:
                        from flask import abort
                        abort(503, description="CryoPit is being backed up or combined with "
                                               "another one. Try again in a moment.")
                    time.sleep(0.1)
            fetch_site = request.headers.get("Sec-Fetch-Site")
            if fetch_site and fetch_site not in {"same-origin", "none"}:
                from flask import abort
                abort(403, description="Cross-site API requests are not permitted.")

            if request.method not in safe_methods:
                token = request.headers.get("X-CryoPit-CSRF", "")
                if not validate_csrf_token(token, user, SECRET_KEY,
                                           ttl_seconds=CSRF_TTL_SECONDS):
                    # Marked so the browser can tell an expired token (fetch
                    # a fresh one and resend) from any other 403.
                    g.csrf_invalid = True
                    from flask import abort
                    abort(403, description="Missing or invalid CryoPit CSRF token.")

                # A file from someone comes in pieces, and one to send goes a pit
                # at a time, as photographs do.
                if request.path.startswith(("/api/attach/", "/api/add", "/api/send")):
                    bucket, limit = "upload", RATE_LIMIT_UPLOADS_PER_MINUTE
                elif request.path == "/api/profile":
                    bucket, limit = "preview", RATE_LIMIT_PREVIEWS_PER_MINUTE
                else:
                    bucket, limit = "write", RATE_LIMIT_WRITES_PER_MINUTE
                allowed, retry_after = limiter.check(f"{user}\0{bucket}", limit)
                if not allowed:
                    g.retry_after = retry_after
                    from flask import abort
                    abort(429, description="Too many requests; retry shortly.")
        return None

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )
        # The current no-build UI uses inline scripts, styles, and event
        # handlers. CSP still closes every other source: the page needs nothing
        # from another server, so nothing may come from one.
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'none'; object-src 'none'; "
            "frame-ancestors 'none'; form-action 'self'; connect-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; font-src 'self'; "
            "img-src 'self' data: blob:",
        )
        response.headers.setdefault("X-Robots-Tag", "noindex, nofollow, noarchive")
        if request.path.startswith("/api/") or request.path in public_health:
            response.headers.setdefault("Cache-Control", "no-store")
        if ENABLE_HSTS:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        response.headers["X-Request-ID"] = getattr(g, "request_id", uuid.uuid4().hex)
        retry_after = getattr(g, "retry_after", None)
        if retry_after:
            response.headers["Retry-After"] = str(retry_after)
        return response

    @app.errorhandler(HTTPException)
    def _http_error(exc):
        description = exc.description if isinstance(exc.description, str) else exc.name
        if request.path.startswith("/api/"):
            body = {"ok": False, "msg": description,
                    "request_id": getattr(g, "request_id", None)}
            if getattr(g, "csrf_invalid", False):
                body["error"] = "csrf_invalid"
            response = jsonify(body)
            response.status_code = exc.code or 500
            return response
        return Response(f"{exc.code} {exc.name}\n{description}\n",
                        status=exc.code, mimetype="text/plain")

    @app.errorhandler(Exception)
    def _unexpected_error(exc):
        said = unforeseen(app.logger, f"unhandled request error path={request.path}")
        if request.path.startswith("/api/"):
            return jsonify({
                "ok": False,
                "msg": disk_problem(exc, DATA_DIR) or said,
                "request_id": getattr(g, "request_id", None),
            }), 500
        return Response("500 Internal Server Error\n", status=500, mimetype="text/plain")

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "service": "cryopit", "version": __version__})

    @app.get("/readyz")
    def readyz():
        try:
            conn = get_conn()
            try:
                conn.execute("SELECT 1").fetchone()
            finally:
                conn.close()
            export = Path(EXPORT_DIR)
            export.mkdir(parents=True, exist_ok=True)
            if in_maintenance(export):
                return jsonify({"ok": False, "service": "cryopit", "maintenance": True}), 503
            if not os.access(export, os.R_OK | os.W_OK | os.X_OK):
                raise PermissionError("export directory is not readable and writable")
        except Exception:
            app.logger.exception("readiness check failed")
            return jsonify({"ok": False, "service": "cryopit"}), 503
        return jsonify({"ok": True, "service": "cryopit"})

    return app


create_app = make_app
