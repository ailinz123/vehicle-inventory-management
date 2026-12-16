"""Shared inventory visibility checks for queries and business write paths."""
from sqlalchemy import and_, false, or_, select, true

from .models import InternalUser, Organization, Vehicle


def visibility_clause(db, user):
    """Return a Vehicle SQL predicate; customers and unknown roles see none."""
    if not isinstance(user, InternalUser):
        return false()
    if user.role == "Regional BA":
        return true()
    if user.role != "Sales Consultant":
        return false()

    organizations = {org.id: org for org in db.scalars(select(Organization))}

    def city_of(organization_id):
        visited = set()
        while organization_id in organizations and organization_id not in visited:
            visited.add(organization_id)
            organization = organizations[organization_id]
            if organization.type == "City":
                return organization.id
            organization_id = organization.parent_id
        return None

    city_id = city_of(user.organization_id)
    regional = Vehicle.sharing_scope == "Regional"
    if city_id is None:
        return regional
    city_locations = [org_id for org_id in organizations if city_of(org_id) == city_id]
    return or_(regional, and_(Vehicle.sharing_scope == "Local",
                              Vehicle.physical_location_id.in_(city_locations)))


def can_access_vehicle(db, user, vehicle):
    """Check persisted visibility using the same predicate as inventory lists."""
    if vehicle is None:
        return False
    return db.scalar(select(Vehicle.vin).where(
        Vehicle.vin == vehicle.vin, visibility_clause(db, user))) is not None
