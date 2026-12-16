"""Transactional global demo controls, isolated from business-role permissions."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from .database_backup import backup_database
from .models import AuditEvent, Customer, DemoState, InternalUser
from .database_mode import require_database_mode
from .reservations import Result, process_due
from .seed import replace_scenario, seed_dataset


def parse_target(value):
    try:
        target = datetime.fromisoformat(value)
        if target.tzinfo is not None:
            target = target.astimezone(timezone.utc).replace(tzinfo=None)
        return target
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Enter a valid UTC date and time.") from None


def validate_actor(db, demo_mode, kind, identifier, generation):
    if not demo_mode:
        return Result(False, "Demo controls are disabled in ordinary mode.", 403)
    require_database_mode(db, True)
    state = db.get(DemoState, 1)
    if state is None or generation != state.generation:
        return Result(False, "The demo scenario changed. Select an account again.", 409)
    model = {"internal": InternalUser, "customer": Customer}.get(kind)
    actor = db.get(model, identifier) if model and identifier else None
    if actor is None:
        return Result(False, "Select a simulated account to use demo controls.", 403)
    if kind == "internal" and actor.role not in ("Sales Consultant", "Regional BA"):
        return Result(False, "Select a valid simulated account.", 403)
    return None


def advance_clock(engine, demo_mode, kind, identifier, generation, *, delta=None, target=None):
    with Session(engine) as db:
        db.execute(text("BEGIN IMMEDIATE"))
        denied = validate_actor(db, demo_mode, kind, identifier, generation)
        if denied:
            return denied
        state = db.get(DemoState, 1)
        try:
            if (delta is None) == (target is None):
                return Result(False, "Choose one forward time increment or target.", 400)
            target = state.current_time + delta if delta is not None else target
            if target < state.current_time:
                return Result(False, "Time cannot move backward. Reset a scenario to restore its initial time.", 400)
            if target > datetime.max - timedelta(minutes=30):
                return Result(False, "The target is outside the supported date range.", 400)
        except (OverflowError, TypeError):
            return Result(False, "The target is outside the supported date range.", 400)
        # First reconcile any retained queue left by Increment 02 at the current
        # instant, then replay every expiry/promotion up to the requested target.
        process_due(db, state.current_time)
        process_due(db, target)
        state.current_time = target
        db.add(AuditEvent(event_at=target, recorded_at=target,
                          actor_type="Internal User" if kind == "internal" else "Customer",
                          internal_actor_id=identifier if kind == "internal" else None,
                          customer_actor_id=identifier if kind == "customer" else None,
                          object_reference="demo_state:1", event_type="Demo time advanced", outcome="Success"))
        db.commit()
        return Result(True, f"Demo time is now {target.isoformat(sep=' ')} UTC.")


def reset_scenario(engine, demo_mode, kind, identifier, generation, dataset, confirmation, *, backup_requested=False):
    if dataset not in ("controlled", "general") or confirmation != "RESET":
        return Result(False, "Choose a scenario and type RESET to confirm replacing its data and time.", 400)
    with Session(engine) as db:
        db.execute(text("BEGIN IMMEDIATE"))
        denied = validate_actor(db, demo_mode, kind, identifier, generation)
        if denied:
            return denied
        # No writes yet: a separate SQLite reader can snapshot committed data
        # while this transaction excludes other writers throughout the reset.
        if backup_requested:
            try:
                backup_database(engine)
            except Exception:
                return Result(False, "The backup could not be verified. The scenario was not reset.", 503)
        replace_scenario(db, dataset, seeder=seed_dataset)
        db.commit()
    return Result(True, f"The {dataset} scenario and its initial time were restored. Select an account again.")
