"""Regional entity-based reporting; callers authorize BA access and settle time first."""
from collections import Counter
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from .inventory import AVAILABILITIES, inventory_statement
from .models import Organization, Reservation, SalesOrder, WaitlistEntry, VehicleModel, VehicleVariant


def city_for(organizations, organization_id):
    """Resolve a stored organization reference without assuming a fixed tree depth."""
    visited = set()
    while organization_id is not None and organization_id not in visited:
        visited.add(organization_id)
        organization = organizations.get(organization_id)
        if organization is None:
            break
        if organization.type == "City":
            return organization.id
        organization_id = organization.parent_id
    return None


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _rows(counter):
    return [{"label": label, "count": count} for label, count in sorted(counter.items())]


def build_overview(db, now, args):
    """Return safe aggregate values, never reservation codes or individual identities.

    KPI scope is the whole region through the supplied business time. Inventory
    structure alone responds to filters. This is a current report, not historical
    state reconstruction: the caller must settle due events at ``now`` first.
    """
    organizations = {o.id: o for o in db.scalars(select(Organization))}
    models = list(db.scalars(select(VehicleModel).order_by(VehicleModel.id)))
    variants = list(db.scalars(select(VehicleVariant).order_by(VehicleVariant.id)))
    model_labels = {m.id: f"{m.model_name} ({m.model_year})" for m in models}
    variant_labels = {v.id: f"{model_labels[v.model_id]} / {v.variant_name}" for v in variants}
    choices = {
        "city_id": [(str(o.id), o.name) for o in organizations.values() if o.type == "City"],
        "model_id": [(str(m.id), model_labels[m.id]) for m in models],
        "variant_id": [(str(v.id), variant_labels[v.id]) for v in variants],
    }
    choices["purpose"] = [(p, p) for p in ("Ordinary Stock", "Display", "Test Drive")]
    choices["availability"] = [("saleable", "Available + Reserved"), ("all", "All vehicles")] + [(s, s) for s in AVAILABILITIES]
    names = ("city_id", "model_id", "variant_id", "options_min", "options_max", "age_min", "age_max", "purpose", "availability")
    filters = {name: str(args.get(name, "")).strip() for name in names}
    filters["availability"] = filters["availability"] or "saleable"
    parsed = {}
    for name, values in choices.items():
        if filters[name]:
            if filters[name] not in {key for key, _ in values}:
                raise ValueError(f"Invalid {name.replace('_', ' ')}. Choose a listed value.")
            parsed[name] = int(filters[name]) if name.endswith("_id") else filters[name]
    for name in ("options_min", "options_max"):
        if filters[name]:
            try:
                value = Decimal(filters[name])
                if not value.is_finite() or value < 0 or value > Decimal("9999999999.99"):
                    raise ValueError
                minor = value * 100
                if minor != minor.to_integral_value():
                    raise ValueError
                parsed[name] = int(minor)
            except (InvalidOperation, ValueError):
                raise ValueError("Option amounts must be nonnegative CNY amounts with at most two decimal places (maximum 9,999,999,999.99).") from None
    for name in ("age_min", "age_max"):
        if filters[name]:
            if not filters[name].isascii() or not filters[name].isdigit() or len(filters[name]) > 7:
                raise ValueError("Stock age must be a nonnegative whole number of UTC calendar days (maximum 9,999,999).")
            parsed[name] = int(filters[name])
    for prefix in ("options", "age"):
        if parsed.get(f"{prefix}_min", 0) > parsed.get(f"{prefix}_max", float("inf")):
            raise ValueError(f"Maximum {prefix} must be at least its minimum.")

    inventory = db.execute(inventory_statement(now)).all()
    counts = Counter(row.availability for row in inventory)
    reservations = list(db.scalars(select(Reservation).where(Reservation.starts_at <= now)))
    queues = list(db.scalars(select(WaitlistEntry).where(WaitlistEntry.queued_at <= now)))
    orders = list(db.scalars(select(SalesOrder).where(SalesOrder.ordered_at <= now)))
    ended_reservations = [r for r in reservations if r.status != "Active" and r.ended_at <= now]
    ended_queues = [q for q in queues if q.status != "Waiting" and q.ended_at <= now]
    promoted = [q for q in ended_queues if q.status == "Promoted"]
    converted = sum(r.status == "Converted" for r in ended_reservations)
    cities = Counter()
    for order in orders:
        sales_city = city_for(organizations, order.sales_organization_id)
        vehicle_city = city_for(organizations, order.vehicle_location_id)
        sales_org = organizations.get(order.sales_organization_id)
        cities["regional_level" if sales_org and sales_org.type == "Region" else
               "unclassified" if sales_city is None or vehicle_city is None else
               "same" if sales_city == vehicle_city else "cross"] += 1
    metrics = {
        "inventory_total": len(inventory),
        "state_counts": {state: counts[state] for state in AVAILABILITIES},
        "reservation_rate": _ratio(counts["Reserved"], counts["Available"] + counts["Reserved"]),
        "active_reservations": sum(r.status == "Active" and r.expires_at > now for r in reservations),
        "waiting_entries": sum(q.status == "Waiting" for q in queues),
        "order_count": len(orders),
        "order_amount_minor": sum(o.price_snapshot_minor for o in orders),
        "ended_reservations": len(ended_reservations),
        "converted_reservations": converted,
        "conversion_rate": _ratio(converted, len(ended_reservations)),
        "ended_waitlist_entries": len(ended_queues),
        "promoted_entries": len(promoted),
        "promotion_rate": _ratio(len(promoted), len(ended_queues)),
        "average_wait_seconds": _ratio(sum((q.ended_at - q.queued_at).total_seconds() for q in promoted), len(promoted)),
        "same_city_orders": cities["same"], "cross_city_orders": cities["cross"],
        "regional_level_orders": cities["regional_level"],
        "unclassified_orders": cities["unclassified"],
        "cross_city_ratio": _ratio(cities["cross"], cities["same"] + cities["cross"]),
    }
    structure_counts = {key: Counter() for key in ("cities", "models", "variants")}
    option_counts = {label: 0 for label in ("CNY 0", "CNY >0-10,000", "CNY >10,000-30,000", "CNY >30,000")}
    age_counts = {label: 0 for label in ("0-30 days", "31-90 days", "91-180 days", "181-365 days", "366+ days", "Future entry date")}
    total = 0
    purpose_counts = {label: 0 for label, _ in choices["purpose"]}
    for row in inventory:
        vehicle = row.Vehicle
        if parsed.get("purpose") and vehicle.purpose != parsed["purpose"]:
            continue
        state_filter = filters["availability"]
        if state_filter == "saleable" and row.availability not in ("Available", "Reserved"):
            continue
        if state_filter not in ("all", "saleable") and row.availability != state_filter:
            continue
        city_id = city_for(organizations, vehicle.physical_location_id)
        age = (now.date() - vehicle.stock_entry_date).days
        actual = {"city_id": city_id, "model_id": vehicle.variant.model_id, "variant_id": vehicle.variant_id}
        if any(name in parsed and parsed[name] != value for name, value in actual.items()):
            continue
        if not (parsed.get("options_min", 0) <= row.option_total <= parsed.get("options_max", float("inf"))):
            continue
        if not (parsed.get("age_min", float("-inf")) <= age <= parsed.get("age_max", float("inf"))):
            continue
        total += 1
        purpose_counts[vehicle.purpose] += 1
        structure_counts["cities"][organizations[city_id].name if city_id else "Unknown city"] += 1
        structure_counts["models"][model_labels[vehicle.variant.model_id]] += 1
        structure_counts["variants"][variant_labels[vehicle.variant_id]] += 1
        option_bin = "CNY 0" if row.option_total == 0 else "CNY >0-10,000" if row.option_total <= 1000000 else "CNY >10,000-30,000" if row.option_total <= 3000000 else "CNY >30,000"
        age_bin = "Future entry date" if age < 0 else "0-30 days" if age <= 30 else "31-90 days" if age <= 90 else "91-180 days" if age <= 180 else "181-365 days" if age <= 365 else "366+ days"
        option_counts[option_bin] += 1
        age_counts[age_bin] += 1
    structure = {key: _rows(counter) for key, counter in structure_counts.items()}
    structure.update(total=total,
                     purposes=[{"label": label, "count": count} for label, count in purpose_counts.items()],
                     option_amounts=[{"label": label, "count": count} for label, count in option_counts.items()],
                     stock_ages=[{"label": label, "count": count} for label, count in age_counts.items()])
    return {"now": now, "metrics": metrics, "structure": structure, "choices": choices, "filters": filters}
