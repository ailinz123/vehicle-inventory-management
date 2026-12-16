"""Public interactive demo, isolated from local and password-protected entry points."""
import hashlib
import os
import re
import tempfile
from datetime import timedelta
from pathlib import Path

from flask import Blueprint, Response, abort, g, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy.exc import DBAPIError, OperationalError

from . import create_app
from .demo import parse_target
from .routes import verify_csrf
from .sandbox_store import SandboxLimits, SandboxStore, SandboxUnavailable


SANDBOX_COOKIE = "inventory_sandbox"


def create_sandbox_app(*, data_directory=None, limits=None, now=None):
    secret = os.environ.get("INVENTORY_SECRET_KEY", "")
    if len(secret) < 32:
        raise RuntimeError("Set INVENTORY_SECRET_KEY to a random value of at least 32 characters.")
    limits = limits or SandboxLimits()
    store = SandboxStore(data_directory or Path(tempfile.gettempdir()) / "vehicle-inventory-public-sandboxes",
                         limits, now=now)
    signer = URLSafeSerializer(secret, salt="inventory-public-sandbox-v1")
    app = create_app({
        "SECRET_KEY": secret, "DATABASE_URL": "sqlite:///:memory:",
        "DEMO_MODE": True, "ONLINE_DEMO": False, "PUBLIC_SANDBOX": True,
        "SANDBOX_LIMITS": limits, "SESSION_COOKIE_NAME": "inventory_public_session",
        "SESSION_COOKIE_SECURE": True, "PERMANENT_SESSION_LIFETIME": timedelta(hours=1),
    }, resource_provider=lambda: g.sandbox.resources if g.get("sandbox") else None)
    app.extensions["sandbox_store"] = store
    app.extensions["sandbox_signer"] = signer
    bp = Blueprint("sandbox", __name__)

    def clear_identity():
        session.clear()
        g.clear_sandbox_cookie = True

    def problem(message, code):
        response = app.make_response((render_template("sandbox_landing.html", message=message, code=code), code))
        if code in (429, 503):
            response.headers["Retry-After"] = "60"
        return response

    def identify():
        token = request.cookies.get(SANDBOX_COOKIE)
        if not token or len(token) > 256:
            return None
        try:
            identifier = signer.loads(token)
        except BadSignature:
            return None
        if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{64}", identifier):
            return None
        return store.acquire(identifier)

    def gate():
        g.sandbox, g.now, g.account, g.account_kind = None, None, None, None
        g.generation = session.get("generation", "")
        store.cleanup()
        if request.path == "/healthz" and request.method in ("GET", "HEAD"):
            return Response("ok\n", mimetype="text/plain")
        if request.endpoint == "static":
            return
        ending = request.endpoint == "sandbox.end" and request.method == "POST"
        if not ending and not store.requests.allow():
            return problem("The demo is busy. Please wait a minute and try again.", 429)
        if request.endpoint is None:
            return  # Flask will issue 404/405 without opening a database.
        record = identify()
        if record is None:
            has_old_identity = request.cookies.get(SANDBOX_COOKIE) or session.get("sandbox_id")
            if has_old_identity:
                clear_identity()
            if request.endpoint in ("sandbox.landing", "web.home") and request.method in ("GET", "HEAD"):
                return render_template("sandbox_landing.html", message=(
                    "Your previous demo has ended or expired. Start a new demo to continue." if has_old_identity else None))
            if request.endpoint == "sandbox.start" and not has_old_identity:
                return
            return problem("Your demo has ended or expired. Return to Demo home and start a new session. No action was replayed.", 410)
        g.sandbox = record
        # Capture before the local loader can clear a stale generation session.
        g.previous_generation = session.get("generation")
        if session.get("sandbox_id") != record.identifier:
            session.clear()
            session["sandbox_id"] = record.identifier
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                return problem("Your session changed. Reload the page before submitting.", 409)
        if not ending and not record.requests.allow():
            return problem("Your demo request limit was reached. Wait a minute and try again.", 429)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            verify_csrf()
        if request.endpoint == "web.demo_reset" and request.method == "POST":
            if request.form.get("backup_requested") or request.form.get("dataset") != "general":
                return problem("Only a General Dataset reset without backup is available online.", 403)
            if not record.resets.allow() or not store.resets.allow():
                return problem("Reset is limited to once a minute. Please try again later.", 429)
        if request.endpoint == "web.demo_advance" and not record.clock_requests.allow():
            return problem("Demo Clock is limited to six requests a minute. Please try again later.", 429)
        if not ending:
            store.check_space()
            if record.path.stat().st_size > limits.database_bytes:
                return problem("Your demo reached its storage limit. End this demo and start again.", 507)
        record.last_seen = store.now()

    app.before_request_funcs[None].insert(0, gate)

    @app.before_request
    def validate_public_mutation():
        if not g.sandbox or request.method in ("GET", "HEAD", "OPTIONS"):
            return
        if g.get("previous_generation") not in (None, g.generation):
            abort(409, description="The scenario changed. Reload before submitting again.")
        if "generation" in request.form and request.form["generation"] != g.generation:
            abort(409, description="The scenario changed. Reload before submitting again.")
        if request.endpoint == "web.demo_advance" and request.form.get("target"):
            try:
                if parse_target(request.form["target"]) > g.now + timedelta(seconds=limits.clock_step_seconds):
                    abort(400, description="Advance the clock by at most 24 hours at a time.")
            except (ValueError, OverflowError):
                abort(400, description="Enter a valid clock target within the next 24 hours.")
        if request.endpoint == "web.demo_advance" and request.form.get("seconds", "").isdigit():
            if len(request.form["seconds"]) > 6 or int(request.form["seconds"]) > limits.clock_step_seconds:
                abort(400, description="Advance the clock by at most 24 hours at a time.")

    @bp.get("/sandbox")
    def landing():
        return render_template("sandbox_landing.html")

    @bp.post("/sandbox/start")
    def start():
        verify_csrf()
        if g.sandbox:
            return redirect(url_for("web.accounts"), code=303)
        if not store.creates.allow():
            return problem("New demos are limited to three a minute. Please try again shortly.", 429)
        try:
            record = store.create(start_key=hashlib.sha256(session["csrf"].encode()).hexdigest())
        except SandboxUnavailable:
            raise
        except Exception:
            app.logger.exception("Sandbox initialization failed")
            return problem("Your demo could not be created. Please try again later.", 503)
        session.clear()
        session["sandbox_id"] = record.identifier
        response = redirect(url_for("web.accounts"), code=303)
        response.set_cookie(SANDBOX_COOKIE, signer.dumps(record.identifier), secure=True,
                            httponly=True, samesite="Lax", path="/")
        return response

    @bp.post("/sandbox/end")
    def end():
        verify_csrf()
        if request.form.get("generation") != g.generation:
            abort(409, description="The scenario changed. Reload before ending your demo.")
        g.sandbox.ending = True
        clear_identity()
        return redirect(url_for("sandbox.landing"), code=303)

    @app.after_request
    def sandbox_headers(response):
        record = g.get("sandbox")
        if record and not record.ending:
            # Account switching and resetting intentionally clear the role session.
            session["sandbox_id"] = record.identifier
        if g.get("clear_sandbox_cookie"):
            response.delete_cookie(SANDBOX_COOKIE, secure=True, httponly=True, samesite="Lax")
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.teardown_request
    def release_resources(_error):
        # Flask teardown handlers run in reverse registration order. Close the
        # session here before releasing the lease; the local teardown then no-ops.
        db = g.pop("db", None)
        if db is not None:
            db.close()
        record = g.pop("sandbox", None)
        if record:
            store.release(record)

    @app.errorhandler(SandboxUnavailable)
    def unavailable(error):
        return problem(str(error), error.status)

    @app.errorhandler(DBAPIError)
    @app.errorhandler(OperationalError)
    def database_unavailable(error):
        app.logger.warning("Sandbox database operation failed: %s", type(error).__name__)
        full = "full" in str(error.orig).lower()
        return problem("Demo storage is unavailable. End this demo or try again later.", 507 if full else 503)

    @app.errorhandler(Exception)
    def unexpected_failure(error):
        # HTTPException and existing specific handlers keep their normal behavior.
        app.logger.exception("Sandbox request failed")
        return problem("This demo action could not finish. Reload the page and try again.", 500)

    app.register_blueprint(bp)
    return app
