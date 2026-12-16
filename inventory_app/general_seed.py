"""Deterministic general demonstration data, independent of controlled fixtures.

All accounts and vehicles are fictional. This function only inserts data into an
empty schema; the caller owns the transaction and any explicit reset/backup.
"""
from datetime import timedelta

from .models import (AuditEvent, Customer, EquipmentOption, InternalUser,
                     Organization, Reservation, SalesOrder, Vehicle, VehicleModel,
                     VehicleOption, VehicleVariant, WaitlistEntry)
from .seed import DEMO_NOW


CITY_LAYOUT = (
    ("SH", "Shanghai", 32, 20),
    ("HZ", "Hangzhou", 28, 17),
    ("NJ", "Nanjing", 24, 14),
    ("SZ", "Suzhou", 20, 12),
    ("NB", "Ningbo", 16, 9),
)


def general_vin(number):
    return f"GDEM{number:013d}"


def seed_general(session):
    """Insert a repeatable 120-vehicle scenario at the shared DEMO_NOW instant."""
    region = Organization(code="EAST", name="East Region", type="Region")
    session.add(region)
    session.flush()
    cities = []
    for code, name, count, local_count in CITY_LAYOUT:
        city = Organization(code=code, name=name, type="City", parent_id=region.id)
        session.add(city)
        session.flush()
        locations = [Organization(code=f"{code}-{suffix}", name=f"{name} {label}",
                                  type=kind, parent_id=city.id)
                     for suffix, label, kind in (
                         ("CENTRAL", "Central Store", "Store"),
                         ("RIVERSIDE", "Riverside Store", "Store"),
                         ("WH", "Warehouse", "Warehouse"))]
        session.add_all(locations)
        session.flush()
        users = [InternalUser(account_key=f"sales.{code.lower()}.{n:02d}",
                              display_name=f"{name} Sales {n:02d}",
                              role="Sales Consultant", organization_id=locations[(n - 1) // 3].id)
                 for n in range(1, 7)]
        session.add_all(users)
        cities.append((code, count, local_count, locations, users))
    bas = [InternalUser(account_key=f"ba.east.{n:02d}", display_name=f"East Regional BA {n:02d}",
                        role="Regional BA", organization_id=region.id) for n in (1, 2)]
    customers = [Customer(account_key=f"customer.{n:03d}", display_name=f"Demo Customer {n:03d}")
                 for n in range(1, 51)]
    session.add_all(bas + customers)
    options = [EquipmentOption(option_code=code, name=name, standard_price_minor=price)
               for code, name, price in (
                   ("PANORAMA", "Panoramic roof", 800000),
                   ("AUDIO", "Premium audio", 600000),
                   ("WHEELS", "20-inch alloy wheels", 500000),
                   ("WINTER", "Winter comfort package", 350000),
                   ("ASSIST", "Driver assistance package", 1200000),
                   ("TOW", "Tow package", 450000))]
    session.add_all(options)
    variants = []
    for model_index, (code, name, year) in enumerate((
            ("AURORA", "Aurora Sedan", 2026), ("SUMMIT", "Summit SUV", 2026),
            ("HARBOR", "Harbor Crossover", 2025))):
        model = VehicleModel(model_code=code, model_name=name, model_year=year)
        session.add(model)
        session.flush()
        for trim, (trim_code, trim_name, drive, battery) in enumerate((
                ("STANDARD", "Standard", "RWD", 60000),
                ("RANGE", "Long Range", "RWD", 80000),
                ("PERF", "Performance", "AWD", 100000))):
            variant = VehicleVariant(model_id=model.id, variant_code=trim_code,
                                     variant_name=trim_name, drive_type=drive,
                                     battery_capacity_wh=battery,
                                     base_price_minor=19990000 + model_index * 4000000 + trim * 3000000)
            session.add(variant)
            variants.append(variant)
    session.flush()
    exterior_colors = ("Pearl White", "Ocean Blue", "Graphite", "Crimson", "Forest Green")
    interior_colors = ("Black", "Ivory", "Tan")
    number = 0
    city_vehicles = []
    for _, count, local_count, locations, _ in cities:
        vehicles = []
        for local_number in range(1, count + 1):
            number += 1
            variant = variants[(number - 1) % len(variants)]
            purpose = "Test Drive" if local_number % 8 == 0 else (
                "Display" if local_number % 5 == 0 else "Ordinary Stock")
            chosen = [options[(number + offset) % len(options)] for offset in range(number % 4)]
            prices = [option.standard_price_minor - (50000 if number % 7 == 0 else 0)
                      for option in chosen]
            vehicle = Vehicle(vin=general_vin(number), variant_id=variant.id,
                              exterior_color=exterior_colors[(number - 1) % 5],
                              interior_color=interior_colors[(number - 1) % 3],
                              physical_location_id=locations[(local_number - 1) % 3].id,
                              purpose=purpose, sharing_scope="Local" if local_number <= local_count else "Regional",
                              stock_entry_date=DEMO_NOW.date() - timedelta(days=7 + number % 90),
                              base_sale_eligible=purpose != "Test Drive",
                              final_sale_price_minor=variant.base_price_minor + sum(prices)
                              - (1500000 if purpose == "Display" else 0))
            vehicle.options = [VehicleOption(option_id=option.id, actual_price_minor=price)
                               for option, price in zip(chosen, prices)]
            session.add(vehicle)
            vehicles.append(vehicle)
        city_vehicles.append(vehicles)
    session.flush()

    def audit(at, event_type, vehicle, user=None, reservation=None, queue=None, order=None, customer=None):
        session.add(AuditEvent(event_at=at, recorded_at=at,
                               actor_type="Customer" if customer else "Internal User" if user else "System",
                               internal_actor_id=user.id if user else None,
                               customer_actor_id=customer.id if customer else None,
                               vehicle_vin=vehicle.vin, reservation_id=reservation.id if reservation else None,
                               waitlist_entry_id=queue.id if queue else None,
                               sales_order_id=order.id if order else None,
                               event_type=event_type, outcome="Success"))

    def reservation(vehicle, user, start, status, end=None):
        row = Reservation(vehicle_vin=vehicle.vin, internal_user_id=user.id,
                          starts_at=start, expires_at=start + timedelta(minutes=30),
                          ended_at=end, status=status,
                          order_code=f"GENERAL-{vehicle.vin}-{status.upper()}")
        session.add(row)
        session.flush()
        audit(start, "Reservation created", vehicle, user=user, reservation=row)
        if status in ("Expired", "Released"):
            audit(end, f"Reservation {status.lower()}", vehicle,
                  user=user if status == "Released" else None, reservation=row)
        return row

    def queue(vehicle, user, at, status="Waiting", end=None, reason=None):
        row = WaitlistEntry(vehicle_vin=vehicle.vin, internal_user_id=user.id,
                            queued_at=at, status=status, ended_at=end, end_reason=reason)
        session.add(row)
        session.flush()
        audit(at, "Waitlist joined", vehicle, user=user, queue=row)
        if end:
            audit(end, f"Waitlist {status.lower()}", vehicle,
                  user=user if status == "Withdrawn" else None, queue=row)
        return row

    for index, ((_, _, local_count, _, users), vehicles) in enumerate(zip(cities, city_vehicles)):
        # Two valid locks per city: one Local, one Regional, held by distinct users.
        reservation(vehicles[0], users[0], DEMO_NOW - timedelta(minutes=10), "Active")
        reservation(vehicles[local_count], users[1], DEMO_NOW - timedelta(minutes=15), "Active")
        queue(vehicles[0], users[2], DEMO_NOW - timedelta(minutes=5))
        # Equal enqueue instants exercise the stable ID tie-break in FIFO ordering.
        queue(vehicles[0], users[4], DEMO_NOW - timedelta(minutes=5))
        if index < 3:
            # BA 01 occupies exactly three waiting resources across three cities.
            queue(vehicles[local_count], bas[0], DEMO_NOW - timedelta(minutes=5))
        queue(vehicles[0], users[3], DEMO_NOW - timedelta(minutes=9), "Withdrawn",
              DEMO_NOW - timedelta(minutes=8), "User withdrew")
        reservation(vehicles[1], users[3], DEMO_NOW - timedelta(minutes=80), "Released",
                    DEMO_NOW - timedelta(minutes=60))
        reservation(vehicles[2], users[4], DEMO_NOW - timedelta(minutes=90), "Expired",
                    DEMO_NOW - timedelta(minutes=60))
        reservation(vehicles[3], users[5], DEMO_NOW - timedelta(days=2), "Expired",
                    DEMO_NOW - timedelta(days=2) + timedelta(minutes=30))
        ordered_at = DEMO_NOW - timedelta(minutes=110)
        converted = reservation(vehicles[4], users[5], DEMO_NOW - timedelta(hours=2),
                                "Converted", ordered_at)
        queue(vehicles[4], users[2], DEMO_NOW - timedelta(minutes=115), "Closed",
              ordered_at, "Vehicle ordered")
        order = SalesOrder(order_number=f"ORD-GENERAL-{index + 1:06d}",
                           vehicle_vin=vehicles[4].vin, reservation_id=converted.id,
                           customer_id=customers[index].id, salesperson_id=users[5].id,
                           sales_organization_id=users[5].organization_id,
                           vehicle_location_id=vehicles[4].physical_location_id,
                           price_snapshot_minor=vehicles[4].final_sale_price_minor,
                           currency="CNY", ordered_at=ordered_at, status="Assigned")
        session.add(order)
        session.flush()
        audit(ordered_at, "Order assigned", vehicles[4], reservation=converted,
              order=order, customer=customers[index])
