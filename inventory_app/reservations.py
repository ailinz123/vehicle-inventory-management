"""Serialized reservation and FIFO waitlist operations with chronological settlement."""
from dataclasses import dataclass
from datetime import timedelta
import secrets

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .access import can_access_vehicle
from .clock import clock_now
from .models import AuditEvent, InternalUser, Reservation, SalesOrder, Vehicle, WaitlistEntry

RESERVATION_DURATION = timedelta(minutes=30)
COOLDOWN_DURATION = timedelta(hours=24)
RESOURCE_LIMIT = 3


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str
    status: int = 200
    reservation_id: int | None = None


def audit(db, now, event_type, reservation=None, user_id=None, reason=None, recorded_at=None,
          entry=None, vin=None):
    db.add(AuditEvent(
        event_at=now, recorded_at=recorded_at or now,
        actor_type="Internal User" if user_id else "System", internal_actor_id=user_id,
        reservation_id=reservation.id if reservation else None,
        vehicle_vin=reservation.vehicle_vin if reservation else entry.vehicle_vin if entry else vin,
        waitlist_entry_id=entry.id if entry else None,
        object_reference=None if reservation or entry or vin else "Reservation or waitlist request",
        event_type=event_type, outcome="Rejected" if reason else "Success", reason=reason,
    ))


def _active_user(db, user_id):
    return db.scalar(select(Reservation.id).where(
        Reservation.internal_user_id == user_id, Reservation.status == "Active")) is not None


def _waiting_count(db, user_id):
    return db.scalar(select(func.count()).select_from(WaitlistEntry).where(
        WaitlistEntry.internal_user_id == user_id, WaitlistEntry.status == "Waiting"))


def _cooldown_reason(db, user_id, vin, at):
    latest_end = db.scalar(select(func.max(Reservation.ended_at)).where(
        Reservation.internal_user_id == user_id, Reservation.vehicle_vin == vin,
        Reservation.ended_at <= at))
    if latest_end is not None and at - latest_end < COOLDOWN_DURATION:
        try:
            until = (latest_end + COOLDOWN_DURATION).strftime("%d %b %Y, %H:%M:%S UTC")
        except OverflowError:
            return "The 24-hour cooldown for this VIN extends beyond the supported date range."
        return f"The 24-hour cooldown for this VIN ends at {until}."
    return None


def _new_reservation(db, user_id, vin, at, entry=None):
    reservation = Reservation(
        vehicle_vin=vin, internal_user_id=user_id, starts_at=at,
        expires_at=at + RESERVATION_DURATION, status="Active",
        source_waitlist_entry_id=entry.id if entry else None,
        order_code=secrets.token_urlsafe(24),
    )
    db.add(reservation)
    db.flush()
    return reservation


def allocate_waitlist(db, vin, at, recorded_at=None):
    """Allocate a free VIN, preserving FIFO and closing ineligible candidates."""
    if db.scalar(select(Reservation.id).where(
            Reservation.vehicle_vin == vin, Reservation.status == "Active")) is not None:
        return None
    vehicle = db.get(Vehicle, vin)
    ordered = db.scalar(select(SalesOrder.id).where(SalesOrder.vehicle_vin == vin)) is not None
    entries = db.scalars(select(WaitlistEntry).where(
        WaitlistEntry.vehicle_vin == vin, WaitlistEntry.status == "Waiting",
        WaitlistEntry.queued_at <= at,
    ).order_by(WaitlistEntry.queued_at, WaitlistEntry.id)).all()
    for entry in entries:
        user = db.get(InternalUser, entry.internal_user_id)
        reason = None
        if vehicle is None or not vehicle.base_sale_eligible:
            reason = "Vehicle is blocked from sale."
        elif ordered:
            reason = "Vehicle has already been assigned to an order."
        elif user is None or user.role not in ("Sales Consultant", "Regional BA"):
            reason = "An eligible internal account is required."
        elif not can_access_vehicle(db, user, vehicle):
            reason = "Vehicle is outside the user's inventory access scope."
        elif _active_user(db, user.id):
            reason = "User already has an active reservation."
        elif _waiting_count(db, user.id) > RESOURCE_LIMIT:
            # This Waiting slot is replaced, not added to, by the reservation.
            reason = "The three-resource limit would be exceeded."
        else:
            reason = _cooldown_reason(db, user.id, vin, at)
        entry.ended_at = at
        if reason:
            entry.status = "Skipped"
            entry.end_reason = reason
            audit(db, at, "Waitlist skipped", reason=reason, recorded_at=recorded_at, entry=entry)
            db.flush()
            continue
        entry.status = "Promoted"
        entry.end_reason = "Allocated a 30-minute reservation."
        db.flush()
        reservation = _new_reservation(db, user.id, vin, at, entry)
        audit(db, at, "Waitlist promoted", reservation, recorded_at=recorded_at, entry=entry)
        return reservation
    return None


def process_due(db, target):
    """Settle the complete event timeline in the caller's serialized transaction."""
    count = 0
    while True:
        at = db.scalar(select(func.min(Reservation.expires_at)).where(
            Reservation.status == "Active", Reservation.expires_at <= target))
        if at is None:
            break
        due = db.scalars(select(Reservation).where(
            Reservation.status == "Active", Reservation.expires_at == at,
        ).order_by(Reservation.vehicle_vin, Reservation.id)).all()
        # Finish the whole instant before eligibility checks for any allocation.
        for reservation in due:
            reservation.status = "Expired"
            reservation.ended_at = at
            audit(db, at, "Reservation expired", reservation, recorded_at=target)
        db.flush()
        count += len(due)
        for vin in sorted({r.vehicle_vin for r in due}):
            allocate_waitlist(db, vin, at, recorded_at=target)
    # Increment 02 may have retained a Waiting queue after its holder ended.
    # Reconcile those queues before new direct requests can acquire the vehicle.
    waiting_vins = db.scalars(select(WaitlistEntry.vehicle_vin).where(
        WaitlistEntry.status == "Waiting", WaitlistEntry.queued_at <= target,
    ).distinct().order_by(WaitlistEntry.vehicle_vin)).all()
    for vin in waiting_vins:
        allocate_waitlist(db, vin, target, recorded_at=target)
    db.flush()
    return count


expire_due = process_due


def settle_expirations(engine, clock):
    with Session(engine) as db:
        db.execute(text("BEGIN IMMEDIATE"))
        now = clock_now(clock, db)
        process_due(db, now)
        db.commit()
        return now


def _operate(engine, clock, user_id, operation, event_type="Reservation request rejected",
             expected_generation=None):
    try:
        with Session(engine) as db:
            # Lock before reading state or time: this serializes both VIN and user quota races.
            db.execute(text("BEGIN IMMEDIATE"))
            if expected_generation is not None:
                from .models import DemoState
                state = db.get(DemoState, 1)
                if state is None or state.generation != expected_generation:
                    return Result(False, "The demo scenario changed. Select an account again.", 409)
            now = clock_now(clock, db)
            user = db.get(InternalUser, user_id)
            if user is None or user.role not in ("Sales Consultant", "Regional BA"):
                return Result(False, "An internal account is required.", 403)
            process_due(db, now)
            result = operation(db, user, now)
            if not result.ok:
                audit(db, now, event_type, user_id=user.id, reason=result.message)
            # A rejected request must not undo legitimate expiry settlement.
            db.commit()
            return result
    except IntegrityError:
        return Result(False, "The request could not be saved because inventory or eligibility changed. Refresh and try again.", 409)
    except OperationalError as error:
        if "locked" not in str(error.orig).lower() and "busy" not in str(error.orig).lower():
            raise
        return Result(False, "Another request is updating inventory. Please try again.", 409)


def reserve(engine, clock, user_id, vin, *, expected_generation=None):
    def operation(db, user, now):
        vehicle = db.get(Vehicle, vin)
        if vehicle is None or not can_access_vehicle(db, user, vehicle):
            return Result(False, "This vehicle is not available within your inventory access scope.", 404)
        if not vehicle.base_sale_eligible:
            return Result(False, "This vehicle is blocked from sale.", 409)
        if db.scalar(select(SalesOrder.id).where(SalesOrder.vehicle_vin == vin)) is not None:
            return Result(False, "This vehicle has already been assigned to an order.", 409)
        if db.scalar(select(Reservation.id).where(Reservation.vehicle_vin == vin, Reservation.status == "Active")) is not None:
            return Result(False, "This vehicle already has an active reservation. You have not been added to a waitlist.", 409)
        if _active_user(db, user.id):
            return Result(False, "You already have an active reservation. Release it or wait for it to expire before reserving another vehicle.", 409)
        waiting = _waiting_count(db, user.id)
        if waiting + 1 > RESOURCE_LIMIT:
            return Result(False, "Your active reservation and waiting entries would exceed the three-resource limit.", 409)
        cooldown = _cooldown_reason(db, user.id, vin, now)
        if cooldown:
            return Result(False, cooldown, 409)
        reservation = _new_reservation(db, user.id, vin, now)
        audit(db, now, "Reservation created", reservation, user.id)
        return Result(True, "Vehicle reserved for 30 minutes. Your order code is shown below.", reservation_id=reservation.id)
    return _operate(engine, clock, user_id, operation, expected_generation=expected_generation)


def release(engine, clock, user_id, reservation_id, *, expected_generation=None):
    def operation(db, user, now):
        reservation = db.get(Reservation, reservation_id)
        if reservation is None or reservation.internal_user_id != user.id:
            return Result(False, "You can only release your own active reservation.", 403)
        if reservation.status != "Active":
            return Result(False, f"This reservation is already {reservation.status.lower()}. Its end time has not changed.", 409)
        if now < reservation.starts_at:
            return Result(False, "This reservation has not started yet.", 409)
        reservation.status = "Released"
        reservation.ended_at = now
        audit(db, now, "Reservation released", reservation, user.id)
        db.flush()
        allocate_waitlist(db, reservation.vehicle_vin, now)
        return Result(True, "Reservation released. The order code is no longer valid and your 24-hour cooldown has started.")
    return _operate(engine, clock, user_id, operation, expected_generation=expected_generation)


def join_waitlist(engine, clock, user_id, vin, *, expected_generation=None):
    def operation(db, user, now):
        vehicle = db.get(Vehicle, vin)
        if vehicle is None or not can_access_vehicle(db, user, vehicle):
            return Result(False, "This vehicle is not available within your inventory access scope.", 404)
        if not vehicle.base_sale_eligible:
            return Result(False, "This vehicle is blocked from sale.", 409)
        if db.scalar(select(SalesOrder.id).where(SalesOrder.vehicle_vin == vin)) is not None:
            return Result(False, "This vehicle has already been assigned to an order.", 409)
        holder = db.scalar(select(Reservation).where(
            Reservation.vehicle_vin == vin, Reservation.status == "Active",
            Reservation.starts_at <= now, Reservation.expires_at > now))
        if holder is None:
            return Result(False, "Only a vehicle currently reserved by another user can be waitlisted.", 409)
        if holder.internal_user_id == user.id:
            return Result(False, "You cannot join the waitlist for your own reservation.", 409)
        if db.scalar(select(WaitlistEntry.id).where(
                WaitlistEntry.vehicle_vin == vin, WaitlistEntry.internal_user_id == user.id,
                WaitlistEntry.status == "Waiting")) is not None:
            return Result(False, "You are already waiting for this vehicle.", 409)
        if int(_active_user(db, user.id)) + _waiting_count(db, user.id) + 1 > RESOURCE_LIMIT:
            return Result(False, "Your active reservation and waiting entries would exceed the three-resource limit.", 409)
        cooldown = _cooldown_reason(db, user.id, vin, now)
        if cooldown:
            return Result(False, cooldown, 409)
        entry = WaitlistEntry(vehicle_vin=vin, internal_user_id=user.id, queued_at=now, status="Waiting")
        db.add(entry)
        db.flush()
        audit(db, now, "Waitlist joined", user_id=user.id, entry=entry)
        return Result(True, "Joined the waitlist. Your position is shown below.")
    return _operate(engine, clock, user_id, operation, "Waitlist join rejected", expected_generation)


def withdraw_waitlist(engine, clock, user_id, entry_id, *, expected_generation=None):
    def operation(db, user, now):
        entry = db.get(WaitlistEntry, entry_id)
        if entry is None or entry.internal_user_id != user.id:
            return Result(False, "You can only withdraw your own waiting entry.", 403)
        if entry.status != "Waiting":
            return Result(False, f"This waitlist entry is already {entry.status.lower()}.", 409)
        entry.status = "Withdrawn"
        entry.ended_at = now
        entry.end_reason = "Withdrawn by the owner."
        audit(db, now, "Waitlist withdrawn", user_id=user.id, entry=entry)
        return Result(True, "You have withdrawn from the waitlist. The history has been retained.")
    return _operate(engine, clock, user_id, operation, "Waitlist withdrawal rejected", expected_generation)
