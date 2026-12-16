"""Read-only inventory queries; all filtering and derived amounts come from SQLite."""

from decimal import Decimal, InvalidOperation
from collections import Counter

from sqlalchemy import case, exists, func, select
from sqlalchemy.orm import joinedload, selectinload

from .models import (
    EquipmentOption, Organization, Reservation, SalesOrder, Vehicle,
    VehicleModel, VehicleOption, VehicleVariant,
)
from .access import visibility_clause

AVAILABILITIES = ("Available", "Reserved", "Order Assigned", "Blocked")


def availability_expression(now):
    ordered = exists().where(SalesOrder.vehicle_vin == Vehicle.vin)
    reserved = exists().where(
        Reservation.vehicle_vin == Vehicle.vin,
        Reservation.status == "Active",
        Reservation.starts_at <= now,
        Reservation.expires_at > now,
    )
    return case(
        (ordered, "Order Assigned"),
        (Vehicle.base_sale_eligible.is_(False), "Blocked"),
        (reserved, "Reserved"),
        else_="Available",
    )


def option_total_expression():
    return (
        select(func.coalesce(func.sum(VehicleOption.actual_price_minor), 0))
        .where(VehicleOption.vehicle_vin == Vehicle.vin)
        .correlate(Vehicle)
        .scalar_subquery()
    )


def inventory_statement(now):
    return (
        select(
            Vehicle,
            availability_expression(now).label("availability"),
            option_total_expression().label("option_total"),
        )
        .join(VehicleVariant, Vehicle.variant_id == VehicleVariant.id)
        .join(VehicleModel, VehicleVariant.model_id == VehicleModel.id)
        .options(
            joinedload(Vehicle.variant).joinedload(VehicleVariant.model),
            joinedload(Vehicle.location),
            selectinload(Vehicle.options).joinedload(VehicleOption.option),
        )
    )


def filter_choices(db, user=None):
    if user is not None:
        # Choice labels are scoped before faceting: hidden inventory must not leak metadata.
        vehicles = db.scalars(select(Vehicle).where(visibility_clause(db, user)).options(
            joinedload(Vehicle.variant).joinedload(VehicleVariant.model),
            joinedload(Vehicle.location),
            selectinload(Vehicle.options).joinedload(VehicleOption.option),
        )).all()
        def pairs(values):
            return sorted(set(values), key=lambda item: item[1])
        def strings(values):
            return pairs((str(v), str(v)) for v in values)
        return {
            "model": pairs((str(v.variant.model.id), f"{v.variant.model.model_name} · {v.variant.model.model_year}") for v in vehicles),
            "model_year": strings(v.variant.model.model_year for v in vehicles),
            "variant": pairs((str(v.variant.id), f"{v.variant.model.model_name} / {v.variant.variant_name}") for v in vehicles),
            "drive_type": strings(v.variant.drive_type for v in vehicles),
            "battery": pairs((str(v.variant.battery_capacity_wh), f"{v.variant.battery_capacity_wh / 1000:g} kWh") for v in vehicles),
            "exterior_color": strings(v.exterior_color for v in vehicles),
            "interior_color": strings(v.interior_color for v in vehicles),
            "location": pairs((str(v.location.id), v.location.name) for v in vehicles),
            "purpose": strings(v.purpose for v in vehicles),
            "availability": [(v, v) for v in AVAILABILITIES],
            "option": pairs((str(o.option.id), o.option.name) for v in vehicles for o in v.options),
        }
    def values(column):
        return [(str(v), str(v)) for v in db.scalars(select(column).distinct().order_by(column))]

    return {
        "model": [(str(m.id), f"{m.model_name} · {m.model_year}") for m in db.scalars(
            select(VehicleModel).order_by(VehicleModel.model_name, VehicleModel.model_year))],
        "model_year": values(VehicleModel.model_year),
        "variant": [(str(v.id), v.variant_name) for v in db.scalars(
            select(VehicleVariant).order_by(VehicleVariant.variant_name))],
        "drive_type": values(VehicleVariant.drive_type),
        "battery": [(str(v), f"{v / 1000:g} kWh") for v in db.scalars(
            select(VehicleVariant.battery_capacity_wh).distinct().order_by(VehicleVariant.battery_capacity_wh))],
        "exterior_color": values(Vehicle.exterior_color),
        "interior_color": values(Vehicle.interior_color),
        "location": [(str(o.id), o.name) for o in db.scalars(
            select(Organization).where(Organization.type.in_(("Store", "Warehouse"))).order_by(Organization.name))],
        "purpose": values(Vehicle.purpose),
        "availability": [(v, v) for v in AVAILABILITIES],
        "option": [(str(o.id), o.name) for o in db.scalars(select(EquipmentOption).order_by(EquipmentOption.name))],
    }


def _filtered_inventory(db, args, now, user, choices):
    """Return rows, choices, and field errors. Invalid filters never broaden results."""
    errors = {}
    stmt = inventory_statement(now)
    if user is not None:
        stmt = stmt.where(visibility_clause(db, user))
    columns = {
        "model": VehicleVariant.model_id,
        "model_year": VehicleModel.model_year,
        "variant": Vehicle.variant_id,
        "drive_type": VehicleVariant.drive_type,
        "battery": VehicleVariant.battery_capacity_wh,
        "exterior_color": Vehicle.exterior_color,
        "interior_color": Vehicle.interior_color,
        "location": Vehicle.physical_location_id,
        "purpose": Vehicle.purpose,
        "availability": availability_expression(now),
    }
    for name, column in columns.items():
        value = args.get(name, "").strip()
        if value:
            if value not in {key for key, _ in choices[name]}:
                errors[name] = "Choose a listed value."
            else:
                stmt = stmt.where(column == value)

    vin = args.get("vin", "").strip()
    if len(vin) > 17:
        errors["vin"] = "Enter no more than 17 VIN characters."
    elif vin:
        stmt = stmt.where(Vehicle.vin.icontains(vin, autoescape=True))

    for value in set(args.getlist("option")):
        if value not in {key for key, _ in choices["option"]}:
            errors["option"] = "Choose listed equipment options."
        else:
            stmt = stmt.where(exists().where(
                VehicleOption.vehicle_vin == Vehicle.vin,
                VehicleOption.option_id == int(value),
            ))

    amounts = {}
    for name in ("price_min", "price_max", "options_max"):
        raw = args.get(name, "").strip()
        if not raw:
            continue
        try:
            amount = Decimal(raw)
            if not amount.is_finite() or amount < 0 or amount > Decimal("9999999999.99"):
                raise ValueError
            minor = amount * 100
            if minor != minor.to_integral_value():
                raise ValueError
            amounts[name] = int(minor)
        except (InvalidOperation, ValueError):
            errors[name] = "Enter a nonnegative CNY amount with at most two decimal places (maximum 9,999,999,999.99)."
    if amounts.get("price_min", 0) > amounts.get("price_max", 999999999999):
        errors["price_max"] = "Maximum price must be at least the minimum price."
    if "price_min" in amounts:
        stmt = stmt.where(Vehicle.final_sale_price_minor >= amounts["price_min"])
    if "price_max" in amounts:
        stmt = stmt.where(Vehicle.final_sale_price_minor <= amounts["price_max"])
    if "options_max" in amounts:
        stmt = stmt.where(option_total_expression() <= amounts["options_max"])
    rows = [] if errors else db.execute(stmt.order_by(Vehicle.vin)).all()
    return rows, choices, errors


class FacetChoices(dict):
    """Existing choice pairs plus counts under the other selected dimensions."""

    counts = None


def query_inventory(db, args, now, user=None):
    """Apply filters and compute permission-scoped, disjunctive facet counts.

    Single-value facets omit only their own selection. Equipment stays conjunctive:
    each candidate is counted together with every currently selected option.
    """
    choices = FacetChoices(filter_choices(db, user))
    rows, _, errors = _filtered_inventory(db, args, now, user, choices)
    getters = {
        "model": lambda v, state: v.variant.model_id,
        "model_year": lambda v, state: v.variant.model.model_year,
        "variant": lambda v, state: v.variant_id,
        "drive_type": lambda v, state: v.variant.drive_type,
        "battery": lambda v, state: v.variant.battery_capacity_wh,
        "exterior_color": lambda v, state: v.exterior_color,
        "interior_color": lambda v, state: v.interior_color,
        "location": lambda v, state: v.physical_location_id,
        "purpose": lambda v, state: v.purpose,
        "availability": lambda v, state: state,
    }
    counts = {}
    for name, getter in getters.items():
        other_args = args.copy()
        other_args.pop(name, None)
        matching, _, _ = _filtered_inventory(db, other_args, now, user, choices)
        found = Counter(str(getter(vehicle, state)) for vehicle, state, _ in matching)
        counts[name] = {value: found[value] for value, _ in choices[name]}
    equipment = Counter(str(fitted.option_id) for vehicle, _, _ in rows for fitted in vehicle.options)
    counts["option"] = {value: equipment[value] for value, _ in choices["option"]}
    choices.counts = counts
    return rows, choices, errors
