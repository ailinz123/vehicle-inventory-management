"""Application factory. Starting the app never initializes or resets its database."""

import os
import secrets
from pathlib import Path

import click
from flask import Flask, g, render_template, session
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException

from .models import Customer, DemoState, InternalUser
from .seed import DEMO_NOW, initialize_database
from .database_backup import backup_database
from .clock import Clock, clock_now
from .database_mode import DatabaseModeError
from .resources import DatabaseResources


def create_app(test_config=None, *, resource_provider=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("INVENTORY_SECRET_KEY") or secrets.token_hex(32),
        DATABASE_URL=os.environ.get("INVENTORY_DATABASE_URL"),
        DEMO_MODE=os.environ.get("INVENTORY_DEMO_MODE", "true").lower() == "true",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=16384,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config["DATABASE_URL"]:
        filename = "inventory.sqlite" if app.config["DEMO_MODE"] else "inventory-ordinary.sqlite"
        app.config["DATABASE_URL"] = "sqlite:///" + str(Path(app.instance_path) / filename)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    engine = create_engine(app.config["DATABASE_URL"])

    @event.listens_for(engine, "connect")
    def sqlite_integrity(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    factory = sessionmaker(bind=engine)
    app.extensions["db_engine"] = engine
    app.extensions["db_session_factory"] = factory
    app.extensions["clock"] = Clock(app.config["DEMO_MODE"], engine)

    @app.before_request
    def load_context():
        g.now = DEMO_NOW  # Only used to render an uninitialized-database error.
        g.account = None
        g.account_kind = session.get("account_kind")
        g.resources = resource_provider() if resource_provider else DatabaseResources(
            app.extensions["db_engine"], app.extensions["db_session_factory"], app.extensions["clock"])
        if g.resources is None:
            g.now = None
            return  # Public sandbox landing/static requests have no database.
        g.db = g.resources.sessions()
        state = g.db.get(DemoState, 1)
        if state is None:
            from flask import abort
            abort(503, description="The demo clock needs initialization. Run init-db; existing data will be preserved.")
        g.generation = state.generation
        if session.get("generation", state.generation) != state.generation:
            session.clear()
            g.account_kind = None
        session["generation"] = state.generation
        g.now = clock_now(g.resources.clock, g.db)
        model = {"internal": InternalUser, "customer": Customer}.get(g.account_kind)
        identifier = session.get("account_id")
        if model is not None and isinstance(identifier, int):
            g.account = g.db.get(model, identifier)
        if g.account is not None and g.account_kind == "internal" and g.account.role not in ("Sales Consultant", "Regional BA"):
            g.account = None

    @app.teardown_request
    def close_context(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.cli.command("init-db")
    @click.option("--reset", is_flag=True, help="Explicitly replace all local demo data with the preset scenario.")
    @click.option("--dataset", type=click.Choice(["controlled", "general"]), default="controlled",
                  show_default=True, help="Scenario to seed into an empty or explicitly reset database.")
    def init_db(reset, dataset):
        """Create and seed the database independently of server startup."""
        if reset and not app.config["DEMO_MODE"]:
            raise click.ClickException("Scenario reset is available only in Demo Mode.")
        def backup_for_reset():
            try:
                backup = backup_database(engine)
            except Exception as error:
                raise click.ClickException(f"Backup failed; database was not reset: {error}") from error
            if backup:
                click.echo(f"Verified backup saved: {backup}")
        try:
            created = initialize_database(engine, reset=reset, dataset=dataset,
                                          demo_mode=app.config["DEMO_MODE"], before_reset=backup_for_reset)
        except click.ClickException:
            raise
        except Exception as error:
            raise click.ClickException(f"Database initialization/reset failed; changes were rolled back: {error}") from error
        click.echo(f"Demo database initialized ({dataset})." if created else
                   "Database already initialized; existing data preserved. Dataset selection applies only to empty databases or explicit --reset.")

    @app.errorhandler(HTTPException)
    def http_error(error):
        return render_template("error.html", code=error.code, message=error.description), error.code

    @app.errorhandler(DatabaseModeError)
    def mode_error(error):
        return render_template("error.html", code=503, message=str(error)), 503

    @app.errorhandler(OperationalError)
    def database_error(error):
        if "no such table" in str(error.orig) or "no such column" in str(error.orig):
            return render_template("error.html", code=503, message="The database needs initialization or a schema upgrade. Run init-db as described in the README; existing records will be preserved."), 503
        app.logger.exception("Database access failed")
        return render_template("error.html", code=503, message="The database is temporarily unavailable. Please try again."), 503

    @app.after_request
    def response_headers(response):
        if g.get("settlement_pending"):
            if response.status_code < 500:
                g.db.commit()
            else:
                g.db.rollback()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = "no-store"
        return response

    from .routes import bp, csrf_token
    app.register_blueprint(bp)
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.filters["money"] = lambda amount: f"CNY {amount // 100:,}.{amount % 100:02d}"
    return app
