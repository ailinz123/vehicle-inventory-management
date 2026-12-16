"""Opt-in Render factory; the local application factory remains unchanged."""

import hashlib
import os
import secrets
import tempfile
import time
from collections import deque
from datetime import timedelta
from pathlib import Path
from threading import Lock

from flask import Response, g, request

from . import create_app
from .demo import parse_target
from .seed import initialize_database


class WindowLimit:
    """Bounded, process-wide limits: deploy with exactly one Gunicorn worker."""

    def __init__(self, limit):
        self.limit = limit
        self.events = deque()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            self._expire()
            if len(self.events) >= self.limit:
                return False
            self.events.append(time.monotonic())
            return True

    def blocked(self):
        with self.lock:
            self._expire()
            return len(self.events) >= self.limit

    def _expire(self):
        while self.events and self.events[0] <= time.monotonic() - 60:
            self.events.popleft()


def create_online_app(*, data_directory=None):
    password = os.environ.get("INVENTORY_DEMO_PASSWORD", "")
    secret = os.environ.get("INVENTORY_SECRET_KEY", "")
    if len(password) < 16 or len(secret) < 32 or password == secret:
        raise RuntimeError("Set distinct INVENTORY_DEMO_PASSWORD (16+ characters) and "
                           "INVENTORY_SECRET_KEY (32+ characters) environment variables.")
    directory = Path(data_directory or Path(tempfile.gettempdir()) / "vehicle-inventory-render-demo").resolve()
    repository = Path(__file__).resolve().parents[1]
    if directory == repository or repository in directory.parents:
        raise RuntimeError("Online data must be outside the repository and its local instance directory.")
    directory.mkdir(parents=True, exist_ok=True)
    app = create_app({
        "SECRET_KEY": secret,
        "DATABASE_URL": "sqlite:///" + (directory / "online.sqlite").as_posix(),
        "DEMO_MODE": True,
        "ONLINE_DEMO": True,
        "SESSION_COOKIE_NAME": "inventory_online_session",
        "SESSION_COOKIE_SECURE": True,
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
    })
    engine = app.extensions["db_engine"]
    try:
        created = initialize_database(engine, dataset="general", demo_mode=True)
        with engine.connect() as connection:
            if connection.exec_driver_sql("PRAGMA quick_check").scalar() != "ok":
                raise RuntimeError("Online SQLite integrity check failed; no reset attempted.")
    except Exception:
        engine.dispose()
        raise
    app.logger.info("Online demo database %s", "initialized (general)" if created else "preserved")
    # No credentials in config, response bodies, URLs, or logs.
    expected = hashlib.sha256(password.encode("utf-8")).digest()
    attempts, writes, clock_changes = WindowLimit(20), WindowLimit(60), WindowLimit(6)

    def plain(message, status, **headers):
        return Response(message + "\n", status=status, mimetype="text/plain", headers=headers)

    def gate():
        if request.path == "/healthz" and request.method in ("GET", "HEAD"):
            return plain("ok", 200)
        if attempts.blocked():
            return plain("Too many access attempts. Retry in 60 seconds.", 429, **{"Retry-After": "60"})
        auth = request.authorization
        valid = (auth is not None and auth.type == "basic" and auth.username == "demo"
                 and secrets.compare_digest(
                     hashlib.sha256((auth.password or "").encode("utf-8")).digest(), expected))
        if not valid:
            attempts.allow()
            return plain("Private portfolio demo. Access password required.", 401,
                         **{"WWW-Authenticate": 'Basic realm="Portfolio demo", charset="UTF-8"'})
        if request.endpoint == "web.demo_reset":
            return plain("Reset and backup are disabled in this shared online demo.", 403)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not writes.allow():
            return plain("Shared demo write limit reached. Retry in 60 seconds.", 429, **{"Retry-After": "60"})
        if request.endpoint == "web.demo_advance" and not clock_changes.allow():
            return plain("Shared clock limit reached. Retry in 60 seconds.", 429, **{"Retry-After": "60"})

    # Run authentication before the local factory opens a request DB session.
    app.before_request_funcs[None].insert(0, gate)

    @app.before_request
    def bound_clock():
        if request.endpoint == "web.demo_advance" and request.form.get("target"):
            try:
                if parse_target(request.form["target"]) > g.now + timedelta(days=1):
                    return plain("Online clock advances are limited to 24 hours per request.", 400)
            except (ValueError, OverflowError):
                return plain("Invalid online clock target.", 400)

    @app.after_request
    def online_headers(response):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    return app
