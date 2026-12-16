"""Relational foundation; future lifecycle writes belong in controlled services."""
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class DatabaseMode(Base):
    """Persistent database identity; scenario resets must never change it."""
    __tablename__ = "database_mode"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(20))
    __table_args__ = (CheckConstraint("id = 1"),
                     CheckConstraint("mode IN ('Demo', 'Ordinary')"))


class DemoState(Base):
    """Shared technical clock/scenario state; not a business entity."""
    __tablename__ = "demo_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    current_time: Mapped[datetime] = mapped_column(DateTime)
    dataset: Mapped[str] = mapped_column(String(20))
    generation: Mapped[str] = mapped_column(String(32))
    __table_args__ = (CheckConstraint("id = 1"),
                     CheckConstraint("dataset IN ('controlled', 'general')"),
                     CheckConstraint("length(generation) = 32"))


class Organization(Base):
    __tablename__ = "organization"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(20))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("organization.id"))
    parent: Mapped["Organization | None"] = relationship(remote_side=[id])
    __table_args__ = (CheckConstraint("type IN ('Region', 'City', 'Store', 'Warehouse')"),
                      CheckConstraint("parent_id IS NULL OR parent_id != id"),)


class InternalUser(Base):
    __tablename__ = "internal_user"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_key: Mapped[str] = mapped_column(String(60), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(30))
    organization_id: Mapped[int] = mapped_column(ForeignKey("organization.id"))
    organization: Mapped[Organization] = relationship()
    __table_args__ = (CheckConstraint("role IN ('Sales Consultant', 'Regional BA')"),)


class Customer(Base):
    __tablename__ = "customer"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_key: Mapped[str] = mapped_column(String(60), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))


class VehicleModel(Base):
    __tablename__ = "vehicle_model"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_code: Mapped[str] = mapped_column(String(40))
    model_name: Mapped[str] = mapped_column(String(80))
    model_year: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("model_code", "model_year"),)


class VehicleVariant(Base):
    __tablename__ = "vehicle_variant"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("vehicle_model.id"))
    variant_code: Mapped[str] = mapped_column(String(40))
    variant_name: Mapped[str] = mapped_column(String(80))
    drive_type: Mapped[str] = mapped_column(String(40))
    battery_capacity_wh: Mapped[int] = mapped_column(Integer)
    base_price_minor: Mapped[int] = mapped_column(Integer)
    model: Mapped[VehicleModel] = relationship()
    __table_args__ = (UniqueConstraint("model_id", "variant_code"),
                      CheckConstraint("battery_capacity_wh >= 0"), CheckConstraint("base_price_minor >= 0"))


class Vehicle(Base):
    __tablename__ = "vehicle"
    vin: Mapped[str] = mapped_column(String(17), primary_key=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("vehicle_variant.id"))
    exterior_color: Mapped[str] = mapped_column(String(40))
    interior_color: Mapped[str] = mapped_column(String(40))
    physical_location_id: Mapped[int] = mapped_column(ForeignKey("organization.id"))
    purpose: Mapped[str] = mapped_column(String(30))
    sharing_scope: Mapped[str] = mapped_column(String(20), default="Regional", server_default="Regional")
    stock_entry_date: Mapped[date] = mapped_column(Date)
    final_sale_price_minor: Mapped[int] = mapped_column(Integer)
    base_sale_eligible: Mapped[bool] = mapped_column(Boolean(create_constraint=True))
    variant: Mapped[VehicleVariant] = relationship()
    location: Mapped[Organization] = relationship()
    options: Mapped[list["VehicleOption"]] = relationship(back_populates="vehicle")
    reservations: Mapped[list["Reservation"]] = relationship(back_populates="vehicle")
    orders: Mapped[list["SalesOrder"]] = relationship(back_populates="vehicle")
    __table_args__ = (CheckConstraint("length(vin) = 17"),
                      CheckConstraint("sharing_scope IN ('Local', 'Regional')"),
                      CheckConstraint("purpose IN ('Ordinary Stock', 'Display', 'Test Drive')"),
                      CheckConstraint("final_sale_price_minor >= 0"))

    @property
    def option_total_minor(self):
        return sum(item.actual_price_minor for item in self.options)


class EquipmentOption(Base):
    __tablename__ = "equipment_option"
    id: Mapped[int] = mapped_column(primary_key=True)
    option_code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    standard_price_minor: Mapped[int] = mapped_column(Integer)
    __table_args__ = (CheckConstraint("standard_price_minor >= 0"),)


class VehicleOption(Base):
    __tablename__ = "vehicle_option"
    vehicle_vin: Mapped[str] = mapped_column(ForeignKey("vehicle.vin"), primary_key=True)
    option_id: Mapped[int] = mapped_column(ForeignKey("equipment_option.id"), primary_key=True)
    actual_price_minor: Mapped[int] = mapped_column(Integer)
    vehicle: Mapped[Vehicle] = relationship(back_populates="options")
    option: Mapped[EquipmentOption] = relationship()
    __table_args__ = (CheckConstraint("actual_price_minor >= 0"),)


class WaitlistEntry(Base):
    __tablename__ = "waitlist_entry"
    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_vin: Mapped[str] = mapped_column(ForeignKey("vehicle.vin"))
    internal_user_id: Mapped[int] = mapped_column(ForeignKey("internal_user.id"))
    queued_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))
    end_reason: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (
        CheckConstraint("status IN ('Waiting', 'Promoted', 'Withdrawn', 'Skipped', 'Closed')"),
        CheckConstraint("(status = 'Waiting' AND ended_at IS NULL AND end_reason IS NULL) OR "
                        "(status != 'Waiting' AND ended_at IS NOT NULL AND ended_at >= queued_at "
                        "AND end_reason IS NOT NULL AND length(trim(end_reason)) > 0)"),
        Index("uq_waiting_user_vehicle", "vehicle_vin", "internal_user_id", unique=True,
              sqlite_where=text("status = 'Waiting'")),
        Index("ix_waitlist_fifo", "vehicle_vin", "status", "queued_at", "id"),
        Index("ix_waitlist_user", "internal_user_id", "status"),
    )


class Reservation(Base):
    __tablename__ = "reservation"
    id: Mapped[int] = mapped_column(primary_key=True)
    vehicle_vin: Mapped[str] = mapped_column(ForeignKey("vehicle.vin"))
    internal_user_id: Mapped[int] = mapped_column(ForeignKey("internal_user.id"))
    source_waitlist_entry_id: Mapped[int | None] = mapped_column(ForeignKey("waitlist_entry.id"), unique=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))
    order_code: Mapped[str] = mapped_column(String(80), unique=True)
    vehicle: Mapped[Vehicle] = relationship(back_populates="reservations")
    user: Mapped[InternalUser] = relationship()
    __table_args__ = (
        CheckConstraint("status IN ('Active', 'Expired', 'Released', 'Converted')"),
        CheckConstraint("expires_at > starts_at"),
        CheckConstraint("(status = 'Active' AND ended_at IS NULL) OR "
                        "(status != 'Active' AND ended_at IS NOT NULL AND ended_at >= starts_at)"),
        CheckConstraint("status != 'Expired' OR ended_at = expires_at"),
        CheckConstraint("status NOT IN ('Released', 'Converted') OR ended_at < expires_at"),
        Index("uq_active_vehicle", "vehicle_vin", unique=True, sqlite_where=text("status = 'Active'")),
        Index("uq_active_user", "internal_user_id", unique=True, sqlite_where=text("status = 'Active'")),
        Index("ix_reservation_expiry", "status", "expires_at"),
        Index("ix_reservation_cooldown", "internal_user_id", "vehicle_vin", "ended_at"),
    )


class SalesOrder(Base):
    __tablename__ = "sales_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(60), unique=True)
    vehicle_vin: Mapped[str] = mapped_column(ForeignKey("vehicle.vin"), unique=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservation.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customer.id"))
    salesperson_id: Mapped[int] = mapped_column(ForeignKey("internal_user.id"))
    sales_organization_id: Mapped[int] = mapped_column(ForeignKey("organization.id"))
    vehicle_location_id: Mapped[int] = mapped_column(ForeignKey("organization.id"))
    price_snapshot_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="CNY")
    ordered_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))
    vehicle: Mapped[Vehicle] = relationship(back_populates="orders")
    __table_args__ = (CheckConstraint("price_snapshot_minor >= 0"), CheckConstraint("currency = 'CNY'"),
                      CheckConstraint("status = 'Assigned'"),
                      Index("ix_order_organization", "sales_organization_id", "ordered_at"))


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_at: Mapped[datetime] = mapped_column(DateTime)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    actor_type: Mapped[str] = mapped_column(String(20))
    internal_actor_id: Mapped[int | None] = mapped_column(ForeignKey("internal_user.id"))
    customer_actor_id: Mapped[int | None] = mapped_column(ForeignKey("customer.id"))
    vehicle_vin: Mapped[str | None] = mapped_column(ForeignKey("vehicle.vin"))
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservation.id"))
    waitlist_entry_id: Mapped[int | None] = mapped_column(ForeignKey("waitlist_entry.id"))
    sales_order_id: Mapped[int | None] = mapped_column(ForeignKey("sales_order.id"))
    event_type: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(300))
    object_reference: Mapped[str | None] = mapped_column(String(120))
    __table_args__ = (
        CheckConstraint("outcome IN ('Success', 'Rejected', 'Failure')"),
        CheckConstraint("(actor_type = 'Internal User' AND internal_actor_id IS NOT NULL AND customer_actor_id IS NULL) OR "
                        "(actor_type = 'Customer' AND internal_actor_id IS NULL AND customer_actor_id IS NOT NULL) OR "
                        "(actor_type = 'System' AND internal_actor_id IS NULL AND customer_actor_id IS NULL)"),
        CheckConstraint("vehicle_vin IS NOT NULL OR reservation_id IS NOT NULL OR waitlist_entry_id IS NOT NULL "
                        "OR sales_order_id IS NOT NULL OR (object_reference IS NOT NULL AND length(trim(object_reference)) > 0)"),
        CheckConstraint("outcome = 'Success' OR (reason IS NOT NULL AND length(trim(reason)) > 0)"),
        Index("ix_audit_time", "event_at", "id"),
    )
