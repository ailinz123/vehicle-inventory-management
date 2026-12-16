"""Customer order conversion under the shared serialized business transaction."""
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .clock import clock_now
from .models import AuditEvent, Customer, DemoState, Reservation, SalesOrder, WaitlistEntry
from .reservations import process_due


@dataclass(frozen=True)
class OrderResult:
    ok: bool
    message: str
    status: int = 200
    order_id: int | None = None
    order_number: str | None = None


def validate_order_code(db, customer_id, code, now):
    """Read-only validation; callers settle due events before calling this."""
    if customer_id is None or db.get(Customer, customer_id) is None:
        return None, OrderResult(False, "A registered customer account is required.", 403)
    if not isinstance(code, str) or not code.strip() or len(code.strip()) > 80:
        return None, OrderResult(False, "Enter a valid order code of at most 80 characters.", 400)
    reservation = db.scalar(select(Reservation).where(Reservation.order_code == code.strip()))
    if reservation is None:
        return None, OrderResult(False, "This order code is invalid. Check the code and try again.", 400)
    messages = {
        "Expired": "This order code has expired. Request a new reservation from your sales consultant.",
        "Released": "This order code is no longer valid because its reservation was released.",
        "Converted": "This order code has already been used. It cannot create another order.",
    }
    if reservation.status != "Active":
        return None, OrderResult(False, messages.get(reservation.status, "This order code is no longer valid."), 409)
    if now >= reservation.expires_at:
        return None, OrderResult(False, messages["Expired"], 409)
    if now < reservation.starts_at:
        return None, OrderResult(False, "This reservation has not started yet.", 409)
    if not reservation.vehicle.base_sale_eligible:
        return None, OrderResult(False, "This vehicle is blocked from sale. An order cannot be submitted.", 409)
    if db.scalar(select(SalesOrder.id).where(SalesOrder.vehicle_vin == reservation.vehicle_vin)) is not None:
        return None, OrderResult(False, "This vehicle has already been assigned to an order.", 409)
    return reservation, None


def _audit_order(db, now, customer_id, event_type, *, reservation=None, order=None,
                 entry=None, reason=None, outcome="Success"):
    db.add(AuditEvent(
        event_at=now, recorded_at=now, actor_type="Customer", customer_actor_id=customer_id,
        vehicle_vin=reservation.vehicle_vin if reservation else None,
        reservation_id=reservation.id if reservation else None,
        sales_order_id=order.id if order else None,
        waitlist_entry_id=entry.id if entry else None,
        object_reference=None if reservation else "Customer order request",
        event_type=event_type, outcome=outcome, reason=reason,
    ))


def submit_order(engine, clock, customer_id, code, *, expected_generation=None):
    """Revalidate and atomically convert a reservation; never trust preview state."""
    try:
        with Session(engine) as db:
            db.execute(text("BEGIN IMMEDIATE"))
            if expected_generation is not None:
                state = db.get(DemoState, 1)
                if state is None or state.generation != expected_generation:
                    return OrderResult(False, "The demo scenario changed. Select an account again.", 409)
            if customer_id is None or db.get(Customer, customer_id) is None:
                return OrderResult(False, "A registered customer account is required.", 403)
            now = clock_now(clock, db)
            process_due(db, now)
            reservation, error = validate_order_code(db, customer_id, code, now)
            if error:
                _audit_order(db, now, customer_id, "Order submission rejected", reason=error.message,
                             outcome="Rejected")
                # Preserve legitimate expiry/allocation even when a stale code is rejected.
                db.commit()
                return error
            vehicle = reservation.vehicle
            order = SalesOrder(
                order_number=f"ORD-{uuid4().hex.upper()}", vehicle_vin=vehicle.vin,
                reservation_id=reservation.id, customer_id=customer_id,
                salesperson_id=reservation.internal_user_id,
                sales_organization_id=reservation.user.organization_id,
                vehicle_location_id=vehicle.physical_location_id,
                price_snapshot_minor=vehicle.final_sale_price_minor, currency="CNY",
                ordered_at=now, status="Assigned",
            )
            db.add(order)
            db.flush()
            reservation.status = "Converted"
            reservation.ended_at = now
            _audit_order(db, now, customer_id, "Order created", reservation=reservation, order=order)
            _audit_order(db, now, customer_id, "Reservation converted", reservation=reservation, order=order)
            entries = db.scalars(select(WaitlistEntry).where(
                WaitlistEntry.vehicle_vin == vehicle.vin, WaitlistEntry.status == "Waiting",
            ).order_by(WaitlistEntry.queued_at, WaitlistEntry.id)).all()
            for entry in entries:
                entry.status = "Closed"
                entry.ended_at = now
                entry.end_reason = "VEHICLE_ORDERED"
                _audit_order(db, now, customer_id, "Waitlist closed", reservation=reservation,
                             order=order, entry=entry, reason="VEHICLE_ORDERED")
            result = OrderResult(True, "Your order has been confirmed.", order_id=order.id,
                                 order_number=order.order_number)
            db.commit()
            return result
    except IntegrityError:
        return OrderResult(False, "The order could not be saved because inventory changed. Refresh and try again.", 409)
    except OperationalError as error:
        if "locked" not in str(error.orig).lower() and "busy" not in str(error.orig).lower():
            raise
        return OrderResult(False, "Another request is updating inventory. Please try again.", 409)
