import pytest
from sqlalchemy import MetaData, create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from inventory_app.access import can_access_vehicle, visibility_clause
from inventory_app.migrations import upgrade_database
from inventory_app.models import Base, Customer, InternalUser, Organization, Vehicle
from inventory_app.seed import initialize_database


def engine_at(path):
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


@pytest.fixture
def sharing_db(tmp_path):
    engine = engine_at(tmp_path / "sharing.sqlite")
    initialize_database(engine)
    yield engine
    engine.dispose()


def visible_vins(db, user):
    return set(db.scalars(select(Vehicle.vin).where(visibility_clause(db, user))))


def test_city_local_and_regional_visibility(sharing_db):
    with Session(sharing_db) as db:
        all_vins = set(db.scalars(select(Vehicle.vin)))
        sh, hz, ba = [db.get(InternalUser, number) for number in (1, 2, 3)]
        assert visible_vins(db, sh) == all_vins - {"DEMO0000000000005"}
        assert visible_vins(db, hz) == all_vins - {"DEMO0000000000001"}
        assert visible_vins(db, ba) == all_vins
        assert visible_vins(db, db.get(Customer, 1)) == set()
        assert visible_vins(db, None) == set()
        local_sh = db.get(Vehicle, "DEMO0000000000001")
        assert can_access_vehicle(db, sh, local_sh)
        assert not can_access_vehicle(db, hz, local_sh)
        assert not can_access_vehicle(db, db.get(Customer, 1), local_sh)
        assert not can_access_vehicle(db, sh, None)


def test_organization_city_ancestry_and_missing_city(sharing_db):
    with Session(sharing_db) as db:
        sh = db.get(InternalUser, 1)
        sh.organization_id = 2  # City itself.
        assert "DEMO0000000000001" in visible_vins(db, sh)
        sh.organization_id = 5  # Warehouse instead of store.
        assert "DEMO0000000000001" in visible_vins(db, sh)
        sh.organization_id = 1  # Region has no owning city.
        assert visible_vins(db, sh) == set(db.scalars(
            select(Vehicle.vin).where(Vehicle.sharing_scope == "Regional")))
        # An invalid cycle must terminate safely instead of granting local access.
        db.get(Organization, 4).parent_id = 5
        db.get(Organization, 5).parent_id = 4
        sh.organization_id = 4
        assert "DEMO0000000000001" not in visible_vins(db, sh)


@pytest.mark.parametrize("value", ["Global", "", None])
def test_fresh_scope_constraint(sharing_db, value):
    with sharing_db.begin() as connection, pytest.raises(IntegrityError):
        connection.exec_driver_sql("UPDATE vehicle SET sharing_scope = ? WHERE vin = ?",
                                   (value, "DEMO0000000000001"))


def test_reinitialization_preserves_scope(sharing_db):
    with sharing_db.begin() as connection:
        connection.exec_driver_sql("UPDATE vehicle SET sharing_scope = 'Regional'")
    assert initialize_database(sharing_db) is False
    with Session(sharing_db) as db:
        assert set(db.scalars(select(Vehicle.sharing_scope))) == {"Regional"}


def test_additive_legacy_migration_preserves_all_records(sharing_db, tmp_path):
    legacy = engine_at(tmp_path / "legacy.sqlite")
    try:
        # Reconstruct the actual preceding schema without the new column/check.
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            table.to_metadata(metadata)
        vehicle = metadata.tables["vehicle"]
        for constraint in list(vehicle.constraints):
            if "sharing_scope" in str(getattr(constraint, "sqltext", "")):
                vehicle.constraints.remove(constraint)
        vehicle._columns.remove(vehicle.c.sharing_scope)
        metadata.create_all(legacy)
        with sharing_db.connect() as source, legacy.begin() as target:
            for table in metadata.sorted_tables:
                original = Base.metadata.tables[table.name]
                rows = [dict(row) for row in source.execute(select(original)).mappings()]
                if table.name == "vehicle":
                    for row in rows:
                        row.pop("sharing_scope")
                if rows:
                    target.execute(table.insert(), rows)
        with legacy.connect() as connection:
            before = {table.name: connection.execute(select(table)).all()
                      for table in metadata.sorted_tables}
        assert upgrade_database(legacy) is True
        assert upgrade_database(legacy) is False
        assert initialize_database(legacy) is False
        with legacy.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            for table in metadata.sorted_tables:
                assert connection.execute(select(table)).all() == before[table.name]
            assert set(connection.exec_driver_sql("SELECT sharing_scope FROM vehicle").scalars()) == {"Regional"}
            column = next(c for c in inspect(connection).get_columns("vehicle") if c["name"] == "sharing_scope")
            assert column["nullable"] is False
        for value in ("Global", None):
            with legacy.begin() as connection, pytest.raises(IntegrityError):
                connection.exec_driver_sql("UPDATE vehicle SET sharing_scope = ?", (value,))
        with legacy.begin() as connection, pytest.raises(IntegrityError):
            connection.exec_driver_sql("UPDATE vehicle SET final_sale_price_minor = -1")
        with legacy.begin() as connection, pytest.raises(IntegrityError):
            connection.exec_driver_sql("UPDATE vehicle SET physical_location_id = 999")
        with legacy.begin() as connection, pytest.raises(IntegrityError):
            connection.exec_driver_sql("UPDATE reservation SET order_code = 'duplicate'")
    finally:
        legacy.dispose()


def test_upgrade_does_not_seed_empty_database(tmp_path):
    engine = engine_at(tmp_path / "empty.sqlite")
    try:
        assert upgrade_database(engine) is False
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()
