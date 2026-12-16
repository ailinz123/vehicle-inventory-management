"""Allowlisted regional reporting projections. Callers must enforce BA authorization."""
import csv
from datetime import date, datetime, time, timezone
from decimal import Decimal
from io import StringIO

from sqlalchemy import select

from .inventory import AVAILABILITIES, inventory_statement
from .models import AuditEvent, Customer, InternalUser, Organization, Reservation, SalesOrder, WaitlistEntry


STATUSES = {
    "reservations": ["Active", "Expired", "Released", "Converted"],
    "waitlist": ["Waiting", "Promoted", "Withdrawn", "Skipped", "Closed"],
    "orders": ["Assigned"], "audit": ["Success", "Rejected", "Failure"],
    "inventory": list(AVAILABILITIES),
}
HEADERS = {
    "reservations": "id vin user_id user organization_id organization status starts_at expires_at ended_at remaining_seconds source_waitlist_entry_id".split(),
    "waitlist": "id vin user_id user organization_id organization status queued_at ended_at position end_reason".split(),
    "orders": "id order_number vin reservation_id customer_id customer salesperson_id salesperson organization_id organization vehicle_location_id vehicle_location price_cny currency ordered_at status".split(),
    "audit": "id vin event_at recorded_at actor_type actor_id actor organization_id organization event_type status reason object_reference reservation_id waitlist_entry_id sales_order_id".split(),
    "inventory": "vin model model_year variant exterior_color interior_color purpose sharing_scope organization_id organization stock_entry_date stock_age_days sale_price_cny option_total_cny status".split(),
}
TIME_FIELDS = {"reservations": "starts_at", "waitlist": "queued_at", "orders": "ordered_at", "audit": "event_at", "inventory": "stock_entry_date"}


def _boundary(value, end=False):
    if not value:
        return None
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), time.max if end else time.min)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Enter a valid ISO date or UTC date/time.") from None


def query_history(db, now, kind, args):
    """Return safe rows, headers and filter choices; dates are inclusive, naive input UTC.

    Organization filters include descendants; audit organization means internal actor
    affiliation. Customer/System audit events have no organization. No mutation occurs.
    """
    if kind not in HEADERS:
        raise ValueError("Unknown record type.")
    organizations = {o.id: o for o in db.scalars(select(Organization))}
    users = {u.id: u for u in db.scalars(select(InternalUser))}
    customers = {c.id: c for c in db.scalars(select(Customer))}
    codes = sorted((c for c in db.scalars(select(Reservation.order_code)) if c), key=len, reverse=True)
    vin = args.get("vin", "").strip()
    if len(vin) > 17:
        raise ValueError("VIN filter must not exceed 17 characters.")
    status = args.get("status", "")
    if status and status not in STATUSES[kind]:
        raise ValueError("Invalid status for this record type.")
    start, end = _boundary(args.get("from")), _boundary(args.get("to"), True)
    if start and end and start > end:
        raise ValueError("Start time must not be after end time.")
    org_ids = None
    if args.get("organization_id"):
        try:
            organization_id = int(args["organization_id"])
        except (ValueError, TypeError):
            raise ValueError("Invalid organization.") from None
        if organization_id not in organizations:
            raise ValueError("Invalid organization.")
        org_ids = {organization_id}
        while True:
            expanded = org_ids | {o.id for o in organizations.values() if o.parent_id in org_ids}
            if expanded == org_ids:
                break
            org_ids = expanded

    def affiliation(oid):
        return {"organization_id": oid or "", "organization": organizations[oid].name if oid in organizations else "Unassigned"}

    def person(uid):
        user = users[uid]
        return {"user_id": uid, "user": user.display_name, **affiliation(user.organization_id)}

    def safe(value):
        if value is None:
            return ""
        if isinstance(value, datetime):
            return value.strftime("%Y-%m-%d %H:%M:%S UTC")
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str):
            for code in codes:
                value = value.replace(code, "[redacted]")
        return value

    rows = []

    def append(row, timestamp):
        if (kind != "inventory" and timestamp > now) or (start and timestamp < start) or (end and timestamp > end):
            return
        if vin and vin.casefold() not in (row.get("vin") or "").casefold():
            return
        if status and row["status"] != status:
            return
        if org_ids is not None and row["organization_id"] not in org_ids:
            return
        rows.append({key: safe(row.get(key)) for key in HEADERS[kind]})

    if kind == "reservations":
        for r in db.scalars(select(Reservation).order_by(Reservation.starts_at.desc(), Reservation.id.desc())):
            append(dict(id=r.id, vin=r.vehicle_vin, **person(r.internal_user_id), status=r.status,
                        starts_at=r.starts_at, expires_at=r.expires_at, ended_at=r.ended_at,
                        remaining_seconds=max(0, int((r.expires_at-now).total_seconds())) if r.status == "Active" and r.starts_at <= now else 0,
                        source_waitlist_entry_id=r.source_waitlist_entry_id), r.starts_at)
    elif kind == "waitlist":
        entries = db.scalars(select(WaitlistEntry).order_by(WaitlistEntry.queued_at, WaitlistEntry.id)).all()
        positions, counters = {}, {}
        for entry in entries:
            if entry.status == "Waiting" and entry.queued_at <= now:
                counters[entry.vehicle_vin] = counters.get(entry.vehicle_vin, 0) + 1
                positions[entry.id] = counters[entry.vehicle_vin]
        for w in entries:
            append(dict(id=w.id, vin=w.vehicle_vin, **person(w.internal_user_id), status=w.status,
                        queued_at=w.queued_at, ended_at=w.ended_at, position=positions.get(w.id), end_reason=w.end_reason), w.queued_at)
    elif kind == "orders":
        for o in db.scalars(select(SalesOrder).order_by(SalesOrder.ordered_at.desc(), SalesOrder.id.desc())):
            append(dict(id=o.id, order_number=o.order_number, vin=o.vehicle_vin, reservation_id=o.reservation_id,
                        customer_id=o.customer_id, customer=customers[o.customer_id].display_name,
                        salesperson_id=o.salesperson_id, salesperson=users[o.salesperson_id].display_name,
                        **affiliation(o.sales_organization_id), vehicle_location_id=o.vehicle_location_id,
                        vehicle_location=organizations[o.vehicle_location_id].name,
                        price_cny=f"{Decimal(o.price_snapshot_minor) / 100:.2f}", currency=o.currency,
                        ordered_at=o.ordered_at, status=o.status), o.ordered_at)
    elif kind == "audit":
        reservation_vins = dict(db.execute(select(Reservation.id, Reservation.vehicle_vin)).all())
        queue_vins = dict(db.execute(select(WaitlistEntry.id, WaitlistEntry.vehicle_vin)).all())
        order_vins = dict(db.execute(select(SalesOrder.id, SalesOrder.vehicle_vin)).all())
        for a in db.scalars(select(AuditEvent).order_by(AuditEvent.event_at.desc(), AuditEvent.id.desc())):
            user = users.get(a.internal_actor_id)
            customer = customers.get(a.customer_actor_id)
            append(dict(id=a.id, vin=a.vehicle_vin or reservation_vins.get(a.reservation_id) or queue_vins.get(a.waitlist_entry_id) or order_vins.get(a.sales_order_id),
                        event_at=a.event_at, recorded_at=a.recorded_at, actor_type=a.actor_type,
                        actor_id=a.internal_actor_id or a.customer_actor_id, actor=user.display_name if user else customer.display_name if customer else "System",
                        **affiliation(user.organization_id if user else None), event_type=a.event_type, status=a.outcome,
                        reason=a.reason, object_reference=a.object_reference, reservation_id=a.reservation_id,
                        waitlist_entry_id=a.waitlist_entry_id, sales_order_id=a.sales_order_id), a.event_at)
    else:
        for vehicle, availability, total in db.execute(inventory_statement(now).order_by("vin")):
            append(dict(vin=vehicle.vin, model=vehicle.variant.model.model_name, model_year=vehicle.variant.model.model_year,
                        variant=vehicle.variant.variant_name, exterior_color=vehicle.exterior_color, interior_color=vehicle.interior_color,
                        purpose=vehicle.purpose, sharing_scope=vehicle.sharing_scope, **affiliation(vehicle.physical_location_id),
                        stock_entry_date=vehicle.stock_entry_date, stock_age_days=(now.date()-vehicle.stock_entry_date).days,
                        sale_price_cny=f"{Decimal(vehicle.final_sale_price_minor) / 100:.2f}", option_total_cny=f"{Decimal(total) / 100:.2f}", status=availability),
                   datetime.combine(vehicle.stock_entry_date, time.min))
    return {"headers": HEADERS[kind], "rows": rows,
            "organizations": [{"id": o.id, "name": o.name} for o in sorted(organizations.values(), key=lambda o: (o.name, o.id))],
            "statuses": STATUSES[kind], "time_field": TIME_FIELDS[kind]}


def csv_text(result):
    """Serialize only projected columns; neutralize spreadsheet formula prefixes."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(result["headers"])
    for row in result["rows"]:
        cells = []
        for key in result["headers"]:
            value = row.get(key, "")
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'" + value
            cells.append(value)
        writer.writerow(cells)
    return output.getvalue()
