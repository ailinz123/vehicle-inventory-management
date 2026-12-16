"""Preset-account entry points, inventory, and authorized business workflows."""

import secrets
from datetime import timedelta
from functools import wraps

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func, select, text
from sqlalchemy.orm import joinedload

from .inventory import inventory_statement, query_inventory
from .models import Customer, DemoState, InternalUser, Organization, Reservation, SalesOrder, Vehicle, VehicleVariant, WaitlistEntry
from .access import visibility_clause
from .reservations import join_waitlist, process_due, release, reserve, withdraw_waitlist
from .clock import clock_now
from .demo import advance_clock, parse_target, reset_scenario
from .orders import submit_order, validate_order_code

bp = Blueprint("web", __name__)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def verify_csrf():
    if not secrets.compare_digest(session.get("csrf", ""), request.form.get("csrf_token", "")) or "csrf" not in session:
        abort(400, description="The form has expired. Reload the page and try again.")


def require_role(kind):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.account is None:
                return redirect(url_for("web.accounts"))
            if g.account_kind != kind:
                abort(403, description="This page is not available to your simulated account.")
            return view(*args, **kwargs)
        return wrapped
    return decorator


@bp.get("/")
def home():
    if g.account is None:
        return redirect(url_for("web.accounts"))
    return redirect(url_for("web.inventory" if g.account_kind == "internal" else "web.customer"))


@bp.route("/accounts", methods=["GET", "POST"])
def accounts():
    if request.method == "POST":
        verify_csrf()
        value = request.form.get("account", "")
        kind, _, identifier = value.partition(":")
        model = {"internal": InternalUser, "customer": Customer}.get(kind)
        if model is None or not identifier.isdecimal() or len(identifier) > 9:
            abort(400, description="Select a listed simulated account.")
        account = g.db.get(model, int(identifier))
        if account is None:
            abort(400, description="The selected simulated account does not exist.")
        session.clear()
        session["account_kind"] = kind
        session["account_id"] = account.id
        session["generation"] = g.generation
        return redirect(url_for("web.home"))
    from .analytics import city_for
    organizations = {org.id: org for org in g.db.scalars(select(Organization))}
    internal_users = g.db.scalars(select(InternalUser).order_by(InternalUser.id)).all()
    sales_groups = {}
    for user in internal_users:
        if user.role == "Sales Consultant":
            city_id = city_for(organizations, user.organization_id)
            city_name = organizations[city_id].name if city_id else "No city assigned"
            sales_groups.setdefault(city_name, []).append(user)
    return render_template(
        "accounts.html",
        sales_groups=sorted(sales_groups.items()),
        regional_users=[user for user in internal_users if user.role == "Regional BA"],
        customers=g.db.scalars(select(Customer).order_by(Customer.id)).all(),
    )


def settle_for_read():
    g.db.rollback()
    g.db.execute(text("BEGIN IMMEDIATE"))
    if g.db.get(DemoState, 1).generation != g.generation:
        abort(409, description="The demo scenario changed. Select an account again.")
    g.now = clock_now(current_app.extensions["clock"], g.db)
    process_due(g.db, g.now)
    g.settlement_pending = True


def regional_access():
    if g.account.role != "Regional BA":
        abort(403, description="Regional reports and exports are available only to Regional BA accounts.")


@bp.get("/regional")
@require_role("internal")
def regional_overview():
    from .analytics import build_overview
    regional_access()
    settle_for_read()
    try:
        report = build_overview(g.db, g.now, request.args)
    except ValueError as exc:
        abort(400, description=str(exc))
    return render_template("regional_overview.html", report=report)


@bp.get("/regional/monitor")
@require_role("internal")
def regional_monitor():
    from .regional_history import query_history
    regional_access()
    settle_for_read()
    try:
        reservations = query_history(g.db, g.now, "reservations", {"vin": request.args.get("vin", ""), "status": "Active"})
        queues = query_history(g.db, g.now, "waitlist", {"vin": request.args.get("vin", ""), "status": "Waiting"})
        queues["rows"].sort(key=lambda row: (row["vin"], row["position"]))
    except ValueError as exc:
        abort(400, description=str(exc))
    return render_template("regional_monitor.html", reservations=reservations, queues=queues)


HISTORY_KINDS = ("reservations", "waitlist", "orders", "audit", "inventory")


@bp.get("/regional/history/<kind>")
@require_role("internal")
def regional_history(kind):
    from .regional_history import query_history
    regional_access()
    if kind not in HISTORY_KINDS:
        abort(404)
    settle_for_read()
    try:
        result = query_history(g.db, g.now, kind, request.args)
        page_text = request.args.get("page", "1")
        if not page_text.isdecimal() or len(page_text) > 8 or int(page_text) < 1:
            raise ValueError("Page must be a positive integer.")
        page = int(page_text)
    except ValueError as exc:
        abort(400, description=str(exc))
    total = len(result["rows"])
    pages = max(1, (total + 49) // 50)
    page = min(page, pages)
    result["rows"] = result["rows"][(page-1)*50:page*50]
    filters = {k: request.args[k] for k in ("vin", "organization_id", "status", "from", "to") if k in request.args}
    notes = {"reservations": "reservation holder's organization", "waitlist": "queue member's organization",
             "orders": "captured sales organization", "audit": "internal actor's organization; Customer/System actors are unassigned",
             "inventory": "physical location"}
    return render_template("regional_history.html", result=result, kind=kind, kinds=HISTORY_KINDS,
        total=total, page=page, pages=pages, organization_note=notes[kind],
        export_url=url_for("web.regional_export", kind=kind, **filters),
        previous_url=url_for("web.regional_history", kind=kind, page=page-1, **filters) if page > 1 else None,
        next_url=url_for("web.regional_history", kind=kind, page=page+1, **filters) if page < pages else None)


@bp.get("/regional/export/<kind>.csv")
@require_role("internal")
def regional_export(kind):
    from .regional_history import query_history, csv_text
    regional_access()
    if kind not in HISTORY_KINDS:
        abort(404)
    settle_for_read()
    try:
        content = csv_text(query_history(g.db, g.now, kind, request.args))
    except ValueError as exc:
        abort(400, description=str(exc))
    return Response("\ufeff" + content, content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="regional-{kind}.csv"'})


@bp.get("/inventory")
@require_role("internal")
def inventory():
    settle_for_read()
    rows, choices, errors = query_inventory(g.db, request.args, g.now, g.account)
    return render_template("inventory.html", rows=rows, choices=choices, errors=errors), 400 if errors else 200


@bp.get("/inventory/<vin>")
@require_role("internal")
def vehicle_detail(vin):
    settle_for_read()
    row = g.db.execute(inventory_statement(g.now).where(Vehicle.vin == vin, visibility_clause(g.db, g.account))).one_or_none()
    if row is None:
        abort(404, description="This VIN was not found in the regional inventory.")
    holder = g.db.scalar(select(Reservation).where(Reservation.vehicle_vin == vin, Reservation.status == "Active"))
    own_waiting = g.db.scalar(select(WaitlistEntry).where(
        WaitlistEntry.vehicle_vin == vin, WaitlistEntry.internal_user_id == g.account.id,
        WaitlistEntry.status == "Waiting"))
    waiting_ids = g.db.scalars(select(WaitlistEntry.id).where(
        WaitlistEntry.vehicle_vin == vin, WaitlistEntry.status == "Waiting"
    ).order_by(WaitlistEntry.queued_at, WaitlistEntry.id)).all()
    order_summary = None
    if row.availability == "Order Assigned":
        order_query = select(SalesOrder).where(SalesOrder.vehicle_vin == vin)
        if g.account.role != "Regional BA":
            order_query = order_query.where(SalesOrder.salesperson_id == g.account.id)
        order = g.db.scalar(order_query)
        if order:
            order_summary = {
                "number": order.order_number, "ordered_at": order.ordered_at,
                "price_minor": order.price_snapshot_minor,
                "salesperson": g.db.get(InternalUser, order.salesperson_id).display_name,
                "organization": g.db.get(Organization, order.sales_organization_id).name,
            }
    return render_template("vehicle.html", vehicle=row[0], availability=row.availability,
                           option_total=row.option_total, holder=holder, own_waiting=own_waiting,
                           order_summary=order_summary,
                           waiting_count=len(waiting_ids),
                           own_position=waiting_ids.index(own_waiting.id) + 1 if own_waiting else None,
                           remaining=max(0, int((holder.expires_at-g.now).total_seconds())) if holder else 0)


@bp.post("/inventory/<vin>/reserve")
@require_role("internal")
def reserve_vehicle(vin):
    verify_csrf()
    user_id = g.account.id
    g.db.rollback()
    result = reserve(current_app.extensions["db_engine"], current_app.extensions["clock"], user_id, vin,
                     expected_generation=g.generation)
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    flash(result.message, "success")
    return redirect(url_for("web.my_reservation"), code=303)


@bp.get("/my-reservation")
@require_role("internal")
def my_reservation():
    settle_for_read()
    records = g.db.scalars(select(Reservation).where(
        Reservation.internal_user_id == g.account.id,
    ).order_by(Reservation.starts_at.desc(), Reservation.id.desc()).options(
        joinedload(Reservation.vehicle).joinedload(Vehicle.variant).joinedload(VehicleVariant.model),
    )).all()
    active = next((r for r in records if r.status == "Active" and r.starts_at <= g.now < r.expires_at), None)
    remaining = max(0, int((active.expires_at - g.now).total_seconds())) if active else 0
    return render_template("reservation.html", active=active, records=records, remaining=remaining)


@bp.post("/reservations/<int:reservation_id>/release")
@require_role("internal")
def release_reservation(reservation_id):
    verify_csrf()
    user_id = g.account.id
    g.db.rollback()
    result = release(current_app.extensions["db_engine"], current_app.extensions["clock"], user_id, reservation_id,
                     expected_generation=g.generation)
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    flash(result.message, "success")
    return redirect(url_for("web.my_reservation"), code=303)


@bp.get("/customer")
@require_role("customer")
def customer():
    return render_template("customer.html")


@bp.post("/customer/preview")
@require_role("customer")
def customer_preview():
    verify_csrf()
    settle_for_read()
    code = request.form.get("order_code", "").strip()
    reservation, error = validate_order_code(g.db, g.account.id, code, g.now)
    if error:
        return render_template("customer.html", error=error.message, entered_code=code), error.status
    row = g.db.execute(inventory_statement(g.now).where(
        Vehicle.vin == reservation.vehicle_vin)).one()
    return render_template("customer_preview.html", vehicle=row[0], option_total=row.option_total,
                           reservation=reservation, order_code=code)


@bp.post("/customer/orders")
@require_role("customer")
def customer_submit_order():
    verify_csrf()
    if request.form.get("generation") != g.generation:
        abort(409, description="The demo scenario changed. Validate the order code again.")
    customer_id = g.account.id
    code = request.form.get("order_code", "").strip()
    g.db.rollback()
    result = submit_order(current_app.extensions["db_engine"], current_app.extensions["clock"],
                          customer_id, code, expected_generation=g.generation)
    if not result.ok:
        return render_template("customer.html", error=result.message, entered_code=code), result.status
    return redirect(url_for("web.customer_order_detail", order_number=result.order_number), code=303)


@bp.get("/customer/orders")
@require_role("customer")
def customer_orders():
    settle_for_read()
    orders = g.db.scalars(select(SalesOrder).where(SalesOrder.customer_id == g.account.id).order_by(
        SalesOrder.ordered_at.desc(), SalesOrder.id.desc()).options(
        joinedload(SalesOrder.vehicle).joinedload(Vehicle.variant).joinedload(VehicleVariant.model))).all()
    return render_template("customer_orders.html", orders=orders)


@bp.get("/sales/orders")
@require_role("internal")
def sales_orders():
    if g.account.role != "Sales Consultant":
        abort(403, description="My Sales Orders is available only to Sales Consultant accounts.")
    settle_for_read()
    orders = g.db.execute(select(SalesOrder, Organization.name).join(
        Organization, Organization.id == SalesOrder.sales_organization_id).where(
        SalesOrder.salesperson_id == g.account.id).order_by(
        SalesOrder.ordered_at.desc(), SalesOrder.id.desc()).options(
        joinedload(SalesOrder.vehicle).joinedload(Vehicle.variant).joinedload(VehicleVariant.model))).all()
    return render_template("sales_orders.html", orders=orders)


@bp.get("/customer/orders/<order_number>")
@require_role("customer")
def customer_order_detail(order_number):
    settle_for_read()
    order = g.db.scalar(select(SalesOrder).where(
        SalesOrder.order_number == order_number, SalesOrder.customer_id == g.account.id))
    if order is None:
        abort(404, description="This order was not found in your account.")
    return render_template("customer_order.html", order=order,
                           salesperson=g.db.get(InternalUser, order.salesperson_id),
                           sales_organization=g.db.get(Organization, order.sales_organization_id),
                           vehicle_location=g.db.get(Organization, order.vehicle_location_id))


@bp.post("/inventory/<vin>/waitlist")
@require_role("internal")
def join_vehicle_waitlist(vin):
    verify_csrf()
    user_id = g.account.id
    g.db.rollback()
    result = join_waitlist(current_app.extensions["db_engine"], current_app.extensions["clock"],
                           user_id, vin, expected_generation=g.generation)
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    flash(result.message, "success")
    return redirect(url_for("web.my_waitlist"), code=303)


@bp.get("/my-waitlist")
@require_role("internal")
def my_waitlist():
    settle_for_read()
    positions = select(WaitlistEntry.id.label("entry_id"), func.row_number().over(
        partition_by=WaitlistEntry.vehicle_vin,
        order_by=(WaitlistEntry.queued_at, WaitlistEntry.id)).label("position")).where(
            WaitlistEntry.status == "Waiting").subquery()
    rows = g.db.execute(select(WaitlistEntry, positions.c.position).outerjoin(
        positions, positions.c.entry_id == WaitlistEntry.id).where(
        WaitlistEntry.internal_user_id == g.account.id).order_by(
        WaitlistEntry.queued_at.desc(), WaitlistEntry.id.desc())).all()
    return render_template("waitlist.html", rows=rows)


@bp.post("/waitlist/<int:entry_id>/withdraw")
@require_role("internal")
def withdraw_entry(entry_id):
    verify_csrf()
    user_id = g.account.id
    g.db.rollback()
    result = withdraw_waitlist(current_app.extensions["db_engine"], current_app.extensions["clock"],
                               user_id, entry_id, expected_generation=g.generation)
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    flash(result.message, "success")
    return redirect(url_for("web.my_waitlist"), code=303)


def require_demo(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_app.config["DEMO_MODE"]:
            abort(403, description="Demo controls are disabled in ordinary mode.")
        if g.account is None:
            return redirect(url_for("web.accounts"))
        return view(*args, **kwargs)
    return wrapped


@bp.get("/demo")
@require_demo
def demo_clock():
    settle_for_read()
    return render_template("demo.html", state=g.db.get(DemoState, 1))


@bp.post("/demo/advance")
@require_demo
def demo_advance():
    verify_csrf()
    actor_id = g.account.id
    generation = request.form.get("generation")
    target, delta = None, None
    try:
        if request.form.get("seconds") and request.form.get("target"):
            raise ValueError("Choose one time increment or exact target.")
        if request.form.get("seconds"):
            seconds = request.form["seconds"]
            if seconds not in ("60", "300", "900", "1800", "3600", "86400"):
                raise ValueError("Choose one of the listed time increments.")
            delta = timedelta(seconds=int(seconds))
        else:
            target = parse_target(request.form.get("target", ""))
    except ValueError as error:
        abort(400, description=str(error))
    g.db.rollback()
    result = advance_clock(current_app.extensions["db_engine"], current_app.config["DEMO_MODE"],
                            g.account_kind, actor_id, generation, target=target, delta=delta)
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    flash(result.message, "success")
    return redirect(url_for("web.demo_clock"), code=303)


@bp.route("/demo/reset", methods=["GET", "POST"])
@require_demo
def demo_reset():
    if request.method == "GET":
        return render_template("demo_reset.html", state=g.db.get(DemoState, 1))
    verify_csrf()
    actor_id = g.account.id
    g.db.rollback()
    result = reset_scenario(current_app.extensions["db_engine"], current_app.config["DEMO_MODE"],
                            g.account_kind, actor_id, request.form.get("generation"),
                            request.form.get("dataset"), request.form.get("confirmation"),
                            backup_requested=request.form.get("backup_requested") == "yes")
    if not result.ok:
        return render_template("error.html", code=result.status, message=result.message), result.status
    session.clear()
    flash(result.message, "success")
    return redirect(url_for("web.accounts"), code=303)
